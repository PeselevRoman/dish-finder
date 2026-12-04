from app.seed.enrich import Enricher, RuleEnricher

from .conftest import make_dish


def test_rule_enricher_matches_labeled_fixture(labeled):
    enricher = RuleEnricher()
    n = len(labeled)
    type_ok = temp_ok = weight_ok = 0
    misses = []
    for dish, exp in labeled:
        got = enricher.enrich(dish)
        type_ok += got.dish_type.value == exp["dish_type"]
        temp_ok += got.temperature.value == exp["temperature"]
        weight_ok += (got.weight.value if got.weight else None) == exp["weight"]
        if got.dish_type.value != exp["dish_type"]:
            misses.append((dish.dish_name, got.dish_type.value, exp["dish_type"]))
    assert type_ok / n >= 0.9, misses
    assert temp_ok / n >= 0.9
    assert weight_ok / n >= 0.8


def test_rule_enricher_obvious_cases():
    enricher = RuleEnricher()
    got = enricher.enrich(make_dish(dish_name="Caesar Salad", description="Romaine, croutons."))
    assert (got.dish_type.value, got.temperature.value) == ("salad", "cold_dish")
    assert got.weight.value == "light"


def test_rule_enricher_unmatched_dish_is_other_with_no_weight():
    got = RuleEnricher().enrich(
        make_dish(dish_name="Zorblax", description="Something mysterious.", ingredients="x")
    )
    assert got.dish_type.value == "other"
    assert got.weight is None
    assert got.temperature.value == "hot_dish"


def test_enrich_many_is_keyed_by_dish_id():
    dishes = [make_dish(5, dish_name="Tomato Soup"), make_dish(9, dish_name="Gazpacho")]
    enricher: Enricher = RuleEnricher()
    out = enricher.enrich_many(dishes)
    assert set(out) == {5, 9}
    assert out[5].dish_type.value == "soup"
    assert out[9].temperature.value == "cold_dish"


def test_adversarial_fixture_dish_type_is_exact():
    import json

    from app.seed.rows import RawDish

    from .conftest import FIXTURE

    data = json.loads(FIXTURE.with_name("adversarial.json").read_text(encoding="utf-8"))
    enricher = RuleEnricher()
    wrong = []
    for row in data:
        exp = row.pop("expected")
        got = enricher.enrich(RawDish(**row)).dish_type.value
        want = exp["dish_type"]
        if (got == "dessert") if want == "!dessert" else (got != want):
            wrong.append((row["dish_name"], got, exp["dish_type"]))
    assert not wrong


def test_vegetarian_dish_is_never_grilled_meat_or_seafood():
    dish = make_dish(
        dish_name="Grilled Chicken Skewer",
        dietary_tags="vegetarian|kosher",
        description="Grilled skewers.",
        ingredients="tofu",
    )
    assert RuleEnricher().enrich(dish).dish_type.value not in ("grilled_meat", "seafood")


def test_rice_pudding_is_dessert_not_rice_dish():
    got = RuleEnricher().enrich(make_dish(dish_name="Rice Pudding", flavor_profile="sweet"))
    assert got.dish_type.value == "dessert"


def test_sweet_flavor_alone_does_not_make_a_dessert():
    got = RuleEnricher().enrich(
        make_dish(dish_name="Gyudon", description="Beef bowl.", flavor_profile="sweet")
    )
    assert got.dish_type.value != "dessert"
