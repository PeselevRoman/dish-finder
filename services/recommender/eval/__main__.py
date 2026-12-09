"""Eval CLI: python -m eval {fetch,check,run} ...  (on demand; never part of CI)."""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

from app.agent.prompts import PROMPT_VERSION
from app.clients import CatalogClient
from app.context import build_context, want_vector
from app.domain import SessionTags
from app.index import CatalogIndex
from app.search import filter_mask
from eval.metrics import dish_tags, meets
from eval.report import render_report, score_records
from eval.runner import Mode, RunRecord, profile_for, run_scenario
from eval.scenarios import Scenario, load_scenarios
from eval.weights import use_weights

DEFAULT_SCENARIOS = Path(__file__).with_name("scenarios.toml")


def _load_index(path: Path) -> CatalogIndex:
    return CatalogIndex.from_snapshot(json.loads(Path(path).read_text()))


def _parse_weights(items: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep:
            raise SystemExit(f"bad --weights item {item!r}, expected NAME=VALUE")
        out[name] = float(value)
    return out


def cmd_fetch(args: argparse.Namespace) -> int:
    payload = CatalogClient(args.catalog_url, timeout=30.0).snapshot()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload))
    print(f"saved {len(payload.get('dishes', []))} dishes to {args.out}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Per scenario: how many dishes pass its own filters, meet `must`, and could satisfy `hit`."""
    index = _load_index(args.snapshot)
    failed = False
    for s in load_scenarios(args.scenarios):
        ctx = build_context(
            index,
            profile_for(s),
            SessionTags(s.required, s.excluded, s.preferred),
            want_vector(index, s.favorite_dish_ids, s.favorite_cuisines),
            (),
            {},
        )
        rows = filter_mask(index, ctx).nonzero()[0]
        ids = [int(index.dish_ids[r]) for r in rows]
        must_ok = sum(meets(s.must, dish_tags(index, d)) for d in ids)
        hit_ok = sum(meets(s.hit, dish_tags(index, d)) for d in ids)
        bad = not ids or not hit_ok
        failed = failed or bad
        flag = "FAIL" if bad else "ok"
        print(f"{flag:4} {s.id}: eligible={len(ids)} meet_must={must_ok} could_hit={hit_ok}")
    return 1 if failed else 0


def _select(scenarios: list[Scenario], split: str, only: list[str]) -> list[Scenario]:
    unknown = set(only) - {s.id for s in scenarios}
    if unknown:
        raise SystemExit(f"unknown scenario id: {min(unknown)}")
    return [
        s for s in scenarios if (split == "all" or s.split == split) and (not only or s.id in only)
    ]


def _build_model(settings_needed: bool):
    """The real LLM, embedder and tracer, or (None, None, noop) when not needed."""
    from app.agent.llm import build_llm
    from app.deps import build_embedder
    from app.settings import get_settings
    from app.tracing import get_tracer

    if not settings_needed:
        return None, None, get_tracer()
    settings = get_settings()
    llm = build_llm(settings)
    embedder = build_embedder(settings) if llm is not None else None
    return llm, embedder, get_tracer()


def cmd_run(args: argparse.Namespace) -> int:
    from app.tracing import flush_tracer

    index = _load_index(args.snapshot)
    scenarios = load_scenarios(args.scenarios)
    modes: list[Mode] = ["score", "agent"] if args.mode == "both" else [args.mode]
    needs_model = "agent" in modes or any(s.free_text for s in scenarios)
    llm, embedder, tracer = _build_model(needs_model)
    if "agent" in modes and llm is None:
        print("agent mode needs BEDROCK_LLM_MODEL_ID and AWS credentials", file=sys.stderr)
        return 2
    weights = _parse_weights(args.weights)

    records: dict[tuple[str, str], list[RunRecord]] = {}
    with use_weights(weights):
        for split in ("tune", "holdout"):
            chosen = _select(scenarios, split, args.only) if args.split in (split, "all") else []
            for mode in modes:
                records[(split, mode)] = [
                    run_scenario(s, index, mode, llm, tracer=tracer, embedder=embedder)
                    for s in chosen
                ]
    flush_tracer()

    all_records = [r for rs in records.values() for r in rs]
    meta = {
        "date": date.today().isoformat(),
        "prompt version": PROMPT_VERSION,
        "weights": ", ".join(f"{k}={v}" for k, v in sorted(_current_weights(weights).items())),
        "snapshot": index.version,
    }
    text = _report_text(index, scenarios, all_records, meta)
    if args.report:
        Path(args.report).write_text(text)
    print(text)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps({"meta": meta, "records": [asdict(r) for r in all_records]}, indent=1)
        )
    return 0


