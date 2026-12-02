from dish_common.vocabulary import Ingredient

from app.seed.ingredients import build_vocabulary, dish_ingredients

from .conftest import make_dish


def test_ingredients_collapse_duplicates_and_drop_unknown():
    got = dish_ingredients("Onions, onion,  Garlic , zzz-not-an-ingredient, ,")
    assert got == {Ingredient("onion"), Ingredient("garlic")}


def test_build_vocabulary_applies_min_dishes_threshold():
    rows = [make_dish(i, ingredients="Tomatoes, rareroot") for i in range(15)]
    rows.append(make_dish(99, ingredients="rareroot, tomato, tomato"))
    rows += [make_dish(100 + i, ingredients="zestberry") for i in range(14)]
    vocab = build_vocabulary(rows, min_dishes=15)
    assert "tomato" in vocab and "rareroot" in vocab
    assert "zestberry" not in vocab  # 14 dishes
    assert vocab == sorted(vocab)
    # duplicates within one dish count once
    assert build_vocabulary([make_dish(1, ingredients="kale, kale, kale")], min_dishes=2) == []
