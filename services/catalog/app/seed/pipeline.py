"""Seed pipeline: sample rows -> tagged, embedded catalog -> one-transaction load."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from dish_common.vocabulary import GROUP_ENUMS, DishType, Ingredient, TagGroup
from dish_embeddings import EmbeddingProvider
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Dish, DishTag, Restaurant
from app.seed.enrich import Enricher
from app.seed.ingredients import dish_ingredients
from app.seed.mapping import map_cuisine, map_diet, map_flavor, map_price, map_spice
from app.seed.photos import NullPhotoProvider, Photo, PhotoProvider
from app.seed.pricing import price_ils
from app.seed.restaurants import assign, build_restaurants
from app.seed.rows import RawDish


@dataclass
class RestaurantRecord:
    id: int
    name: str
    cuisine: str


@dataclass
class DishRecord:
    id: int
    restaurant_id: int
    name: str
    description: str
    price: Decimal
    embedding: list[float]
    embedding_model: str
    tags: list[tuple[str, str]]
    published: bool = True
    photo_url: str | None = None
    photo_credit: str | None = None
    photo_credit_url: str | None = None


@dataclass
class CatalogData:
    restaurants: list[RestaurantRecord]
    dishes: list[DishRecord]
    fallback_count: int = 0
    embedding_model: str = ""
    embedding_dimensions: int = 0
    photos_rate_limited: bool = False
    photos_unauthorized: bool = False


@dataclass(frozen=True)
class LoadReport:
    restaurants: int
    dishes: int
    tags: int
    deleted_restaurants: int
    deleted_dishes: int
    deleted_tags: int


def embedding_text(row: RawDish) -> str:
    cuisine = map_cuisine(row.cuisine).value
    return (
        f"{row.dish_name}. {row.description}. Cuisine: {cuisine}. "
        f"Ingredients: {row.ingredients.strip()}."
    )


def _tags(row: RawDish, enrichment) -> list[tuple[str, str]]:
    tags: list[tuple[str, str]] = [
        ("cuisine", map_cuisine(row.cuisine).value),
        *(("diet", d.value) for d in map_diet(row.dietary_tags)),
        ("spice", map_spice(row.spice_level).value),
        ("temperature", enrichment.temperature.value),
        ("flavor", map_flavor(row.flavor_profile).value),
        ("price", map_price(row.price_range).value),
        ("dish_type", enrichment.dish_type.value),
        *(("ingredient", i.value) for i in dish_ingredients(row.ingredients)),
    ]
    if enrichment.weight is not None:
        tags.append(("weight", enrichment.weight.value))
    return sorted(tags)


def _validate(data: CatalogData) -> None:
    allowed = {g.value: {m.value for m in GROUP_ENUMS[g]} for g in TagGroup}
    for dish in data.dishes:
        if len(dish.embedding) != data.embedding_dimensions:
            raise ValueError(
                f"dish {dish.id}: embedding has {len(dish.embedding)} values, "
                f"expected {data.embedding_dimensions} dimensions"
            )
        for group, value in dish.tags:
            if group not in allowed or value not in allowed[group]:
                raise ValueError(f"dish {dish.id}: tag {group}={value!r} is not in the vocabulary")


def _photo_fields(photo: Photo | None) -> dict[str, str | None]:
    if photo is None:
        return {}
    return {
        "photo_url": photo.url,
        "photo_credit": photo.credit,
        "photo_credit_url": photo.credit_url,
    }


def build_catalog(
    rows: list[RawDish],
    enricher: Enricher,
    embedder: EmbeddingProvider,
    photos: PhotoProvider | None = None,
    after_enrichment: Callable[[], None] | None = None,
) -> CatalogData:
    """Pure given its inputs. Raises ValueError on invalid data, before any database access.

    `after_enrichment` runs once enrichment is done and before any embedding call; it may raise
    to stop the run before the (billed) embedding step. `photos` (default: none) is asked once
    per dish type that occurs; a dish gets all three photo fields or none.
    """
    if photos is None:
        photos = NullPhotoProvider()
    rows = sorted(rows, key=lambda r: r.dish_id)
    enrichments = enricher.enrich_many(rows)
    if after_enrichment is not None:
        after_enrichment()
    missing = [r.dish_id for r in rows if r.dish_id not in enrichments]
    if missing:
        raise ValueError(f"enricher returned nothing for dishes {missing[:5]}")
    restaurants = build_restaurants(sorted({map_cuisine(r.cuisine) for r in rows}))
    placement = assign(rows, restaurants)
    vectors = embedder.embed_documents([embedding_text(r) for r in rows])
    if len(vectors) != len(rows):
        raise ValueError(f"embedder returned {len(vectors)} vectors for {len(rows)} dishes")
    tag_lists = {row.dish_id: _tags(row, enrichments[row.dish_id]) for row in rows}
    photo_by_type = {}
    for dish_type in DishType:
        if any(("dish_type", dish_type.value) in tags for tags in tag_lists.values()):
            photo_by_type[dish_type.value] = photos.photo_for(dish_type)
    dishes = [
        DishRecord(
            id=row.dish_id,
            restaurant_id=placement[row.dish_id],
            name=row.dish_name,
            description=row.description,
            price=price_ils(map_price(row.price_range), row.dish_id),
            embedding=[float(x) for x in vec],
            embedding_model=embedder.model_id,
            tags=tag_lists[row.dish_id],
            **_photo_fields(photo_by_type.get(dict(tag_lists[row.dish_id])["dish_type"])),
        )
        for row, vec in zip(rows, vectors, strict=True)
    ]
    data = CatalogData(
        restaurants=[RestaurantRecord(r.id, r.name, r.cuisine.value) for r in restaurants],
        dishes=dishes,
        fallback_count=getattr(enricher, "fallback_count", 0),
        embedding_model=embedder.model_id,
        embedding_dimensions=embedder.dimensions,
        photos_rate_limited=photos.rate_limited,
        photos_unauthorized=photos.unauthorized,
    )
    _validate(data)
    return data


def load_catalog(session: Session, data: CatalogData) -> LoadReport:
    """Replace all catalog rows with `data`; flushes only, so the caller's transaction decides.

    Use inside `session_scope(engine)`: one commit on success, full rollback on any error.
    """
    deleted_tags = session.scalar(select(func.count()).select_from(DishTag)) or 0
    deleted_dishes = session.scalar(select(func.count()).select_from(Dish)) or 0
    deleted_restaurants = session.scalar(select(func.count()).select_from(Restaurant)) or 0
    session.execute(delete(DishTag))
    session.execute(delete(Dish))
    session.execute(delete(Restaurant))
    session.add_all(Restaurant(id=r.id, name=r.name, cuisine=r.cuisine) for r in data.restaurants)
    session.flush()
    session.add_all(
        Dish(
            id=d.id,
            restaurant_id=d.restaurant_id,
            name=d.name,
            description=d.description,
            price=d.price,
            embedding=d.embedding,
            embedding_model=d.embedding_model,
            photo_url=d.photo_url,
            photo_credit=d.photo_credit,
            photo_credit_url=d.photo_credit_url,
            published=d.published,
        )
        for d in data.dishes
    )
    session.flush()
    tag_rows = [DishTag(dish_id=d.id, group=g, value=v) for d in data.dishes for g, v in d.tags]
    session.add_all(tag_rows)
    session.flush()
    return LoadReport(
        restaurants=len(data.restaurants),
        dishes=len(data.dishes),
        tags=len(tag_rows),
        deleted_restaurants=deleted_restaurants,
        deleted_dishes=deleted_dishes,
        deleted_tags=deleted_tags,
    )


def summarize(data: CatalogData) -> str:
    per_group: Counter[str] = Counter()
    per_value: Counter[str] = Counter()
    for dish in data.dishes:
        for group, value in dish.tags:
            per_group[group] += 1
            if group == "dish_type":
                per_value[value] += 1
    n = len(data.dishes)
    other = per_value["other"]
    share = 100 * other / n if n else 0.0
    lines = [f"restaurants: {len(data.restaurants)}", f"dishes: {n}", "tags per group:"]
    lines += [f"  {g.value}: {per_group[g.value]}" for g in TagGroup]
    avg = per_group["ingredient"] / n if n else 0.0
    lines.append(f"ingredient vocabulary: {len(Ingredient)}")
    lines.append(f"average ingredient tags per dish: {avg:.2f}")
    lines.append(f"dish_type other: {other} ({share:.1f}%)")
    lines.append(f"enrichment fallbacks: {data.fallback_count}")
    photo_types = {dict(d.tags)["dish_type"] for d in data.dishes if d.photo_url}
    photo_line = (
        f"photos: {len(photo_types)} of {len(DishType)} dish types, "
        f"{sum(1 for d in data.dishes if d.photo_url)} dishes"
    )
    if data.photos_rate_limited:
        photo_line += " (unsplash rate limited)"
    if data.photos_unauthorized:
        photo_line += " (unsplash key rejected)"
    lines.append(photo_line)
    return "\n".join(lines)