def _report_text(
    index: CatalogIndex,
    scenarios: list[Scenario],
    records: list[RunRecord],
    meta: dict[str, str],
) -> str:
    by_id = {s.id: s for s in scenarios}
    sections: dict[str, dict] = {}
    for split in ("tune", "holdout"):
        for mode in ("score", "agent"):
            recs = [r for r in records if r.mode == mode and by_id[r.scenario_id].split == split]
            if recs:
                sections.setdefault(split, {})[mode] = score_records(index, scenarios, recs)
    like_mode = "agent" if any(r.mode == "agent" for r in records) else "score"
    like_x = [
        (r.scenario_id, len(r.required_tags), r.matching)
        for r in records
        if r.mode == like_mode and by_id[r.scenario_id].like_x
    ]
    return render_report(sections, meta, like_x)


def cmd_report(args: argparse.Namespace) -> int:
    """Re-render the report from a saved run (no model calls)."""
    index = _load_index(args.snapshot)
    scenarios = load_scenarios(args.scenarios)
    saved = json.loads(Path(args.records).read_text())
    records = [
        RunRecord(
            **{
                **r,
                "required_tags": tuple(r["required_tags"]),
                "reasons": {int(k): v for k, v in r["reasons"].items()},
                "raw_reasons": {int(k): v for k, v in r.get("raw_reasons", {}).items()},
            }
        )
        for r in saved["records"]
    ]
    text = _report_text(index, scenarios, records, saved.get("meta", {}))
    if args.report:
        Path(args.report).write_text(text)
    print(text)
    return 0


def cmd_sweep(args: argparse.Namespace) -> int:
    """Score-only sweep on the tune split. Free-text scenarios are skipped: they need the model."""
    from eval.sweep import sweep

    index = _load_index(args.snapshot)
    chosen = [s for s in load_scenarios(args.scenarios) if s.split == "tune" and not s.free_text]
    grid: dict[str, list[float]] = {}
    for item in args.grid:
        name, sep, values = item.partition("=")
        if not sep:
            raise SystemExit(f"bad --grid item {item!r}, expected NAME=V1,V2,...")
        grid[name] = [float(v) for v in values.split(",")]

    def records_for(weights: dict[str, float]) -> list[RunRecord]:
        with use_weights(weights):
            return [run_scenario(s, index, "score", None) for s in chosen]

    ranked = sweep(index, chosen, records_for, grid)
    print(f"{len(chosen)} tune scenarios without free text, {len(ranked)} weight sets")
    print("hit@2  hit share  compliance  diversity  weights")
    for weights, s in ranked[: args.top]:
        comp = "n/a" if s.compliance is None else f"{s.compliance:.2f}"
        print(
            f"{s.hit_at_2:.2f}   {s.hit_share or 0:.3f}      {comp}        "
            f"{s.diversity or 0:.3f}      {weights}"
        )
    return 0


def _current_weights(overrides: dict[str, float]) -> dict[str, float]:
    import app.search as search_module

    names = [n for n in dir(search_module) if n.startswith("W_")]
    return {n: overrides.get(n, getattr(search_module, n)) for n in names}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch", help="save the catalog snapshot to a file")
    fetch.add_argument("--catalog-url", required=True)
    fetch.add_argument("--out", required=True)
    fetch.set_defaults(func=cmd_fetch)

    check = sub.add_parser("check", help="report eligible dishes per scenario")
    check.add_argument("--snapshot", required=True, type=Path)
    check.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    check.set_defaults(func=cmd_check)

    run = sub.add_parser("run", help="run scenarios and write the report")
    run.add_argument("--snapshot", required=True, type=Path)
    run.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    run.add_argument("--mode", choices=["score", "agent", "both"], default="both")
    run.add_argument("--split", choices=["tune", "holdout", "all"], default="all")
    run.add_argument("--only", nargs="*", default=[], metavar="ID", help="only these scenarios")
    run.add_argument("--weights", nargs="*", default=[], metavar="NAME=VALUE")
    run.add_argument("--out", type=Path)
    run.add_argument("--report", type=Path)
    run.set_defaults(func=cmd_run)

    report = sub.add_parser("report", help="re-render the report from a saved run")
    report.add_argument("--snapshot", required=True, type=Path)
    report.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    report.add_argument("--records", required=True, type=Path)
    report.add_argument("--report", type=Path)
    report.set_defaults(func=cmd_report)

    sw = sub.add_parser("sweep", help="score-only weight sweep on the tune split")
    sw.add_argument("--snapshot", required=True, type=Path)
    sw.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    sw.add_argument("--grid", nargs="+", required=True, metavar="NAME=V1,V2,...")
    sw.add_argument("--top", type=int, default=5)
    sw.set_defaults(func=cmd_sweep)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
