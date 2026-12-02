import json
from pathlib import Path

from dish_common.vocabulary import Ingredient

JSON = Path(__file__).resolve().parents[3] / "libs/common/src/dish_common/data/ingredients.json"


def test_installed_dish_common_matches_repo_ingredient_vocabulary():
    """Fails loudly when the venv holds a stale non-editable copy of dish-common.

    Fix: `uv sync --reinstall-package dish-common`.
    """
    assert len(Ingredient) == len(json.loads(JSON.read_text()))
