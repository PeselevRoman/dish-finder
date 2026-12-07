import hashlib
import json
from collections import defaultdict
from typing import Annotated

from dish_common import NotFoundError
from dish_common.vocabulary import Cuisine
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_session
from app.models import CuisinePhoto, Dish, DishTag, Restaurant
from app.schemas import CuisineOut, DishOut, RestaurantOut, Snapshot, SnapshotDish

router = APIRouter()
SessionDep = Annotated[Session, Depends(get_session)]


class SnapshotInconsistentError(Exception):
    """Published embeddings are mixed; surfaces as a 500 INTERNAL problem."""


def _tags(session: Session, dish_ids: list[int]) -> dict[int, dict[str, list[str]]]:
    result: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    if not dish_ids:
        return result
    rows = session.execute(
        select(DishTag.dish_id, DishTag.group, DishTag.value)
        .where(DishTag.dish_id.in_(dish_ids))
        .order_by(DishTag.dish_id, DishTag.group, DishTag.value)
    )
    for dish_id, group, value in rows:
        result[dish_id][group].append(value)
    return result


def _dish_out(dish: Dish, restaurant: Restaurant, tags: dict[str, list[str]]) -> DishOut:
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        restaurant_name=restaurant.name,
        name=dish.name,
        description=dish.description,
        price=dish.price,
        cuisine=restaurant.cuisine,
        tags=tags,
        photo_url=dish.photo_url,
        photo_credit=dish.photo_credit,
        photo_credit_url=dish.photo_credit_url,
    )


def _published_dishes():
    return (
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Dish.published.is_(True), Restaurant.active.is_(True))
    )


@router.get("/restaurants", response_model=list[RestaurantOut])
def list_restaurants(session: SessionDep) -> list[Restaurant]:
    stmt = select(Restaurant).where(Restaurant.active.is_(True)).order_by(Restaurant.id)
    return list(session.scalars(stmt))


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantOut)
def get_restaurant(restaurant_id: int, session: SessionDep) -> Restaurant:
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None or not restaurant.active:
        raise NotFoundError(f"Restaurant {restaurant_id} not found")
    return restaurant


@router.get("/cuisines", response_model=list[CuisineOut])
def list_cuisines(session: SessionDep) -> list[CuisineOut]:
    photos = {p.cuisine: p for p in session.scalars(select(CuisinePhoto))}
    return [
        CuisineOut(
            cuisine=c.value,
            photo_url=p.photo_url if (p := photos.get(c.value)) else None,
            photo_credit=p.photo_credit if p else None,
            photo_credit_url=p.photo_credit_url if p else None,
        )
        for c in Cuisine
    ]


@router.get("/dishes", response_model=list[DishOut])
def list_dishes(
    session: SessionDep,
    cuisine: Cuisine | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DishOut]:
    stmt = _published_dishes()
    if cuisine is not None:
        stmt = stmt.where(Restaurant.cuisine == cuisine.value)
    rows = session.execute(stmt.order_by(Dish.id).limit(limit).offset(offset)).all()
    tags = _tags(session, [dish.id for dish, _ in rows])
    return [_dish_out(dish, restaurant, tags.get(dish.id, {})) for dish, restaurant in rows]


@router.get("/dishes/{dish_id}", response_model=DishOut)
def get_dish(dish_id: int, session: SessionDep) -> DishOut:
    row = session.execute(_published_dishes().where(Dish.id == dish_id)).first()
    if row is None:
        raise NotFoundError(f"Dish {dish_id} not found")
    dish, restaurant = row
    return _dish_out(dish, restaurant, _tags(session, [dish_id]).get(dish_id, {}))


def _snapshot_version(model: str | None, dishes: list[SnapshotDish]) -> str:
    """Content hash: sha256 of canonical JSON {"embedding_model", "dishes"} (sorted keys,
    compact separators; dishes exactly as the snapshot returns them, in dish-id order)."""
    payload = {"embedding_model": model, "dishes": [d.model_dump(mode="json") for d in dishes]}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


@router.get("/snapshot", response_model=Snapshot)
def get_snapshot(session: SessionDep) -> Snapshot:
    rows = session.execute(
        _published_dishes().where(Dish.embedding.is_not(None)).order_by(Dish.id)
    ).all()
    models = {dish.embedding_model for dish, _ in rows}
    if None in models:
        raise SnapshotInconsistentError("published dish has an embedding but no embedding_model")
    lengths = {len(dish.embedding) for dish, _ in rows}
    if len(models) > 1:
        raise SnapshotInconsistentError(f"mixed embedding models: {sorted(map(str, models))}")
    if len(lengths) > 1:
        raise SnapshotInconsistentError(f"mixed embedding dimensions: {sorted(lengths)}")
    model = models.pop() if models else None
    dimensions = lengths.pop() if lengths else None
    ids = [dish.id for dish, _ in rows]
    tags = _tags(session, ids)
    dishes = [
        SnapshotDish(
            id=dish.id,
            restaurant_id=dish.restaurant_id,
            name=dish.name,
            description=dish.description,
            price=dish.price,
            restaurant_name=restaurant.name,
            tags=tags.get(dish.id, {}),
            embedding=list(dish.embedding),
        )
        for dish, restaurant in rows
    ]
    return Snapshot(
        version=_snapshot_version(model, dishes),
        embedding_model=model,
        dimensions=dimensions,
        dishes=dishes,
    )
