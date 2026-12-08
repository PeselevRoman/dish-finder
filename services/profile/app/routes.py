from typing import Annotated

from dish_common import ConflictError, NotFoundError
from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deps import get_session
from app.models import DemoUser, HardPref, Order, Preferable
from app.nudges import apply_nudges
from app.orders import record_order
from app.schemas import (
    FavoriteCuisinesIn,
    FavoritesIn,
    HardPrefIn,
    HardPrefOut,
    NudgesIn,
    OrderIn,
    OrderOut,
    PreferableIn,
    PreferableOut,
    ProfileOut,
)

router = APIRouter()
SessionDep = Annotated[Session, Depends(get_session)]
USER_ID = 1


def _ensure_user(session: Session) -> None:
    session.execute(pg_insert(DemoUser).values(id=USER_ID).on_conflict_do_nothing())


def _profile(session: Session) -> ProfileOut:
    hard = session.scalars(
        select(HardPref).where(HardPref.user_id == USER_ID).order_by(HardPref.id)
    ).all()
    prefs = session.scalars(
        select(Preferable).where(Preferable.user_id == USER_ID).order_by(Preferable.id)
    ).all()
    return ProfileOut(
        favorites=[int(p.value) for p in prefs if p.type == "dish"],
        favorite_cuisines=[p.value for p in prefs if p.type == "favorite_cuisine"],
        hard_prefs=[HardPrefOut.model_validate(h) for h in hard],
        preferables=[PreferableOut.model_validate(p) for p in prefs],
    )


@router.get("/profile", response_model=ProfileOut)
def get_profile(session: SessionDep) -> ProfileOut:
    return _profile(session)


@router.put("/profile/favorites", response_model=ProfileOut)
def put_favorites(body: FavoritesIn, session: SessionDep) -> ProfileOut:
    _ensure_user(session)
    session.execute(
        delete(Preferable).where(Preferable.user_id == USER_ID, Preferable.type == "dish")
    )
    for dish_id in dict.fromkeys(body.dish_ids):
        session.add(Preferable(user_id=USER_ID, type="dish", value=str(dish_id), weight=1.0))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictError("Favorites were modified concurrently; retry") from None
    return _profile(session)


@router.put("/profile/favorite-cuisines", response_model=ProfileOut)
def put_favorite_cuisines(body: FavoriteCuisinesIn, session: SessionDep) -> ProfileOut:
    _ensure_user(session)
    session.execute(
        delete(Preferable).where(
            Preferable.user_id == USER_ID, Preferable.type == "favorite_cuisine"
        )
    )
    for cuisine in body.cuisines:
        session.add(
            Preferable(user_id=USER_ID, type="favorite_cuisine", value=cuisine.value, weight=1.0)
        )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictError("Favorite cuisines were modified concurrently; retry") from None
    return _profile(session)


@router.post("/profile/hard-prefs", response_model=HardPrefOut, status_code=201)
def add_hard_pref(body: HardPrefIn, session: SessionDep) -> HardPref:
    _ensure_user(session)
    pref = HardPref(
        user_id=USER_ID, type=body.type.value, value=body.value, source=body.source.value
    )
    session.add(pref)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictError("Hard preference already exists") from None
    return pref


@router.delete("/profile/hard-prefs/{pref_id}", status_code=204)
def delete_hard_pref(pref_id: int, session: SessionDep) -> Response:
    pref = session.get(HardPref, pref_id)
    if pref is None or pref.user_id != USER_ID:
        raise NotFoundError(f"Hard preference {pref_id} not found")
    session.delete(pref)
    session.commit()
    return Response(status_code=204)


@router.post("/profile/preferables", response_model=PreferableOut, status_code=201)
def add_preferable(body: PreferableIn, session: SessionDep) -> Preferable:
    _ensure_user(session)
    pref = Preferable(user_id=USER_ID, type=body.type.value, value=body.value, weight=body.weight)
    session.add(pref)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictError("Preferable already exists") from None
    return pref


@router.post("/profile/reset", status_code=204)
def reset_profile(session: SessionDep) -> Response:
    for model in (HardPref, Preferable, Order):
        session.execute(delete(model).where(model.user_id == USER_ID))
    _ensure_user(session)
    session.commit()
    return Response(status_code=204)


@router.post("/profile/orders", response_model=OrderOut, status_code=201)
def create_order(body: OrderIn, session: SessionDep) -> Order:
    try:
        order = record_order(session, body.dish_id, body.restaurant_id, body.tags)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return order


@router.post("/profile/nudges", status_code=204)
def create_nudges(body: NudgesIn, session: SessionDep) -> Response:
    try:
        _ensure_user(session)
        apply_nudges(session, [(n.tag, n.delta) for n in body.tags])
        session.commit()
    except Exception:
        session.rollback()
        raise
    return Response(status_code=204)
