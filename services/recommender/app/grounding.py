"""Reason grounding: a reason may only state vocabulary facts and prices the dish's data has."""

import re
from collections.abc import Sequence
from functools import lru_cache

from dish_common.vocabulary import GROUP_ENUMS, TagGroup

from app.index import CatalogIndex
from app.tags import tag

# Values too generic to count as a factual claim in a sentence ("a light lunch", "mid-day").
_SKIP_GROUPS = {TagGroup.weight, TagGroup.price}
_SKIP_VALUES = {"none", "other", "medium"}

# A price in either common notation: "₪45", "45 ₪", "45 shekels", "45 NIS".
_PRICE_RE = re.compile(
    r"(?:₪\s?(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s?(?:₪|shekels?|nis)(?![a-z]))", re.IGNORECASE
)

# A word before these negates the claim that follows it; "free" after a claim negates it too.
_NEGATED_BEFORE = re.compile(
    r"\b(?:no|not|without|non|never|rather than|instead of)\s+(?:[a-z]+\s+)?$"
)
_FREE_AFTER = re.compile(r"\s*free\b")

# Cooking methods that contain an ingredient word ("stir-fry" is not the ingredient "fry").
_COOKING_METHODS = re.compile(r"(?<![a-z])(?:stir|deep|pan|air) fr(?:y|ied|ies)(?![a-z])")

# Wording that is not a vocabulary value but claims one: "spicy" needs a hot dish. A mild dish
# or one without a spice tag may not be called spicy.
_ALIASES: tuple[tuple[frozenset[str], str], ...] = (
    (frozenset({"spice:medium", "spice:hot", "spice:very_hot"}), "spicy|fiery|super spicy"),
)


def dish_tags(index: CatalogIndex, dish_id: int) -> frozenset[str]:
    meta = index.meta[dish_id]
    return frozenset(tag(g, v) for g, values in meta.tags.items() for v in values)


def _term_pattern(term: str) -> str:
    # Plural-tolerant: "noodles" matches "noodle", "tomato" matches "tomatoes".
    if term.endswith("s"):
        return re.escape(term[:-1]) + "s?"
    return re.escape(term) + "(?:s|es)?"


@lru_cache(maxsize=1)
def _terms() -> tuple[tuple[frozenset[str], re.Pattern[str]], ...]:
    """(tags that ground the claim, whole-phrase pattern), longest phrase first."""
    found: dict[str, str] = {}
    for group, enum in GROUP_ENUMS.items():
        if group in _SKIP_GROUPS:
            continue
        for member in enum:
            if member.value in _SKIP_VALUES:
                continue
            found[tag(group.value, member.value)] = member.value.replace("_", " ").lower()
    ordered = sorted(found.items(), key=lambda kv: -len(kv[1]))
    terms = [
        (frozenset({t}), re.compile(rf"(?<![a-z]){_term_pattern(phrase)}(?![a-z])"))
        for t, phrase in ordered
    ]
    for grounding, words in _ALIASES:
        terms.append((grounding, re.compile(rf"(?<![a-z])(?:{words})(?![a-z])")))
    return tuple(terms)


def _claims(pattern: re.Pattern[str], text: str) -> bool:
    """True if the pattern appears in the text outside a negation ("no meat", "meat free")."""
    for m in pattern.finditer(text):
        if _NEGATED_BEFORE.search(text[: m.start()]) or _FREE_AFTER.match(text, m.end()):
            continue
        return True
    return False


def _price_figures(reason: str) -> list[float]:
    return [float(a or b) for a, b in _PRICE_RE.findall(reason)]


def ungrounded(index: CatalogIndex, dish_id: int, reason: str, allowed: Sequence[str] = ()) -> bool:
    """True if the reason states a vocabulary fact or price the dish's catalog data lacks.

    `allowed` are phrases the reason may name without claiming them for the dish, such as the
    names of the user's favorite dishes.
    """
    meta = index.meta[dish_id]
    own = dish_tags(index, dish_id)
    text = f"{meta.name} {meta.restaurant_name} {meta.description or ''}".lower().replace("-", " ")
    # A claim inside one of the dish's own longer tags is grounded too ("egg" in "egg noodle",
    # "hot" in "hot dish", "meat" in "grilled meat"). Hyphens read as spaces ("nut-free").
    own_text = " ".join(t.partition(":")[2].replace("_", " ") for t in own)
    remaining = _COOKING_METHODS.sub(" ", reason.lower().replace("-", " "))
    for phrase in sorted(allowed, key=len, reverse=True):
        remaining = remaining.replace(phrase.lower().replace("-", " "), " ")
    for grounding, pattern in _terms():
        if not pattern.search(remaining):
            continue
        claimed = _claims(pattern, remaining)
        remaining = pattern.sub(" ", remaining)  # a longer phrase consumes its own words
        if not claimed or grounding & own or pattern.search(text) or pattern.search(own_text):
            continue
        return True
    figures = _price_figures(reason)
    return bool(figures) and not any(abs(f - meta.price) < 1 for f in figures)
