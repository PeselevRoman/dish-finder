"""Final gate: whatever a picker returns, only eligible shortlist dishes get through."""

from collections.abc import Sequence

from app.domain import Candidate, Context
from app.index import CatalogIndex
from app.search import filter_mask


def score_order_picks(candidates: Sequence[Candidate]) -> list[int]:
    return [c.dish_id for c in candidates]


def validate_picks(
    index: CatalogIndex,
    ctx: Context,
    candidates: Sequence[Candidate],
    picks: Sequence[object],
    count: int,
) -> list[Candidate]:
    by_id = {c.dish_id: c for c in candidates}
    mask = filter_mask(index, ctx)
    out: list[Candidate] = []
    seen_dishes: set[int] = set()
    seen_restaurants: set[int] = set()
    # Pass 1 takes one dish per restaurant. Pass 2 runs only if that fell short of count and
    # lets a restaurant repeat. Every other check is the same in both passes.
    for relaxed in (False, True):
        if relaxed and len(out) >= count:
            break
        for pick in picks:
            if len(out) >= count:
                break
            # JSON picks (M3) are Python ints; numpy ints are dropped here and score order fills in.
            if not isinstance(pick, int) or isinstance(pick, bool):
                continue
            cand = by_id.get(pick)
            if cand is None or pick in seen_dishes or pick in ctx.shown:
                continue
            row = index.row_of(pick)
            if row is None or not mask[row]:
                continue
            restaurant_id = int(index.restaurant_ids[row])
            if not relaxed and restaurant_id in seen_restaurants:
                continue
            seen_dishes.add(pick)
            seen_restaurants.add(restaurant_id)
            out.append(cand)
    return out
