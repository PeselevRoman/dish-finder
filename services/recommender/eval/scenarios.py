"""Eval scenarios: a TOML file of [[scenario]] tables, validated on load."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from app.tags import parse_tag

SPLITS = ("tune", "holdout")

_KEYS = {
    "id",
    "name",
    "split",
    "favorite_dish_ids",
    "favorite_cuisines",
    "hated_ingredients",
    "tag_weights",
    "answers",
    "required",
    "excluded",
    "preferred",
    "free_text",
    "must",
    "hit",
    "like_x",
}


@dataclass(frozen=True)
class Rule:
    all_of: frozenset[str] = frozenset()
    none_of: frozenset[str] = frozenset()
    any_of: frozenset[str] = frozenset()  # empty: no constraint; else at least one present


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    split: Literal["tune", "holdout"]
    favorite_dish_ids: tuple[int, ...] = ()
    favorite_cuisines: tuple[str, ...] = ()
    hated_ingredients: frozenset[str] = frozenset()
    tag_weights: Mapping[str, float] = field(default_factory=dict)
    answers: Mapping[str, float] = field(default_factory=dict)  # session yes/no answers
    required: frozenset[str] = frozenset()
    excluded: frozenset[str] = frozenset()
    preferred: frozenset[str] = frozenset()
    free_text: str | None = None
    must: Rule = Rule()
    hit: Rule = Rule()
    like_x: bool = False


def _tags(sid: str, values: list[str]) -> frozenset[str]:
    out = set()
    for raw in values:
        try:
            out.add(parse_tag(raw))
        except ValueError as exc:
            raise ValueError(f"scenario {sid}: {exc}") from None
    return frozenset(out)


def _cuisines(sid: str, values: list[str]) -> tuple[str, ...]:
    _tags(sid, [f"cuisine:{v}" for v in values])
    return tuple(values)


def _ingredients(sid: str, values: list[str]) -> frozenset[str]:
    _tags(sid, [f"ingredient:{v}" for v in values])
    return frozenset(values)


def _weights(sid: str, raw: Mapping[str, float]) -> dict[str, float]:
    _tags(sid, list(raw))  # validates every key
    return {k: float(v) for k, v in raw.items()}


def _dish_ids(sid: str, values: list) -> tuple[int, ...]:
    for v in values:
        if not isinstance(v, int) or isinstance(v, bool):
            raise TypeError(f"scenario {sid}: favorite_dish_ids must be integers, got {v!r}")
    return tuple(values)


def _answers(sid: str, raw: Mapping[str, float]) -> dict[str, float]:
    _tags(sid, list(raw))  # validates every tag
    return {k: float(v) for k, v in raw.items()}


def _rule(sid: str, raw: Mapping) -> Rule:
    extra = set(raw) - {"all_of", "none_of", "any_of"}
    if extra:
        raise ValueError(f"scenario {sid}: unknown rule key {min(extra)}")
    return Rule(
        _tags(sid, raw.get("all_of", [])),
        _tags(sid, raw.get("none_of", [])),
        _tags(sid, raw.get("any_of", [])),
    )


def load_scenarios(path: Path) -> list[Scenario]:
    data = tomllib.loads(Path(path).read_text())
    out: list[Scenario] = []
    seen: set[str] = set()
    for raw in data.get("scenario", []):
        sid = str(raw.get("id", ""))
        if sid in seen:
            raise ValueError(f"duplicate scenario id {sid}")
        seen.add(sid)
        extra = set(raw) - _KEYS
        if extra:
            raise ValueError(f"scenario {sid}: unknown key {min(extra)}")
        split = raw.get("split")
        if split not in SPLITS:
            raise ValueError(f"scenario {sid}: split must be one of {SPLITS}, got {split!r}")
        out.append(
            Scenario(
                id=sid,
                name=raw["name"],
                split=split,
                favorite_dish_ids=_dish_ids(sid, raw.get("favorite_dish_ids", [])),
                favorite_cuisines=_cuisines(sid, raw.get("favorite_cuisines", [])),
                hated_ingredients=_ingredients(sid, raw.get("hated_ingredients", [])),
                tag_weights=_weights(sid, raw.get("tag_weights", {})),
                answers=_answers(sid, raw.get("answers", {})),
                required=_tags(sid, raw.get("required", [])),
                excluded=_tags(sid, raw.get("excluded", [])),
                preferred=_tags(sid, raw.get("preferred", [])),
                free_text=raw.get("free_text"),
                must=_rule(sid, raw.get("must", {})),
                hit=_rule(sid, raw.get("hit", {})),
                like_x=bool(raw.get("like_x", False)),
            )
        )
    return out
