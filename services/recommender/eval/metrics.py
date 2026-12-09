"""Eval metrics: compliance, hit@2, diversity and the ungrounded-reason check."""

import re
from collections.abc import Mapping, Sequence
from functools import lru_cache

from dish_common.vocabulary import GROUP_ENUMS, TagGroup

from app.index import CatalogIndex
from app.tags import tag
from eval.scenarios import Rule

# Values too generic to count as a factual claim in a sentence ("a light lunch", "mid-day").
_SKIP_GROUPS = {TagGroup.weight, TagGroup.price}
_SKIP_VALUES = {"none", "other", "medium"}

_PRICE_RE = re.compile(r"₪\s?(\d+(?:\.\d+)?)")


def dish_tags(index: CatalogIndex, dish_id: int) -> frozenset[str]:
    meta = index.meta[dish_id]
    return frozenset(tag(g, v) for g, values in meta.tags.items() for v in values)


def meets(rule: Rule, tags: frozenset[str]) -> bool:
    return (
        rule.all_of <= tags
        and not (rule.none_of & tags)
        and (not rule.any_of or bool(rule.any_of & tags))
    )


def compliance(index: CatalogIndex, dish_ids: Sequence[int], must: Rule) -> float | None:
    if not dish_ids:
        return None
    ok = sum(meets(must, dish_tags(index, d)) for d in dish_ids)
    return ok / len(dish_ids)


def hit_at_2(index: CatalogIndex, dish_ids: Sequence[int], hit: Rule) -> bool:
    return any(meets(hit, dish_tags(index, d)) for d in dish_ids[:2])


def hit_share(index: CatalogIndex, dish_ids: Sequence[int], hit: Rule) -> float | None:
    """Share of all shown dishes meeting the hit rule: a graded companion to hit@2."""
    if not dish_ids:
        return None
    return sum(meets(hit, dish_tags(index, d)) for d in dish_ids) / len(dish_ids)


def diversity(index: CatalogIndex, dish_ids: Sequence[int]) -> float | None:
    if not dish_ids:
        return None
    restaurants = {index.meta[d].restaurant_name for d in dish_ids}
    return len(restaurants) / len(dish_ids)


def _term_pattern(term: str) -> str:
    # Plural-tolerant: "noodles" matches "noodle", "tomato" matches "tomatoes".
    if term.endswith("s"):
        return re.escape(term[:-1]) + "s?"
    return re.escape(term) + "(?:s|es)?"


@lru_cache(maxsize=1)
def _terms() -> tuple[tuple[str, re.Pattern[str]], ...]:
    """(tag string, whole-phrase pattern) for every claim-worthy vocabulary value, longest first."""
    found: dict[str, str] = {}
    for group, enum in GROUP_ENUMS.items():
        if group in _SKIP_GROUPS:
            continue
        for member in enum:
            if member.value in _SKIP_VALUES:
                continue
            found[tag(group.value, member.value)] = member.value.replace("_", " ").lower()
    ordered = sorted(found.items(), key=lambda kv: -len(kv[1]))
    return tuple(
        (t, re.compile(rf"(?<![a-z]){_term_pattern(phrase)}(?![a-z])")) for t, phrase in ordered
    )


def ungrounded(index: CatalogIndex, dish_id: int, reason: str) -> bool:
    """True if the reason states a vocabulary fact or price the dish's catalog data lacks."""
    meta = index.meta[dish_id]
    own = dish_tags(index, dish_id)
    text = f"{meta.name} {meta.description or ''}".lower().replace("-", " ")
    # A claim inside one of the dish's own longer tags is grounded too ("egg" in "egg noodle",
    # "hot" in "hot dish", "meat" in "grilled meat"). Hyphens read as spaces ("nut-free").
    own_text = " ".join(t.partition(":")[2].replace("_", " ") for t in own)
    remaining = reason.lower().replace("-", " ")
    for t, pattern in _terms():
        if not pattern.search(remaining):
            continue
        remaining = pattern.sub(" ", remaining)  # a longer phrase consumes its own words
        if t in own or pattern.search(text) or pattern.search(own_text):
            continue
        return True
    for figure in _PRICE_RE.findall(reason):
        if round(float(figure)) != round(meta.price):
            return True
    return False


def ungrounded_rate(index: CatalogIndex, reasons: Mapping[int, str]) -> float | None:
    if not reasons:
        return None
    bad = sum(ungrounded(index, d, r) for d, r in reasons.items())
    return bad / len(reasons)
