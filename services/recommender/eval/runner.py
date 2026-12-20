"""Run one eval scenario through the real AgentRunner, in agent or score-only mode."""

from dataclasses import dataclass, field
from typing import Literal

from dish_embeddings import EmbeddingProvider

from app.agent.graph import AgentDeps, AgentRunner
from app.agent.llm import LlmClient, LlmError, LlmResult, ToolSpec
from app.agent.prompts import AGENT_TOOL
from app.agent.state import AgentRequest, SessionState
from app.clients import HardPref, Preferable, ProfileData
from app.context import want_vector
from app.index import CatalogIndex
from app.tracing import NoopTracer, Tracer
from eval.scenarios import Scenario

Mode = Literal["agent", "score"]


class SnapshotProvider:
    """IndexProvider stand-in: serves one index built from a saved catalog snapshot."""

    def __init__(self, index: CatalogIndex) -> None:
        self._index = index

    def get(self) -> CatalogIndex:
        return self._index


class StaticProfile:
    """ProfileClient stand-in: serves one fixed profile."""

    def __init__(self, data: ProfileData) -> None:
        self._data = data

    def profile(self) -> ProfileData:
        return self._data


class CountingLlm:
    """Wraps an LlmClient, summing tokens. With withhold_agent the agent's pick call fails
    (so the graph falls back to score order) while intent parsing still reaches the model."""

    def __init__(self, inner: LlmClient, withhold_agent: bool = False) -> None:
        self._inner = inner
        self._withhold = withhold_agent
        self.model_id = inner.model_id
        self.input_tokens = 0
        self.output_tokens = 0
        self.calls = 0
        self.withheld = 0

    def call(self, system: str, user: str, tool: ToolSpec) -> LlmResult:
        if self._withhold and tool.name == AGENT_TOOL.name:
            self.withheld += 1
            raise LlmError("agent call withheld for score-only mode")
        result = self._inner.call(system, user, tool)
        self.calls += 1
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        return result


@dataclass
class RunRecord:
    scenario_id: str
    mode: Mode
    rounds: list[list[int]] = field(default_factory=list)
    reasons: dict[int, str] = field(default_factory=dict)
    # The model's own reasons before the grounding guard replaced some (what the eval scores).
    raw_reasons: dict[int, str] = field(default_factory=dict)
    # Per round: "agent", "fallback" (a real failure), "withheld" (score-only mode, by design) or
    # "exhausted" (no eligible dish left, so the agent was not called).
    sources: list[str] = field(default_factory=list)
    required_tags: tuple[str, ...] = ()
    matching: int | None = None
    input_tokens: int = 0
    output_tokens: int = 0


def profile_for(s: Scenario) -> ProfileData:
    return ProfileData(
        favorites=list(s.favorite_dish_ids),
        hard_prefs=[
            HardPref(type="hated_ingredient", value=v) for v in sorted(s.hated_ingredients)
        ],
        preferables=[Preferable(type="tag", value=t, weight=w) for t, w in s.tag_weights.items()],
        favorite_cuisines=list(s.favorite_cuisines),
    )


def run_scenario(
    s: Scenario,
    index: CatalogIndex,
    mode: Mode,
    llm: LlmClient | None,
    rounds: int = 2,
    tracer: Tracer | None = None,
    embedder: EmbeddingProvider | None = None,
) -> RunRecord:
    counting = CountingLlm(llm, withhold_agent=mode == "score") if llm is not None else None
    runner = AgentRunner(
        AgentDeps(
            provider=SnapshotProvider(index),  # type: ignore[arg-type]
            profile_client=StaticProfile(profile_for(s)),  # type: ignore[arg-type]
            llm=counting,
            embedder=embedder,
            tracer=tracer or NoopTracer(),
            max_agent_questions=0,
        )
    )
    state = SessionState(
        required=s.required,
        excluded=s.excluded,
        preferred=s.preferred,
        want_vec=want_vector(index, s.favorite_dish_ids, s.favorite_cuisines),
        shown=(),
        tag_weights=dict(s.answers),
        asked_tags=(),
        agent_questions=0,
        pending_question=None,
        intent_text=None,
    )
    unknown = [d for d in s.favorite_dish_ids if d not in index.meta]
    if unknown:
        raise ValueError(f"scenario {s.id}: favorite dish ids not in the snapshot: {unknown}")
    record = RunRecord(s.id, mode)
    for n in range(rounds):
        request = AgentRequest(free_text=s.free_text if n == 0 else None, allow_question=False)
        withheld_before = counting.withheld if counting is not None else 0
        result = runner.run(state, request)
        withheld = counting is not None and counting.withheld > withheld_before
        record.rounds.append([c.dish_id for c in result.picks])
        record.reasons.update(result.reasons)
        record.raw_reasons.update(result.raw_reasons)
        if result.exhausted:
            source = "exhausted"
        elif withheld and result.source == "fallback":
            source = "withheld"
        else:
            source = result.source
        record.sources.append(source)
        if n == 0:
            record.matching = result.matching
        state = result.state
    record.required_tags = tuple(sorted(state.required))
    if counting is not None:
        record.input_tokens = counting.input_tokens
        record.output_tokens = counting.output_tokens
    return record
