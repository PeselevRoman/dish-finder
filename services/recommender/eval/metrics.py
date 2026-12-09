"""Eval metrics: compliance, hit@2, diversity and the ungrounded-reason check."""

from collections.abc import Mapping, Sequence

from app.grounding import dish_tags, ungrounded
from app.index import CatalogIndex
from eval.scenarios import Rule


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


def ungrounded_rate(index: CatalogIndex, reasons: Mapping[int, str]) -> float | None:
    if not reasons:
        return None
    bad = sum(ungrounded(index, d, r) for d, r in reasons.items())
    return bad / len(reasons)
