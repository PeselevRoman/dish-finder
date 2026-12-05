"""Pure yes/no question picker: the tag that best splits the candidate set."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.domain import Candidate
from app.index import CatalogIndex

TARGET_COUNT = 5

GROUP_PRIORITY = (
    "weight",
    "temperature",
    "spice",
    "diet",
    "cuisine",
    "dish_type",
    "flavor",
    "ingredient",
    "price",
)
_PRIORITY = {g: i for i, g in enumerate(GROUP_PRIORITY)}

_TEMPLATES = {
    "weight": "Something {}?",
    "temperature": "Something {}?",
    "spice": "Spice level: {}?",
    "diet": "{}?",
    "cuisine": "In the mood for {}?",
    "dish_type": "Looking for {}?",
    "flavor": "Something {}?",
    "ingredient": "Would you like {} in it?",
    "price": "Something {}?",
}
_VALUE_TEXT = {
    "hot_dish": "hot",
    "cold_dish": "cold",
}


@dataclass(frozen=True)
class Question:
    tag: str
    text: str


def question_text(tag: str) -> str:
    group, _, value = tag.partition(":")
    value = _VALUE_TEXT.get(value, value).replace("_", " ")
    template = _TEMPLATES.get(group, "{}?")
    if group in ("cuisine", "diet"):
        value = value.capitalize()
    return template.format(value)


def best_question(
    index: CatalogIndex,
    candidates: Sequence[Candidate],
    *,
    asked: Collection[str],
    required: Collection[str],
    excluded: Collection[str],
) -> Question | None:
    rows = [r for c in candidates if (r := index.row_of(c.dish_id)) is not None]
    if not rows or not index.tag_columns:
        return None
    counts = index.tags[rows].sum(axis=0)
    n = len(rows)
    blocked = set(asked) | set(required) | set(excluded)

    def pick(*, ingredient: bool) -> str | None:
        best_key: tuple[int, int, str] | None = None
        best_tag: str | None = None
        for tag, col in index.tag_columns.items():
            count = int(counts[col])
            if tag in blocked or not 0 < count < n:
                continue
            group = tag.partition(":")[0]
            if (group == "ingredient") != ingredient:
                continue
            key = (abs(count - TARGET_COUNT), _PRIORITY.get(group, len(_PRIORITY)), tag)
            if best_key is None or key < best_key:
                best_key, best_tag = key, tag
        return best_tag

    # Ingredient questions are asked only when no other group splits the candidates.
    best_tag = pick(ingredient=False) or pick(ingredient=True)
    if best_tag is None:
        return None
    return Question(tag=best_tag, text=question_text(best_tag))
