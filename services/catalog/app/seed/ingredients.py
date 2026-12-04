"""Ingredient vocabulary building and per-dish ingredient mapping.

CLI: ``python -m app.seed.ingredients --write [--source PATH]`` regenerates
``libs/common/src/dish_common/data/ingredients.json``. ``--source`` defaults to
``data/raw/menuvision.parquet`` under the repo root (located from this file's path).
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from dish_common.vocabulary import Ingredient, normalize_ingredient, normalize_name

from app.seed.rows import RawDish, load_raw

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_SOURCE = REPO_ROOT / "data" / "raw" / "menuvision.parquet"
TARGET = REPO_ROOT / "libs" / "common" / "src" / "dish_common" / "data" / "ingredients.json"

# Names too generic to be useful as ingredient tags; never part of the vocabulary.
VAGUE_INGREDIENTS = frozenset(
    {"herb", "spice", "vegetable", "sauce", "oil", "water", "salt", "broth"}
)


def _names(raw: str) -> set[str]:
    return {n for n in (normalize_name(p) for p in raw.split(",")) if n}


def build_vocabulary(rows: list[RawDish], min_dishes: int = 15) -> list[str]:
    counts: Counter[str] = Counter()
    for row in rows:
        counts.update(_names(row.ingredients))
    return sorted(n for n, c in counts.items() if c >= min_dishes and n not in VAGUE_INGREDIENTS)


def dish_ingredients(raw: str) -> set[Ingredient]:
    out: set[Ingredient] = set()
    for part in raw.split(","):
        name = normalize_ingredient(part)
        if name is not None:
            out.add(Ingredient(name))
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", action="store_true", help="write ingredients.json")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"parquet file (default {DEFAULT_SOURCE})",
    )
    parser.add_argument("--min-dishes", type=int, default=15)
    args = parser.parse_args(argv)
    vocab = build_vocabulary(load_raw(args.source), args.min_dishes)
    print(f"{len(vocab)} ingredients with >= {args.min_dishes} dishes")
    if args.write:
        TARGET.write_text(json.dumps(vocab, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
