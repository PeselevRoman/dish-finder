"""Weight sweep: try every combination of weight values, best first."""

import itertools
from collections.abc import Callable, Mapping, Sequence

from app.index import CatalogIndex
from eval.report import Scores, score_records
from eval.runner import RunRecord
from eval.scenarios import Scenario


def _rank_key(scores: Scores) -> tuple[float, float, float, float]:
    # hit@2 saturates easily, so hit share (graded) comes second; then compliance, diversity.
    return (
        scores.hit_at_2,
        scores.hit_share or 0.0,
        scores.compliance if scores.compliance is not None else 1.0,
        scores.diversity or 0.0,
    )


def sweep(
    index: CatalogIndex,
    scenarios: Sequence[Scenario],
    records_for: Callable[[dict[str, float]], list[RunRecord]],
    grid: Mapping[str, Sequence[float]],
) -> list[tuple[dict[str, float], Scores]]:
    names = list(grid)
    results = []
    for values in itertools.product(*(grid[n] for n in names)):
        weights = dict(zip(names, values, strict=True))
        results.append((weights, score_records(index, scenarios, records_for(weights))))
    results.sort(key=lambda item: _rank_key(item[1]), reverse=True)
    return results
