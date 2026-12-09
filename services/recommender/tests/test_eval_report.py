import json

import pytest

import app.search as search_module
from app.index import CatalogIndex
from eval.__main__ import main
from eval.report import Scores, render_report, score_records
from eval.runner import RunRecord
from eval.scenarios import Rule, Scenario
from eval.weights import use_weights
from tests.conftest import DEFAULT_DISHES
from tests.helpers import make_snapshot

THAI = Rule(frozenset({"cuisine:thai"}), frozenset())


def _index() -> CatalogIndex:
    return CatalogIndex.from_snapshot(make_snapshot(DEFAULT_DISHES))


def _two_scenarios() -> list[Scenario]:
    return [
        Scenario(id="a", name="A", split="tune", must=THAI, hit=THAI),
        Scenario(id="b", name="B", split="tune"),
    ]


def test_scores_are_means_that_skip_undefined_values():
    records = [
        RunRecord("a", "agent", rounds=[[2, 1], []], sources=["agent", "agent"]),
        RunRecord("b", "agent", rounds=[[], []], sources=["agent", "agent"]),
    ]

    s = score_records(_index(), _two_scenarios(), records)

    assert s.compliance == pytest.approx(0.5)  # only scenario a has dishes
    assert s.hit_at_2 == pytest.approx(0.5)  # a hits, b shows nothing
    assert s.diversity == pytest.approx(1.0)
    assert s.ungrounded is None  # no reasons anywhere
    assert s.n == 2


def test_ungrounded_rate_counts_only_records_with_reasons():
    records = [
        RunRecord("a", "agent", rounds=[[2]], reasons={2: "A Greek classic"}, sources=["agent"]),
        RunRecord("b", "agent", rounds=[[1]], sources=["fallback"]),
    ]

    s = score_records(_index(), _two_scenarios(), records)

    assert s.ungrounded == pytest.approx(1.0)


def test_ungrounded_rate_is_measured_on_the_models_reasons_before_the_guard():
    records = [
        RunRecord(
            "a",
            "agent",
            rounds=[[2]],
            reasons={},  # the guard dropped it
            raw_reasons={2: "A Greek classic"},
            sources=["agent"],
        ),
    ]

    s = score_records(_index(), _two_scenarios(), records)

    assert s.ungrounded == pytest.approx(1.0)


def test_fallbacks_counts_rounds_not_scenarios():
    records = [
        RunRecord("a", "agent", rounds=[[2], [4]], sources=["fallback", "agent"]),
        RunRecord("b", "agent", rounds=[[1], [3]], sources=["fallback", "fallback"]),
    ]

    assert score_records(_index(), _two_scenarios(), records).fallbacks == 3


def test_cost_per_session_uses_haiku_prices():
    records = [
        RunRecord(
            "a", "agent", rounds=[[2]], sources=["agent"], input_tokens=2100, output_tokens=170
        )
    ]

    s = score_records(_index(), _two_scenarios(), records)

    assert s.cost_per_session == pytest.approx(0.00295)


def test_report_has_one_table_per_split_and_the_metadata():
    row = Scores(0.9, 0.8, 0.7, 0.1, 1, 15, 0.003)
    text = render_report(
        {"tune": {"agent": row, "score": row}, "holdout": {"agent": row}},
        {"prompt": "m3-v2", "date": "2026-12-09"},
        [],
    )

    assert "## tune" in text and "## holdout" in text
    assert "m3-v2" in text and "2026-12-09" in text
    assert "agent" in text and "score" in text


def test_report_like_x_table_lists_required_tags_and_matching():
    row = Scores(1.0, 1.0, 1.0, None, 0, 1, 0.0)
    text = render_report({"tune": {"agent": row}}, {}, [("like-shnitzel", 2, 1)])

    assert "like-shnitzel" in text and "| 2 | 1 |" in text


def test_use_weights_sets_and_restores_module_constants():
    before = search_module.W_PREFERRED
    with use_weights({"W_PREFERRED": 0.9}):
        assert search_module.W_PREFERRED == 0.9
    assert search_module.W_PREFERRED == before


def test_use_weights_rejects_unknown_names():
    with pytest.raises(ValueError, match="W_NOPE"), use_weights({"W_NOPE": 1.0}):
        pass


def test_check_fails_when_a_scenario_has_no_eligible_dish(tmp_path):
    snapshot = tmp_path / "snap.json"
    snapshot.write_text(json.dumps(make_snapshot(DEFAULT_DISHES)))
    scenarios = tmp_path / "s.toml"
    scenarios.write_text(
        '[[scenario]]\nid = "ok"\nname = "ok"\nsplit = "tune"\nrequired = ["cuisine:thai"]\n'
        '[[scenario]]\nid = "empty"\nname = "empty"\nsplit = "tune"\nrequired = ["cuisine:greek"]\n'
    )

    code = main(["check", "--snapshot", str(snapshot), "--scenarios", str(scenarios)])

    assert code == 1


def test_check_passes_when_every_scenario_can_be_met(tmp_path):
    snapshot = tmp_path / "snap.json"
    snapshot.write_text(json.dumps(make_snapshot(DEFAULT_DISHES)))
    scenarios = tmp_path / "s.toml"
    scenarios.write_text(
        '[[scenario]]\nid = "ok"\nname = "ok"\nsplit = "tune"\nrequired = ["cuisine:thai"]\n'
        '[scenario.hit]\nall_of = ["cuisine:thai"]\n'
    )

    assert main(["check", "--snapshot", str(snapshot), "--scenarios", str(scenarios)]) == 0


def test_report_command_rescores_saved_records(tmp_path, capsys):
    snapshot = tmp_path / "snap.json"
    snapshot.write_text(json.dumps(make_snapshot(DEFAULT_DISHES)))
    scenarios = tmp_path / "s.toml"
    scenarios.write_text('[[scenario]]\nid = "a"\nname = "a"\nsplit = "tune"\n')
    saved = tmp_path / "run.json"
    saved.write_text(
        json.dumps(
            {
                "meta": {"prompt version": "m3-v2"},
                "records": [
                    {
                        "scenario_id": "a",
                        "mode": "agent",
                        "rounds": [[1, 2], [3]],
                        "reasons": {},
                        "sources": ["agent", "agent"],
                        "required_tags": [],
                        "matching": 5,
                        "input_tokens": 10,
                        "output_tokens": 5,
                    }
                ],
            }
        )
    )

    code = main(
        [
            "report",
            "--snapshot",
            str(snapshot),
            "--scenarios",
            str(scenarios),
            "--records",
            str(saved),
        ]
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "## tune" in out and "m3-v2" in out


def test_select_filters_by_split_and_by_id():
    from eval.__main__ import _select

    scenarios = [
        Scenario(id="a", name="A", split="tune"),
        Scenario(id="b", name="B", split="holdout"),
        Scenario(id="c", name="C", split="tune"),
    ]
    assert [s.id for s in _select(scenarios, "tune", [])] == ["a", "c"]
    assert [s.id for s in _select(scenarios, "all", ["b", "c"])] == ["b", "c"]
    with pytest.raises(SystemExit, match="nope"):
        _select(scenarios, "all", ["nope"])
