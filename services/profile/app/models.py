from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, MetaData, Text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "profile"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class DemoUser(Base):
    __tablename__ = "demo_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HardPref(Base):
    __tablename__ = "hard_pref"
    __table_args__ = (UniqueConstraint("user_id", "type", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.demo_user.id"))
    type: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)


class Preferable(Base):
    __tablename__ = "preferable"
    __table_args__ = (UniqueConstraint("user_id", "type", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.demo_user.id"))
    type: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    weight: Mapped[float] = mapped_column(Float)


class Order(Base):
    __tablename__ = "order"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.demo_user.id"))
    dish_id: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    mock: Mapped[bool] = mapped_column(default=False, server_default="false")
