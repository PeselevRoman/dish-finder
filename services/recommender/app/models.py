import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, MetaData, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "recommender"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


def _text_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(Text()), default=list, server_default="{}")


class SessionRow(Base):
    __tablename__ = "session"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(Integer)
    want_vec: Mapped[list[float] | None] = mapped_column(ARRAY(Float(24)), nullable=True)
    required_tags: Mapped[list[str]] = _text_array()
    excluded_tags: Mapped[list[str]] = _text_array()
    preferred_tags: Mapped[list[str]] = _text_array()
    shown_dish_ids: Mapped[list[int]] = mapped_column(
        ARRAY(Integer()), default=list, server_default="{}"
    )
    status: Mapped[str] = mapped_column(Text, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tag_weights: Mapped[dict[str, float]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    asked_tags: Mapped[list[str]] = _text_array()
    pending_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    intent_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_questions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SessionEvent(Base):
    __tablename__ = "session_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
