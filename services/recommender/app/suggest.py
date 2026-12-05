"""Suggestion pipeline. STUB: implemented in Task 5."""

from collections.abc import Callable, Sequence

from app.domain import Candidate, Context
from app.index import CatalogIndex


def pick_suggestions(
    index: CatalogIndex,
    ctx: Context,
    count: int,
    picker: Callable[[Sequence[Candidate]], Sequence[int]] | None = None,
) -> list[Candidate]:
    raise NotImplementedError("pick_suggestions lands in task 5")
