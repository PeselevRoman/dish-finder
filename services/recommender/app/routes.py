from typing import Annotated
from uuid import UUID

import numpy as np
from dish_common import NotFoundError
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import ProfileClient
from app.context import build_context, want_vector
from app.deps import get_db, get_index_provider, get_profile_client
from app.domain import SessionTags
from app.models import SessionEvent, SessionRow
from app.provider import IndexProvider
from app.reason import reason_for
from app.schemas import SessionCreate, SessionOut, SuggestionOut, SuggestionsOut
from app.suggest import pick_suggestions
from app.tracing import get_tracer

router = APIRouter()
DbDep = Annotated[Session, Depends(get_db)]
ProviderDep = Annotated[IndexProvider, Depends(get_index_provider)]
ProfileDep = Annotated[ProfileClient, Depends(get_profile_client)]
USER_ID = 1
EXHAUSTED_MESSAGE = "No more dishes match right now."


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
    vec = want_vector(index, profile.favorites)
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


@router.post("/sessions/{session_id}/suggestions", response_model=SuggestionsOut)
def suggestions(
    session_id: UUID, db: DbDep, provider: ProviderDep, profile_client: ProfileDep
) -> SuggestionsOut:
    # Any exception before the commit leaves the transaction uncommitted: nothing is written.
    row = db.execute(
        select(SessionRow).where(SessionRow.id == session_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("session not found")
    profile = profile_client.profile()
    index = provider.get()
    stored = np.asarray(row.want_vec, dtype=np.float32) if row.want_vec is not None else None
    shown = list(row.shown_dish_ids)
    ctx = build_context(
        index,
        profile,
        SessionTags(
            frozenset(row.required_tags),
            frozenset(row.excluded_tags),
            frozenset(row.preferred_tags),
        ),
        stored,
        shown,
    )
    count = 2 if not shown else 3
    with get_tracer().span("search_dishes"):
        picks = pick_suggestions(index, ctx, count)
    if not picks:
        db.rollback()
        return SuggestionsOut(suggestions=[], exhausted=True, message=EXHAUSTED_MESSAGE)
    has_want = ctx.want_vec is not None
    out = []
    for c in picks:
        meta = index.meta[c.dish_id]
        out.append(
            SuggestionOut(
                id=c.dish_id,
                name=meta.name,
                restaurant_id=c.restaurant_id,
                restaurant_name=meta.restaurant_name,
                price=meta.price,
                description=meta.description,
                tags=meta.tags,
                reason=reason_for(meta, ctx, has_want=has_want),
                score=float(c.score),
            )
        )
    ids = [c.dish_id for c in picks]
    row.shown_dish_ids = shown + ids
    db.add(SessionEvent(session_id=row.id, type="suggestions", payload={"dish_ids": ids}))
    db.commit()
    return SuggestionsOut(suggestions=out, exhausted=False, message=None)
