import pytest

from app.index import CatalogIndex
from eval.runner import RunRecord
from eval.scenarios import Rule, Scenario
from eval.sweep import sweep
from tests.conftest import DEFAULT_DISHES
from tests.helpers import make_snapshot

THAI = Rule(all_of=frozenset({"cuisine:thai"}))


def _index() -> CatalogIndex:
    return CatalogIndex.from_snapshot(make_snapshot(DEFAULT_DISHES))


def _scenarios() -> list[Scenario]:
    return [Scenario(id="a", name="A", split="tune", hit=THAI)]


def _records_for(shown_by_weight):
    def records_for(weights):
        return [
            RunRecord(
                "a", "score", rounds=[shown_by_weight[weights["W_PREFERRED"]]], sources=["fallback"]
            )
        ]

    return records_for


def test_sweep_ranks_by_hit_at_2_first():
    # dishes 2 and 4 are Thai; 1 and 3 are Italian
    shown = {0.1: [1, 3], 0.9: [2, 1]}

    ranked = sweep(_index(), _scenarios(), _records_for(shown), {"W_PREFERRED": [0.1, 0.9]})

    assert [w for w, _ in ranked] == [{"W_PREFERRED": 0.9}, {"W_PREFERRED": 0.1}]
    assert ranked[0][1].hit_at_2 == 1.0 and ranked[1][1].hit_at_2 == 0.0


def test_sweep_breaks_hit_at_2_ties_by_hit_share():
    shown = {0.2: [2, 1], 0.3: [2, 4]}

    ranked = sweep(_index(), _scenarios(), _records_for(shown), {"W_PREFERRED": [0.2, 0.3]})

    assert ranked[0][0] == {"W_PREFERRED": 0.3}
    assert ranked[0][1].hit_share == pytest.approx(1.0)


def test_sweep_tries_every_combination():
    calls = []

    def records_for(weights):
        calls.append(dict(weights))
        return [RunRecord("a", "score", rounds=[[2]], sources=["fallback"])]

    sweep(
        _index(), _scenarios(), records_for, {"W_PREFERRED": [0.1, 0.2], "W_LONG_TERM": [0.3, 0.4]}
    )

    assert len(calls) == 4
