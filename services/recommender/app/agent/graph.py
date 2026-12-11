"""The agent as a LangGraph StateGraph (synchronous).

Routes:
- get_context -> parse_intent (free text) or search_dishes
- parse_intent -> respond (rephrase) or search_dishes
- search_dishes -> respond (exhausted), best_question (user asked) or agent
- agent -> best_question (action "ask") or validate (recommend, also every failure)
- best_question -> respond (a question) or validate (no question: score order)
- validate -> respond

The LLM only chooses among the shortlisted, already filtered candidates and writes reasons.
Eligibility stays in `search` / `pick_suggestions` / `validate_picks`. Every LLM problem ends
in the score-order fallback (or a rephrase for free text), never in a failed request; only
Profile/Catalog failures (UnavailableError) leave `run`.
"""

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, TypedDict

import numpy as np
from dish_embeddings import EmbeddingProvider
from langgraph.graph import END, START, StateGraph

from app.agent.freetext import blend_want, embed_text, merge_intent
from app.agent.llm import LlmClient, ToolSpec
from app.agent.parse import BadOutput, parse_agent_output, parse_intent_output
from app.agent.prompts import (
    AGENT_TOOL,
    INTENT_TOOL,
    PROMPT_VERSION,
    build_agent_prompt,
    build_intent_prompt,
)
from app.agent.question import Question, best_question
from app.agent.state import AgentRequest, AgentResult, SessionState
from app.clients import ProfileClient, ProfileData
from app.context import build_context
from app.domain import Candidate, Context, LongTerm, SessionTags
from app.grounding import ungrounded
from app.index import CatalogIndex
from app.provider import IndexProvider
from app.search import SHORTLIST_SIZE, filter_mask, search
from app.suggest import pick_suggestions
from app.tags import tag
from app.tracing import Tracer

log = logging.getLogger(__name__)

REPHRASE_MESSAGE = "I couldn't turn that into filters. Please rephrase."
NOTHING_TO_ASK_MESSAGE = "Nothing useful to ask right now."
EXHAUSTED_MESSAGE = (
    "No more dishes match right now. You can relax this session's preferences to see more."
)

FIRST_SET_COUNT = 2
NEXT_SET_COUNT = 3


@dataclass
class AgentDeps:
    provider: IndexProvider
    profile_client: ProfileClient
    llm: LlmClient | None
    embedder: EmbeddingProvider | None
    tracer: Tracer
    max_agent_questions: int = 3


class _State(TypedDict, total=False):
    # input
    session: SessionState
    request: AgentRequest
    # get_context / parse_intent
    profile: ProfileData
    index: CatalogIndex
    ctx: Context
    tags: SessionTags
    want_vec: np.ndarray | None
    intent_text: str | None
    count: int
    rephrase: bool
    # search_dishes
    candidates: tuple[Candidate, ...]
    exhausted: bool
    matching: int
    # agent
    action: str
    agent_ok: bool
    llm_picks: tuple[int, ...]
    llm_reasons: dict[int, str]
    favorite_names: tuple[str, ...]
    # best_question / validate
    question: Question | None
    message: str | None
    source: str
    picks: tuple[Candidate, ...]
    reasons: dict[int, str]
    raw_reasons: dict[int, str]
    # respond
    result: AgentResult


def _free_text(request: AgentRequest) -> str | None:
    text = request.free_text
    return text if text and text.strip() else None


