"""Deterministic, tag-grounded reason strings."""

from app.domain import Context
from app.index import DishMeta


def _phrase(text: str) -> str:
    return text.replace("_", " ")


# ctx is unused for now; it is part of the interface for later tasks.
def reason_for(meta: DishMeta, ctx: Context, has_want: bool) -> str:
    parts = [
        _phrase(meta.tags[group][0]) for group in ("cuisine", "dish_type") if meta.tags.get(group)
    ]
    if not parts:
        first = next((vals[0] for vals in meta.tags.values() if vals), None)
        parts = [_phrase(first) if first else (meta.name or "Suggested dish")]
    text = " ".join(parts)
    text = text[:1].upper() + text[1:]
    if has_want:
        text += ", similar to your favorites"
    return text
