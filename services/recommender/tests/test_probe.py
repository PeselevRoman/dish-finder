from app.agent.llm import LlmError, LlmResult, ToolSpec
from app.agent.probe import build_probe_prompt, run_probe


class _Scripted:
    model_id = "probe-model"

    def __init__(self, *outputs: object) -> None:
        self.outputs = list(outputs)
        self.prompts: list[tuple[str, str]] = []

    def call(self, system: str, user: str, tool: ToolSpec) -> LlmResult:
        self.prompts.append((system, user))
        out = self.outputs.pop(0)
        if isinstance(out, BaseException):
            raise out
        return LlmResult(data={}, input_tokens=100, output_tokens=20, latency_s=float(out))


def test_stats_and_pass():
    report = run_probe(_Scripted(0.5, 1.0, 2.0), n=3, limit=2.5)
    assert report.model_id == "probe-model"
    assert report.latencies == [0.5, 1.0, 2.0]
    assert report.p50 == 1.0
    assert report.max == 2.0
    assert report.errors == 0
    assert report.input_tokens == [100] * 3
    assert report.output_tokens == [20] * 3
    assert report.passed is True


def test_fail_when_max_over_limit():
    report = run_probe(_Scripted(0.5, 3.0), n=2, limit=2.5)
    assert report.max == 3.0
    assert report.passed is False


def test_errors_counted_and_fail():
    report = run_probe(_Scripted(0.5, LlmError("boom"), 0.7), n=3, limit=2.5)
    assert report.errors == 1
    assert report.latencies == [0.5, 0.7]
    assert report.passed is False


def test_all_errors_has_no_stats():
    report = run_probe(_Scripted(LlmError("x"), LlmError("y")), n=2, limit=2.5)
    assert report.errors == 2
    assert report.latencies == []
    assert report.p50 == 0.0
    assert report.max == 0.0
    assert report.passed is False


def test_even_count_p50_is_median():
    report = run_probe(_Scripted(1.0, 2.0, 3.0, 4.0), n=4, limit=2.5)
    assert report.p50 == 2.5


def test_prompt_is_fixed_and_has_no_exclusion_data():
    llm = _Scripted(0.1, 0.1)
    run_probe(llm, n=2, limit=2.5)
    assert llm.prompts[0] == llm.prompts[1] == build_probe_prompt()
    system, user = build_probe_prompt()
    assert "Candidates" in user
    assert "Pick exactly" in user
    assert "banned" not in (system + user).lower()
