"""Build the per-request Context from the index, the profile and session input."""

import logging
from collections.abc import Iterable, Mapping

import numpy as np
from dish_common import UnavailableError

from app.clients import ProfileData
from app.domain import Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex

logger = logging.getLogger(__name__)


def want_vector(
    index: CatalogIndex,
    favorite_ids: Iterable[int],
    favorite_cuisines: Iterable[str] = (),
) -> np.ndarray | None:
    """L2-normalized mean of the parts: favorites mean and one centroid per cuisine, or None.

    Cuisines unknown to the index or without dishes are skipped.
    """
    if index.size == 0:
        return None
    parts: list[np.ndarray] = []
    rows = [r for r in (index.row_of(i) for i in favorite_ids) if r is not None]
    if rows:
        parts.append(index.embeddings[rows].mean(axis=0))
    for cuisine in favorite_cuisines:
        col = index.tag_column(f"cuisine:{cuisine}")
        if col is None:
            continue
        mask = index.tags[:, col]
        if mask.any():
            parts.append(index.embeddings[mask].mean(axis=0))
    if not parts:
        return None
    mean = np.mean(parts, axis=0)
    norm = float(np.linalg.norm(mean))
    if not np.isfinite(norm) or norm <= 1e-9:
        return None
    return mean / norm


def _ban_id(raw: str) -> int:
    # Fail closed: a ban we cannot read must never become "no ban". No raw value in the message.
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise UnavailableError("profile returned an unusable exclusion") from None


def _weight_id(kind: str, raw: str) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning("skipping non-numeric profile value of type %s", kind)
        return None


def build_context(
    index: CatalogIndex,
    profile: ProfileData,
    tags: SessionTags,
    want_vec: np.ndarray | None,
    shown: Iterable[int],
    session_tag_weights: Mapping[str, float] | None = None,
) -> Context:
    banned_restaurants: set[int] = set()
    banned_dishes: set[int] = set()
    hated: set[str] = set()
    for pref in profile.hard_prefs:
        if pref.type == "banned_restaurant":
            banned_restaurants.add(_ban_id(pref.value))
        elif pref.type == "banned_dish":
            banned_dishes.add(_ban_id(pref.value))
        elif pref.type == "hated_ingredient":
            hated.add(pref.value)
        else:
            raise UnavailableError("profile returned an unusable exclusion")

    tag_weights: dict[str, float] = {}
    restaurant_weights: dict[int, float] = {}
    for pref in profile.preferables:
        if pref.type == "tag":
            tag_weights[pref.value] = pref.weight
        elif pref.type == "restaurant" and (n := _weight_id(pref.type, pref.value)) is not None:
            restaurant_weights[n] = pref.weight

    vec = want_vec
    if vec is not None and not (
        isinstance(vec, np.ndarray) and vec.ndim == 1 and vec.shape[0] == index.dimensions
    ):
        logger.warning("ignoring want vector with unexpected shape")
        vec = None

    return Context(
        Exclusions(frozenset(banned_restaurants), frozenset(banned_dishes), frozenset(hated)),
        tags,
        LongTerm(tag_weights, restaurant_weights),
        vec,
        frozenset(shown),
        dict(session_tag_weights or {}),
    )
