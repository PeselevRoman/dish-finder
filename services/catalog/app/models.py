from decimal import Decimal

from sqlalchemy import ARRAY, REAL, Boolean, ForeignKey, MetaData, Numeric, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "catalog"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Restaurant(Base):
    __tablename__ = "restaurant"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    cuisine: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class Dish(Base):
    __tablename__ = "dish"

    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.restaurant.id"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(REAL))
    embedding_model: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(Text)
    photo_credit: Mapped[str | None] = mapped_column(Text)
    photo_credit_url: Mapped[str | None] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class DishTag(Base):
    __tablename__ = "dish_tag"

    dish_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.dish.id"), primary_key=True)
    group: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, primary_key=True)


class CuisinePhoto(Base):
    __tablename__ = "cuisine_photo"

    cuisine: Mapped[str] = mapped_column(Text, primary_key=True)
    photo_url: Mapped[str] = mapped_column(Text)
    photo_credit: Mapped[str] = mapped_column(Text)
    photo_credit_url: Mapped[str] = mapped_column(Text)
