"""Aggregate run records into scores and render the Markdown report."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import fmean

from app.index import CatalogIndex
from eval.metrics import compliance, diversity, hit_at_2, hit_share, ungrounded_rate
from eval.runner import RunRecord
from eval.scenarios import Scenario

# Haiku 4.5 on Bedrock, dollars per token.
INPUT_PRICE = 1.0 / 1_000_000
OUTPUT_PRICE = 5.0 / 1_000_000


@dataclass(frozen=True)
class Scores:
    compliance: float | None
    hit_at_2: float
    diversity: float | None
    ungrounded: float | None
    fallbacks: int  # rounds that fell back to score order
    n: int  # scenarios
    cost_per_session: float  # dollars, mean over records
    hit_share: float | None = None  # graded companion to hit@2 (share of all shown dishes)


def _mean(values: Sequence[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return fmean(present) if present else None


def score_records(
    index: CatalogIndex, scenarios: Sequence[Scenario], records: Sequence[RunRecord]
) -> Scores:
    by_id = {s.id: s for s in scenarios}
    comp: list[float | None] = []
    hits: list[float] = []
    shares: list[float | None] = []
    div: list[float | None] = []
    ungr: list[float | None] = []
    fallbacks = 0
    costs: list[float] = []
    for rec in records:
        s = by_id[rec.scenario_id]
        shown = [d for r in rec.rounds for d in r]
        comp.append(compliance(index, shown, s.must))
        hits.append(1.0 if rec.rounds and hit_at_2(index, rec.rounds[0], s.hit) else 0.0)
        shares.append(hit_share(index, shown, s.hit))
        div.append(diversity(index, shown))
        # Scored on what the model wrote: the guard has already removed those from `reasons`.
        ungr.append(ungrounded_rate(index, rec.raw_reasons or rec.reasons))
        fallbacks += sum(1 for src in rec.sources if src == "fallback")
        costs.append(rec.input_tokens * INPUT_PRICE + rec.output_tokens * OUTPUT_PRICE)
    return Scores(
        compliance=_mean(comp),
        hit_at_2=fmean(hits) if hits else 0.0,
        diversity=_mean(div),
        ungrounded=_mean(ungr),
        fallbacks=fallbacks,
        n=len(records),
        cost_per_session=fmean(costs) if costs else 0.0,
        hit_share=_mean(shares),
    )


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


HEADER = (
    "| mode | scenarios | compliance | hit@2 | hit share | diversity | ungrounded reasons (model) "
    "| fallback rounds | cost per session |"
)


def render_report(
    sections: Mapping[str, Mapping[str, Scores]],
    meta: Mapping[str, str],
    like_x: Sequence[tuple[str, int, int | None]],
) -> str:
    lines = ["# Evaluation results", ""]
    for key, value in meta.items():
        lines.append(f"- {key}: {value}")
    for split, modes in sections.items():
        lines += [
            "",
            f"## {split}",
            "",
            HEADER,
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for mode, s in modes.items():
            lines.append(
                f"| {mode} | {s.n} | {_pct(s.compliance)} | {_pct(s.hit_at_2)} "
                f"| {_pct(s.hit_share)} | {_pct(s.diversity)} | {_pct(s.ungrounded)} | {s.fallbacks} "
                f"| ${s.cost_per_session:.4f} |"
            )
    if like_x:
        lines += [
            "",
            "## Like X requests",
            "",
            "| scenario | required tags produced | dishes matching |",
            "|---|---|---|",
        ]
        for sid, tags, matching in like_x:
            lines.append(f"| {sid} | {tags} | {'n/a' if matching is None else matching} |")
    return "\n".join(lines) + "\n"
