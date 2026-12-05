"""Frozen value types shared by the recommender pipeline."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Exclusions:
    banned_restaurants: frozenset[int]
    banned_dishes: frozenset[int]
    hated_ingredients: frozenset[str]


@dataclass(frozen=True)
class SessionTags:
    required: frozenset[str]
    excluded: frozenset[str]
    preferred: frozenset[str]


@dataclass(frozen=True)
class LongTerm:
    tag_weights: Mapping[str, float]
    restaurant_weights: Mapping[int, float]


@dataclass(frozen=True)
class Context:
    exclusions: Exclusions
    session_tags: SessionTags
    long_term: LongTerm
    want_vec: np.ndarray | None
    shown: frozenset[int]
    session_tag_weights: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Candidate:
    dish_id: int
    restaurant_id: int
    score: float
