"""Suggestion pipeline: shortlist, optional picker, then the validator."""

import logging
from collections.abc import Callable, Sequence

from app.domain import Candidate, Context
from app.index import CatalogIndex
from app.search import SHORTLIST_SIZE, search
from app.validate import score_order_picks, validate_picks

log = logging.getLogger(__name__)


def pick_suggestions(
    index: CatalogIndex,
    ctx: Context,
    count: int,
    picker: Callable[[Sequence[Candidate]], Sequence[int]] | None = None,
) -> list[Candidate]:
    candidates = tuple(search(index, ctx, SHORTLIST_SIZE))
    picks: list[object] = []
    if picker is not None:
        try:
            picks = list(picker(candidates))
        except Exception:
            log.exception("picker failed; falling back to score order")
    picks += score_order_picks(candidates)
    return validate_picks(index, ctx, candidates, picks, count)
