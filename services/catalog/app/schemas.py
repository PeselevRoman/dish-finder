from pydantic import BaseModel


class RestaurantOut(BaseModel):
    id: int
    name: str
    cuisine: str


class DishOut(BaseModel):
    id: int
    restaurant_id: int
    restaurant_name: str
    name: str
    description: str | None
    price: float
    cuisine: str
    tags: dict[str, list[str]]
    photo_url: str | None
    photo_credit: str | None
    photo_credit_url: str | None


class SnapshotDish(BaseModel):
    id: int
    restaurant_id: int
    name: str
    description: str | None
    price: float
    restaurant_name: str
    tags: dict[str, list[str]]
    embedding: list[float]


class Snapshot(BaseModel):
    version: str
    embedding_model: str | None
    dimensions: int | None
    dishes: list[SnapshotDish]


class CuisineOut(BaseModel):
    cuisine: str
    photo_url: str | None
    photo_credit: str | None
    photo_credit_url: str | None