class AgentRunner:
    def __init__(self, deps: AgentDeps) -> None:
        self._deps = deps
        self._graph = self._build()

    def run(self, state: SessionState, request: AgentRequest) -> AgentResult:
        with self._deps.tracer.span("agent_run"):
            out = self._graph.invoke({"session": state, "request": request})
        return out["result"]

    # --- graph ---------------------------------------------------------------------------

    def _build(self) -> Any:
        g = StateGraph(_State)
        g.add_node("get_context", self._get_context)
        g.add_node("parse_intent", self._parse_intent)
        g.add_node("search_dishes", self._search_dishes)
        g.add_node("agent", self._agent)
        g.add_node("best_question", self._best_question)
        g.add_node("validate", self._validate)
        g.add_node("respond", self._respond)

        g.add_edge(START, "get_context")
        g.add_conditional_edges(
            "get_context",
            lambda s: "parse_intent" if _free_text(s["request"]) else "search_dishes",
            ["parse_intent", "search_dishes"],
        )
        g.add_conditional_edges(
            "parse_intent",
            lambda s: "respond" if s.get("rephrase") else "search_dishes",
            ["respond", "search_dishes"],
        )
        g.add_conditional_edges(
            "search_dishes", _after_search, ["respond", "best_question", "agent"]
        )
        g.add_conditional_edges(
            "agent",
            lambda s: "best_question" if s.get("action") == "ask" else "validate",
            ["best_question", "validate"],
        )
        g.add_conditional_edges(
            "best_question",
            lambda s: "respond" if s.get("question") is not None else "validate",
            ["respond", "validate"],
        )
        g.add_edge("validate", "respond")
        g.add_edge("respond", END)
        return g.compile()

    # --- nodes ---------------------------------------------------------------------------

    def _get_context(self, s: _State) -> dict:
        with self._deps.tracer.span("get_context"):
            session = s["session"]
            # Fail closed: UnavailableError from either call propagates out of run().
            profile = self._deps.profile_client.profile()
            index = self._deps.provider.get()
            tags = SessionTags(session.required, session.excluded, session.preferred)
            ctx = build_context(
                index, profile, tags, session.want_vec, session.shown, session.tag_weights
            )
            return {
                "profile": profile,
                "index": index,
                "ctx": ctx,
                "tags": tags,
                "want_vec": session.want_vec,
                "intent_text": session.intent_text,
                "count": FIRST_SET_COUNT if not session.shown else NEXT_SET_COUNT,
            }

    def _parse_intent(self, s: _State) -> dict:
        with self._deps.tracer.span("parse_intent"):
            text = _free_text(s["request"])
            assert text is not None  # routed here only with free text
            system, user = build_intent_prompt(text)
            data = self._call_llm("parse_intent", system, user, INTENT_TOOL)
            parsed = parse_intent_output(data) if data is not None else None
            if parsed is None:
                log.info("free text not mappable: rephrase")
                return {"rephrase": True}
            merged = merge_intent(s["tags"], parsed)
            if merged is None:
                log.info("free text conflicts with session tags: rephrase")
                return {"rephrase": True}

            index, session = s["index"], s["session"]
            want = s["want_vec"]
            text_vec = embed_text(self._deps.embedder, index, text)
            if text_vec is not None:
                blended = blend_want(want, text_vec)
                if blended is not None:
                    want = blended
                else:
                    log.warning("free-text blend skipped: unusable vectors")
            ctx = build_context(
                index, s["profile"], merged, want, session.shown, session.tag_weights
            )
            return {"tags": merged, "want_vec": want, "intent_text": text, "ctx": ctx}

    def _search_dishes(self, s: _State) -> dict:
        with self._deps.tracer.span("search_dishes"):
            candidates = tuple(search(s["index"], s["ctx"], SHORTLIST_SIZE))
            # How many dishes meet the requirements at all, shown ones included: the user
            # needs to hear when the requirements themselves are narrow.
            matching = int(filter_mask(s["index"], replace(s["ctx"], shown=frozenset())).sum())
            return {"candidates": candidates, "exhausted": not candidates, "matching": matching}

    def _agent(self, s: _State) -> dict:
        with self._deps.tracer.span("agent"):
            fallback = {"action": "recommend", "agent_ok": False}
            if self._deps.llm is None:
                return fallback
            index, ctx, session = s["index"], s["ctx"], s["session"]
            prompt_ctx, answers, shown_names, favorite_names = _prompt_inputs(
                index, ctx, s["profile"], session
            )
            system, user = build_agent_prompt(
                index,
                prompt_ctx,
                s["candidates"],
                count=s["count"],
                free_text=s["intent_text"],
                answers=answers,
                shown_names=shown_names,
                favorite_names=favorite_names,
            )
            data = self._call_llm("agent", system, user, AGENT_TOOL)
            if data is None:
                return fallback
            try:
                decision = parse_agent_output(data)
            except BadOutput as exc:
                log.warning("agent output unusable: %s", exc)
                return fallback
            if decision.action == "ask":
                if not s["request"].allow_question:
                    # Feedback / never-show must return dishes: an "ask" carries no picks,
                    # so this is a score-order recommend.
                    return fallback
                return {"action": "ask", "agent_ok": True}
            return {
                "action": "recommend",
                "agent_ok": True,
                "llm_picks": tuple(decision.picks),
                "llm_reasons": dict(decision.reasons),
                "favorite_names": tuple(favorite_names),
            }

    def _best_question(self, s: _State) -> dict:
        with self._deps.tracer.span("best_question"):
            session, ctx = s["session"], s["ctx"]
            agent_initiated = s.get("action") == "ask"
            question = None
            if not agent_initiated or session.agent_questions < self._deps.max_agent_questions:
                question = best_question(
                    s["index"],
                    s["candidates"],
                    asked=session.asked_tags,
                    required=ctx.session_tags.required,
                    excluded=ctx.session_tags.excluded,
                )
            if question is not None:
                return {"question": question, "source": "agent"}
            # No useful question: score-order recommend, no further LLM call.
            out: dict = {"question": None, "action": "recommend", "agent_ok": False}
            if not agent_initiated:
                out["message"] = NOTHING_TO_ASK_MESSAGE
            return out

    def _validate(self, s: _State) -> dict:
        with self._deps.tracer.span("validate"):
            index, ctx, count = s["index"], s["ctx"], s["count"]
            llm_picks = s.get("llm_picks", ()) if s.get("agent_ok") else ()
            if llm_picks:
                chosen = pick_suggestions(index, ctx, count, picker=lambda _c: list(llm_picks))
                kept = {c.dish_id for c in chosen} & set(llm_picks)
                if kept:
                    # A reason that states a fact the dish's data lacks is dropped: the route then
                    # shows the catalog-built reason for that dish instead. Naming one of the
                    # user's favorite dishes is not a claim about this dish.
                    raw = {i: r for i, r in s.get("llm_reasons", {}).items() if i in kept}
                    favorites = s.get("favorite_names", ())
                    reasons = {
                        i: r for i, r in raw.items() if not ungrounded(index, i, r, favorites)
                    }
                    log.info(
                        "grounding guard replaced %d of %d reasons",
                        len(raw) - len(reasons),
                        len(raw),
                    )
                    return {
                        "picks": tuple(chosen),
                        "source": "agent",
                        "reasons": reasons,
                        "raw_reasons": raw,
                    }
                log.info("no LLM pick survived validation: fallback")
            chosen = pick_suggestions(index, ctx, count)
            return {"picks": tuple(chosen), "source": "fallback", "reasons": {}}

    def _respond(self, s: _State) -> dict:
        with self._deps.tracer.span("respond"):
            session = s["session"]

            def result(kind: str, source: str, state: SessionState, **kw: Any) -> dict:
                values: dict[str, Any] = {
                    "picks": (),
                    "reasons": {},
                    "question": None,
                    "exhausted": False,
                    "message": None,
                    "matching": s.get("matching"),
                    "agent_asked": False,
                }
                values.update(kw)
                return {
                    "result": AgentResult(
                        kind=kind,
                        source=source,
                        state=state,
                        ctx=s["ctx"],
                        index=s["index"],
                        **values,
                    )
                }

            if s.get("rephrase"):
                return result("rephrase", "fallback", session, message=REPHRASE_MESSAGE)
            if s.get("exhausted") or (s.get("question") is None and not s.get("picks")):
                return result(
                    "suggestions", "fallback", session, exhausted=True, message=EXHAUSTED_MESSAGE
                )

            tags = s["tags"]
            updated = replace(
                session,
                required=tags.required,
                excluded=tags.excluded,
                preferred=tags.preferred,
                want_vec=s["want_vec"],
                intent_text=s["intent_text"],
            )
            question = s.get("question")
            if question is not None:
                agent_initiated = s.get("action") == "ask"
                updated = replace(
                    updated,
                    asked_tags=(*session.asked_tags, question.tag),
                    pending_question=question.tag,
                    agent_questions=session.agent_questions + (1 if agent_initiated else 0),
                )
                return result(
                    "question",
                    s.get("source", "agent"),
                    updated,
                    question=question,
                    agent_asked=agent_initiated,
                )

            picks = s["picks"]
            updated = replace(updated, shown=(*session.shown, *(c.dish_id for c in picks)))
            return result(
                "suggestions",
                s["source"],
                updated,
                picks=picks,
                reasons=dict(s.get("reasons", {})),
                raw_reasons=dict(s.get("raw_reasons", {})),
                message=s.get("message"),
            )

    # --- LLM -----------------------------------------------------------------------------

    def _call_llm(self, name: str, system: str, user: str, tool: ToolSpec) -> dict | None:
        """The one place the graph calls the LLM. None on any failure (logged, traced)."""
        llm = self._deps.llm
        if llm is None:
            return None
        with self._deps.tracer.generation(
            name,
            model=llm.model_id,
            prompt_version=PROMPT_VERSION,
            input={"system": system, "user": user},
        ) as gen:
            try:
                res = llm.call(system, user, tool)
            except Exception as exc:  # noqa: BLE001 - LlmError or anything else: fallback
                log.warning("%s LLM call failed: %s", name, type(exc).__name__)
                gen.set_output({"error": type(exc).__name__})
                return None
            gen.set_output(res.data, {"input": res.input_tokens, "output": res.output_tokens})
            return res.data


