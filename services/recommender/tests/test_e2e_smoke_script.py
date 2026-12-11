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


def test_is_local_accepts_loopback_only(smoke):
    assert smoke.is_local("http://localhost:8003")
    assert smoke.is_local("http://127.0.0.1:8002/x")
    assert smoke.is_local("http://[::1]:8003")
    assert not smoke.is_local("https://dishfinder.oz-ai.click/api/profile")
    assert not smoke.is_local("http://localhost.evil.example")


def test_main_refuses_remote_url_without_yes_reset(smoke, capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no HTTP call may be made")

    monkeypatch.setattr(smoke.httpx.Client, "request", boom)
    monkeypatch.setattr(smoke.httpx.Client, "get", boom)
    code = smoke.main(
        [
            "--recommender", "https://x.example/api/recommender",
            "--profile", "https://x.example/api/profile",
        ]
    )  # fmt: skip
    assert code == 2
    assert "--yes-reset" in capsys.readouterr().out


def _client(smoke, statuses):
    """A client whose GETs answer the scripted statuses in order (the last one repeats)."""
    calls = []

    def handler(request):
        calls.append(str(request.url))
        status = statuses.pop(0) if len(statuses) > 1 else statuses[0]
        if status is None:
            raise smoke.httpx.ConnectError("down")
        return smoke.httpx.Response(status)

    return smoke.httpx.Client(transport=smoke.httpx.MockTransport(handler)), calls


def test_wait_for_stack_polls_until_healthy(smoke):
    client, calls = _client(smoke, [None, 503, 200])
    sleeps = []
    ok = smoke.wait_for_stack("http://r", "http://p", client, 60, sleep=sleeps.append)
    assert ok is True
    assert len(sleeps) == 2
    assert calls[-1].endswith("/health")


def test_wait_for_stack_gives_up(smoke):
    client, _ = _client(smoke, [503])
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    ok = smoke.wait_for_stack("http://r", "http://p", client, 12, sleep=sleep, clock=lambda: now[0])
    assert ok is False
    assert now[0] >= 12


def test_unexpected_error_still_prints_a_summary(smoke, capsys, monkeypatch):
    def run(self):
        raise KeyError("kind")

    monkeypatch.setattr(smoke.Smoke, "run", run)
    code = smoke.main(["--recommender", "http://localhost:1", "--profile", "http://localhost:2"])
    out = capsys.readouterr().out
    assert code == 1
    assert "unexpected error" in out
    assert "steps passed" in out
