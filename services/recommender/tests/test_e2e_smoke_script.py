"""The pure helpers of scripts/e2e_smoke.py (the flow itself needs the running services)."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "e2e_smoke.py"


@pytest.fixture
def smoke():
    spec = importlib.util.spec_from_file_location("e2e_smoke", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.reset()
    return module


def test_all_passing_steps_exit_zero(smoke):
    smoke.check_step("health", True)
    smoke.check_step("create session", True, "201")
    assert smoke.summary() == 0


def test_one_failing_step_exits_one_and_names_it(smoke, capsys):
    smoke.check_step("health", True)
    smoke.check_step("thumb up", False, "status 500")
    smoke.check_step("order", True)
    assert smoke.summary() == 1
    out = capsys.readouterr().out
    assert "FAIL thumb up: status 500" in out
    assert "order" in out


def test_a_run_with_no_steps_is_not_a_pass(smoke):
    assert smoke.summary() == 1


def test_reset_forgets_earlier_steps(smoke):
    smoke.check_step("old failure", False)
    smoke.reset()
    smoke.check_step("fresh", True)
    assert smoke.summary() == 0