def _after_search(s: _State) -> str:
    if s.get("exhausted"):
        return "respond"
    if s["request"].ask:
        return "best_question"
    return "agent"


def _prompt_inputs(
    index: CatalogIndex, ctx: Context, profile: ProfileData, session: SessionState
) -> tuple[Context, dict[str, float], list[str], list[str]]:
    """Strip everything the exclusions touch before it can reach the prompt.

    A favorite or an already-shown dish may have become banned (dish, restaurant, hated
    ingredient) since; such names are dropped. Which dishes those are is decided by
    `filter_mask` alone, run with only the profile exclusions (no session tags, nothing shown).
    Liked tags and answers that name a hated ingredient (or, for liked tags, a session-excluded
    tag) are dropped too.
    """
    exclusions_only = replace(
        ctx,
        session_tags=SessionTags(frozenset(), frozenset(), frozenset()),
        shown=frozenset(),
    )
    allowed = filter_mask(index, exclusions_only)

    def names(ids: Iterable[int]) -> list[str]:
        out: list[str] = []
        seen: set[int] = set()
        for dish_id in ids:
            row = index.row_of(dish_id)
            if dish_id in seen or row is None or not allowed[row]:
                continue
            seen.add(dish_id)
            out.append(index.meta[dish_id].name)
        return out

    hated_tags = {tag("ingredient", name) for name in ctx.exclusions.hated_ingredients}
    hidden_liked = hated_tags | set(ctx.session_tags.excluded)
    lt = ctx.long_term
    prompt_ctx = replace(
        ctx,
        long_term=LongTerm(
            {t: w for t, w in lt.tag_weights.items() if t not in hidden_liked},
            lt.restaurant_weights,
        ),
    )
    # Only tags the user was actually asked are answers; thumbs weights are not.
    asked = set(session.asked_tags)
    answers = _without({t: w for t, w in session.tag_weights.items() if t in asked}, hated_tags)
    return prompt_ctx, answers, names(session.shown), names(profile.favorites)


def _without(weights: Mapping[str, float], hidden: set[str]) -> dict[str, float]:
    return {t: w for t, w in weights.items() if t not in hidden}
