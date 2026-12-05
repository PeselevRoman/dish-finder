"""Latency probe for the agent LLM call.

Run by hand from services/recommender: `uv run --env-file ../../.env python -m app.agent.probe`.
It calls Bedrock. The prompt is built from a small built-in fixture catalog: no real user data and
no network to Catalog or Profile.
"""

import argparse
import statistics
import sys
from dataclasses import dataclass, field

import numpy as np

from app.agent.llm import LlmClient, build_llm
from app.agent.prompts import AGENT_TOOL, PROMPT_VERSION, build_agent_prompt
from app.domain import Candidate, Context, Exclusions, LongTerm, SessionTags
from app.index import CatalogIndex
from app.settings import get_settings

_FIXTURE_DISHES = [
    ("Green Lentil Soup", "Olive Branch", 11.0, {"dish_type": ["soup"], "weight": ["light"]}),
    ("Spicy Tuna Wrap", "Olive Branch", 14.5, {"dish_type": ["wrap"], "spice": ["hot"]}),
    ("Margherita Pizza", "Casa Bella", 18.0, {"dish_type": ["pizza"], "cuisine": ["italian"]}),
    ("Pad Thai", "Bangkok Corner", 16.0, {"dish_type": ["noodles"], "cuisine": ["thai"]}),
    ("Beef Burger", "Grill House", 21.0, {"dish_type": ["burger"], "weight": ["heavy"]}),
    ("Greek Salad", "Casa Bella", 12.5, {"dish_type": ["salad"], "diet": ["vegetarian"]}),
    ("Chicken Tikka", "Delhi Nights", 19.0, {"cuisine": ["indian"], "spice": ["medium"]}),
    ("Falafel Pita", "Jaffa Table", 10.0, {"cuisine": ["israeli"], "diet": ["vegan"]}),
]


@dataclass
class ProbeReport:
    model_id: str
    limit: float
    latencies: list[float] = field(default_factory=list)
    input_tokens: list[int] = field(default_factory=list)
    output_tokens: list[int] = field(default_factory=list)
    errors: int = 0

    @property
    def p50(self) -> float:
        return statistics.median(self.latencies) if self.latencies else 0.0

    @property
    def max(self) -> float:
        return max(self.latencies) if self.latencies else 0.0

    @property
    def passed(self) -> bool:
        return self.errors == 0 and bool(self.latencies) and self.max <= self.limit


def build_probe_prompt() -> tuple[str, str]:
    restaurant_ids = {r: n for n, r in enumerate(dict.fromkeys(d[1] for d in _FIXTURE_DISHES), 1)}
    dishes = [
        {
            "id": i,
            "restaurant_id": restaurant_ids[rest],
            "name": name,
            "restaurant_name": rest,
            "price": price,
            "tags": tags,
            "embedding": [1.0, 0.0],
        }
        for i, (name, rest, price, tags) in enumerate(_FIXTURE_DISHES, start=1)
    ]
    index = CatalogIndex.from_snapshot(
        {
            "version": "probe",
            "embedding_model": "probe",
            "dimensions": 2,
            "dishes": [{"description": None, **d} for d in dishes],
        }
    )
    ctx = Context(
        exclusions=Exclusions(frozenset(), frozenset(), frozenset()),
        session_tags=SessionTags(frozenset(), frozenset(), frozenset({"weight:light"})),
        long_term=LongTerm({"cuisine:thai": 0.8, "flavor:umami": 0.5}, {}),
        want_vec=np.array([1.0, 0.0]),
        shown=frozenset(),
    )
    candidates = [
        Candidate(dish_id=i, restaurant_id=int(index.restaurant_ids[r]), score=1.0 - 0.05 * r)
        for r, i in enumerate(sorted(index.meta))
    ]
    return build_agent_prompt(
        index,
        ctx,
        candidates,
        count=2,
        free_text="something light for lunch",
        answers={"spice:hot": -1.0},
        shown_names=["Beef Burger"],
        favorite_names=["Pad Thai"],
    )


def run_probe(llm: LlmClient, n: int, limit: float) -> ProbeReport:
    system, user = build_probe_prompt()
    report = ProbeReport(model_id=llm.model_id, limit=limit)
    for _ in range(n):
        try:
            result = llm.call(system, user, AGENT_TOOL)
        except Exception:  # noqa: BLE001 - any failure is one counted error
            report.errors += 1
            continue
        report.latencies.append(result.latency_s)
        report.input_tokens.append(result.input_tokens)
        report.output_tokens.append(result.output_tokens)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Latency probe for the agent LLM call.")
    parser.add_argument("--n", type=int, default=5, help="number of calls (default 5)")
    args = parser.parse_args(argv)
    settings = get_settings()
    llm = build_llm(settings)
    if llm is None:
        print("No LLM configured: set BEDROCK_LLM_MODEL_ID.", file=sys.stderr)
        return 2
    report = run_probe(llm, args.n, settings.agent_timeout_seconds)
    print(f"model: {report.model_id}  prompt: {PROMPT_VERSION}  calls: {args.n}")
    for i, (lat, tin, tout) in enumerate(
        zip(report.latencies, report.input_tokens, report.output_tokens, strict=True), start=1
    ):
        print(f"  call {i}: {lat:.3f} s  in={tin} out={tout}")
    print(f"errors: {report.errors}")
    print(f"p50: {report.p50:.3f} s  max: {report.max:.3f} s  limit: {report.limit:.3f} s")
    print("PASS" if report.passed else "FAIL")
    return 0 if report.errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
