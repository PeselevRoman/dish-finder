import logging
from typing import Annotated, Literal
from uuid import UUID

import numpy as np
from dish_common import DomainError, NotFoundError
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.graph import EXHAUSTED_MESSAGE, AgentRunner
from app.agent.state import AgentRequest, AgentResult, SessionState
from app.clients import CatalogClient, ProfileClient
from app.context import want_vector
from app.deps import (
    get_agent_runner,
    get_catalog_client,
    get_db,
    get_index_provider,
    get_profile_client,
)
from app.feedback import (
    adjust_tag_weights,
    dish_tag_list,
    is_eligible,
    relax,
    rocchio,
    thumb_nudges,
)
from app.models import SessionEvent, SessionRow
from app.provider import IndexProvider
from app.reason import reason_for
from app.schemas import (
    AnswerRequest,
    DebugOut,
    EventOut,
    FeedbackRequest,
    NeverShowRequest,
    OrderOut,
    OrderRequest,
    QuestionOut,
    SessionCreate,
    SessionOut,
    SuggestionOut,
    SuggestionsOut,
    SuggestionsRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter()
DbDep = Annotated[Session, Depends(get_db)]
ProviderDep = Annotated[IndexProvider, Depends(get_index_provider)]
ProfileDep = Annotated[ProfileClient, Depends(get_profile_client)]
CatalogDep = Annotated[CatalogClient, Depends(get_catalog_client)]
RunnerDep = Annotated[AgentRunner, Depends(get_agent_runner)]
USER_ID = 1


def _session_out(row: SessionRow) -> SessionOut:
    return SessionOut(
        id=row.id,
        required_tags=list(row.required_tags),
        excluded_tags=list(row.excluded_tags),
        preferred_tags=list(row.preferred_tags),
        status=row.status,
    )


@router.post("/sessions", status_code=201, response_model=SessionOut)
def create_session(
    body: SessionCreate, db: DbDep, provider: ProviderDep, profile_client: ProfileDep
) -> SessionOut:
    profile = profile_client.profile()
    index = provider.get()
    vec = want_vector(index, profile.favorites, profile.favorite_cuisines)
    row = SessionRow(
        user_id=USER_ID,
        want_vec=[float(x) for x in vec] if vec is not None else None,
        required_tags=body.required_tags,
        excluded_tags=body.excluded_tags,
        preferred_tags=body.preferred_tags,
        shown_dish_ids=[],
    )
    db.add(row)
    db.commit()
    return _session_out(row)


def _lock_session(db: Session, session_id: UUID) -> SessionRow:
    # Any exception before the commit leaves the transaction uncommitted: nothing is written.
    row = db.execute(
        select(SessionRow).where(SessionRow.id == session_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("session not found")
    return row


def _state_from_row(row: SessionRow) -> SessionState:
    return SessionState(
        required=frozenset(row.required_tags),
        excluded=frozenset(row.excluded_tags),
        preferred=frozenset(row.preferred_tags),
        want_vec=np.asarray(row.want_vec, dtype=np.float32) if row.want_vec is not None else None,
        shown=tuple(row.shown_dish_ids),
        tag_weights=dict(row.tag_weights),
        asked_tags=tuple(row.asked_tags),
        agent_questions=row.agent_questions,
        pending_question=row.pending_question,
        intent_text=row.intent_text,
    )


def _finish(
    db: Session,
    row: SessionRow,
    result: AgentResult,
    free_text: str | None,
    answered: bool = False,
) -> SuggestionsOut:
    """Persist what the graph returned and build the response (shared by both routes)."""
    if result.kind == "rephrase":
        db.rollback()
        return SuggestionsOut(
            suggestions=[], exhausted=False, message=result.message, kind="rephrase"
        )
    if result.exhausted:
        # An answer that took effect is kept even when nothing is left to show.
        if answered:
            db.commit()
        else:
            db.rollback()
        return SuggestionsOut(suggestions=[], exhausted=True, message=EXHAUSTED_MESSAGE)

    st = result.state
    row.required_tags = sorted(st.required)
    row.excluded_tags = sorted(st.excluded)
    row.preferred_tags = sorted(st.preferred)
    row.want_vec = [float(x) for x in st.want_vec] if st.want_vec is not None else None
    row.intent_text = st.intent_text
    row.tag_weights = dict(st.tag_weights)
    row.shown_dish_ids = list(st.shown)
    row.asked_tags = list(st.asked_tags)
    row.pending_question = st.pending_question
    row.agent_questions = st.agent_questions
    if free_text is not None:
        db.add(SessionEvent(session_id=row.id, type="free_text", payload={"text": free_text}))

    if result.kind == "question":
        q = result.question
        assert q is not None
        db.add(
            SessionEvent(
                session_id=row.id,
                type="question",
                payload={"tag": q.tag, "source": result.source},
            )
        )
        db.commit()
        return SuggestionsOut(
            suggestions=[],
            exhausted=False,
            message=None,
            kind="question",
            source=result.source,  # type: ignore[arg-type]
            question=QuestionOut(tag=q.tag, text=q.text, skippable=result.agent_asked),
        )

    has_want = result.ctx.want_vec is not None
    out = []
    for c in result.picks:
        meta = result.index.meta[c.dish_id]
        out.append(
            SuggestionOut(
                id=c.dish_id,
                name=meta.name,
                restaurant_id=c.restaurant_id,
                restaurant_name=meta.restaurant_name,
                price=meta.price,
                description=meta.description,
                tags=meta.tags,
                reason=result.reasons.get(c.dish_id)
                or reason_for(meta, result.ctx, has_want=has_want),
                score=float(c.score),
            )
        )
    ids = [c.dish_id for c in result.picks]
    db.add(
        SessionEvent(
            session_id=row.id,
            type="suggestions",
            payload={"dish_ids": ids, "source": result.source},
        )
    )
    db.commit()
    return SuggestionsOut(
        suggestions=out,
        exhausted=False,
        message=result.message,
        source=result.source,  # type: ignore[arg-type]
        matching=result.matching,
        required_tags=sorted(st.required),
    )


@router.post("/sessions/{session_id}/suggestions", response_model=SuggestionsOut)
def suggestions(
    session_id: UUID,
    db: DbDep,
    runner: RunnerDep,
    body: SuggestionsRequest | None = None,
) -> SuggestionsOut:
    body = body or SuggestionsRequest()
    row = _lock_session(db, session_id)
    result = runner.run(_state_from_row(row), AgentRequest(free_text=body.free_text, ask=body.ask))
    applied = body.free_text if result.state.intent_text == body.free_text else None
    return _finish(db, row, result, applied)


@router.post("/sessions/{session_id}/answers", response_model=SuggestionsOut)
def answers(session_id: UUID, body: AnswerRequest, db: DbDep, runner: RunnerDep) -> SuggestionsOut:
    row = _lock_session(db, session_id)
    if row.pending_question is None or body.tag != row.pending_question:
        raise DomainError("no such question is pending")
    # Record the answer first; any exception from the graph leaves it all uncommitted.
    # A skip records no weight: the tag stays asked (never asked again) and the user gets dishes.
    if body.answer != "skip":
        row.tag_weights = {**row.tag_weights, body.tag: 1.0 if body.answer == "yes" else -1.0}
    row.pending_question = None
    db.add(
        SessionEvent(
            session_id=row.id, type="answer", payload={"tag": body.tag, "answer": body.answer}
        )
    )
    request = AgentRequest(allow_question=body.answer != "skip")
    result = runner.run(_state_from_row(row), request)
    return _finish(db, row, result, None, answered=True)


def _shown_dish(row: SessionRow, dish_id: int) -> None:
    if dish_id not in row.shown_dish_ids:
        raise DomainError("dish was not shown in this session")


@router.post("/sessions/{session_id}/feedback", response_model=SuggestionsOut)
def feedback(
    session_id: UUID,
    body: FeedbackRequest,
    db: DbDep,
    provider: ProviderDep,
    profile_client: ProfileDep,
    runner: RunnerDep,
) -> SuggestionsOut:
    row = _lock_session(db, session_id)
    _shown_dish(row, body.dish_id)
    index = provider.get()
    pos = index.row_of(body.dish_id)
    if pos is None:
        raise DomainError("dish is not in the catalog")
    want = np.asarray(row.want_vec, dtype=np.float32) if row.want_vec is not None else None
    new_want = rocchio(want, index.embeddings[pos], body.rating)
    row.want_vec = [float(x) for x in new_want] if new_want is not None else None
    row.tag_weights = adjust_tag_weights(
        row.tag_weights, dish_tag_list(index.meta[body.dish_id].tags), body.rating
    )
    db.add(
        SessionEvent(
            session_id=row.id,
            type="feedback",
            payload={"dish_id": body.dish_id, "rating": body.rating},
        )
    )
    # Long-term learning is best effort: a Profile failure never fails the thumb, no retry.
    learning: Literal["saved", "failed", "none"] = "none"
    nudges = thumb_nudges(dish_tag_list(index.meta[body.dish_id].tags), body.rating)
    if nudges:  # Profile rejects an empty list
        try:
            profile_client.nudge(nudges)
            learning = "saved"
        except DomainError:
            logger.warning("thumb long-term nudge failed")
            learning = "failed"
    result = runner.run(_state_from_row(row), AgentRequest(allow_question=False))
    out = _finish(db, row, result, None, answered=True)
    out.learning = learning
    return out


@router.post("/sessions/{session_id}/never-show", response_model=SuggestionsOut)
def never_show(
    session_id: UUID,
    body: NeverShowRequest,
    db: DbDep,
    provider: ProviderDep,
    profile_client: ProfileDep,
    runner: RunnerDep,
) -> SuggestionsOut:
    row = _lock_session(db, session_id)
    _shown_dish(row, body.dish_id)
    index = provider.get()
    pos = index.row_of(body.dish_id)
    if pos is None:
        raise DomainError("dish is not in the catalog")
    if body.scope == "restaurant":
        pref_type, value = "banned_restaurant", str(index.restaurant_ids[pos])
    elif body.scope == "dish":
        pref_type, value = "banned_dish", str(body.dish_id)
    else:
        assert body.ingredient is not None
        if body.ingredient not in index.meta[body.dish_id].tags.get("ingredient", []):
            raise DomainError("ingredient is not on this dish")
        pref_type, value = "hated_ingredient", body.ingredient
    # Profile first: if it fails nothing has been written to the session.
    profile_client.add_hard_pref(pref_type, value)
    db.add(
        SessionEvent(
            session_id=row.id,
            type="never_show",
            payload={"dish_id": body.dish_id, "scope": body.scope},
        )
    )
    result = runner.run(_state_from_row(row), AgentRequest(allow_question=False))
    return _finish(db, row, result, None, answered=True)


@router.post("/sessions/{session_id}/orders", status_code=201, response_model=OrderOut)
def create_order(
    session_id: UUID,
    body: OrderRequest,
    db: DbDep,
    provider: ProviderDep,
    profile_client: ProfileDep,
    catalog_client: CatalogDep,
) -> OrderOut:
    row = _lock_session(db, session_id)
    _shown_dish(row, body.dish_id)
    profile = profile_client.profile()
    # Re-check Profile bans at order time; `shown` and session tags are ignored by design.
    if not is_eligible(provider.get(), profile, body.dish_id):
        raise DomainError("dish is no longer available")
    # Restaurant and tags come from Catalog, never from the request.
    dish = catalog_client.dish(body.dish_id)
    order_id = profile_client.create_order(dish.id, dish.restaurant_id, dish_tag_list(dish.tags))
    db.add(
        SessionEvent(
            session_id=row.id,
            type="order",
            payload={"dish_id": body.dish_id, "order_id": order_id},
        )
    )
    db.commit()
    return OrderOut(order_id=order_id, dish_id=body.dish_id)


@router.post("/sessions/{session_id}/relax", response_model=SessionOut)
def relax_session(session_id: UUID, db: DbDep) -> SessionOut:
    row = _lock_session(db, session_id)
    required, excluded, weights = relax(row.required_tags, row.excluded_tags, row.tag_weights)
    row.required_tags = sorted(required)
    row.excluded_tags = sorted(excluded)
    row.tag_weights = weights
    db.add(SessionEvent(session_id=row.id, type="relax", payload={}))
    db.commit()
    return _session_out(row)


@router.get("/sessions/{session_id}/debug", response_model=DebugOut)
def debug(session_id: UUID, db: DbDep) -> DebugOut:
    """Read-only view of the session state for the UI: no lock, no writes, no commit."""
    row = db.get(SessionRow, session_id)
    if row is None:
        raise NotFoundError("session not found")
    events = db.scalars(
        select(SessionEvent)
        .where(SessionEvent.session_id == session_id)
        .order_by(SessionEvent.id.desc())
        .limit(20)
    ).all()
    return DebugOut(
        session_id=row.id,
        status=row.status,
        required_tags=list(row.required_tags),
        excluded_tags=list(row.excluded_tags),
        preferred_tags=list(row.preferred_tags),
        tag_weights=dict(row.tag_weights),
        shown_count=len(row.shown_dish_ids),
        asked_tags=list(row.asked_tags),
        pending_question=row.pending_question,
        intent_text=row.intent_text,
        agent_questions=row.agent_questions,
        events=[
            EventOut(id=e.id, type=e.type, payload=e.payload, created_at=e.created_at)
            for e in reversed(events)
        ],
    )
