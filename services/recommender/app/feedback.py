"""Pure feedback math: Rocchio vector update, tag weights, relax and dish eligibility."""

from collections.abc import Iterable, Mapping
from typing import Literal

import numpy as np

from app.clients import ProfileData
from app.context import build_context
from app.domain import SessionTags
from app.index import CatalogIndex
from app.search import filter_mask
from app.tags import tag

ALPHA = 0.4
BETA = 0.4
TAG_STEP = 0.5
TAG_WEIGHT_LIMIT = 1.0

Rating = Literal["up", "down"]

# Long-term nudge per thumb, by tag group. Other groups are never learned from a thumb.
THUMB_STEP: dict[str, float] = {"cuisine": 0.06, "dish_type": 0.04, "ingredient": 0.02}


def _unit(vec: np.ndarray) -> np.ndarray | None:
    """L2-normalize without underflow: scale by the largest entry first (tiny vectors)."""
    if not np.all(np.isfinite(vec)):
        return None
    peak = float(np.max(np.abs(vec))) if vec.size else 0.0
    if peak <= 0.0:
        return None
    scaled = vec / peak
    return scaled / float(np.linalg.norm(scaled))


def rocchio(want: np.ndarray | None, dish_vec: np.ndarray, rating: Rating) -> np.ndarray | None:
    """Move the want vector toward (up) or away from (down) a dish; result is L2-normalized."""
    if want is None:
        if rating == "down":
            return None
        return _unit(np.asarray(dish_vec, dtype=np.float64))
    if want.shape != dish_vec.shape:
        return want
    delta = ALPHA * dish_vec if rating == "up" else -BETA * dish_vec
    result = want + delta
    unit = _unit(result)
    return want if unit is None else unit


def adjust_tag_weights(
    weights: Mapping[str, float], dish_tags: Iterable[str], rating: Rating
) -> dict[str, float]:
    step = TAG_STEP if rating == "up" else -TAG_STEP
    out = dict(weights)
    for t in dish_tags:
        value = out.get(t, 0.0) + step
        out[t] = max(-TAG_WEIGHT_LIMIT, min(TAG_WEIGHT_LIMIT, value))
    return out


MAX_THUMB_NUDGES = 40  # Profile accepts at most 40 tags per call


def thumb_nudges(dish_tags: Iterable[str], rating: Rating) -> list[tuple[str, float]]:
    """Cuisine first, then dish_type, then ingredients (sorted); at most MAX_THUMB_NUDGES."""
    sign = 1.0 if rating == "up" else -1.0
    out = []
    for t in dish_tags:
        step = THUMB_STEP.get(t.split(":", 1)[0])
        if step is not None:
            out.append((t, sign * step))
    order = {group: i for i, group in enumerate(THUMB_STEP)}
    out.sort(key=lambda n: (order[n[0].split(":", 1)[0]], n[0]))
    return out[:MAX_THUMB_NUDGES]


def dish_tag_list(tags: Mapping[str, list[str]]) -> list[str]:
    return sorted(tag(group, value) for group, values in tags.items() for value in values)


def relax(
    required: Iterable[str], excluded: Iterable[str], tag_weights: Mapping[str, float]
) -> tuple[frozenset[str], frozenset[str], dict[str, float]]:
    return frozenset(), frozenset(), {t: w for t, w in tag_weights.items() if w >= 0}


def is_eligible(index: CatalogIndex, profile: ProfileData, dish_id: int) -> bool:
    row = index.row_of(dish_id)
    if row is None:
        return False
    ctx = build_context(
        index, profile, SessionTags(frozenset(), frozenset(), frozenset()), None, ()
    )
    return bool(filter_mask(index, ctx)[row])
