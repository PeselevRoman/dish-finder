import pytest
from dish_common.vocabulary import TagGroup

from app.agent.question import Question, best_question, question_text
from app.domain import Candidate
from app.index import CatalogIndex
from tests.helpers import make_snapshot

NONE: frozenset[str] = frozenset()


def _build(tag_sets):
    """tag_sets: one dict (group -> values) per dish; ids are 1..n."""
    dishes = [
        {"id": i, "restaurant_id": 1, "embedding": [1.0, 0.0], "tags": t}
        for i, t in enumerate(tag_sets, start=1)
    ]
    idx = CatalogIndex.from_snapshot(make_snapshot(dishes))
    cands = [Candidate(dish_id=i, restaurant_id=1, score=1.0) for i in range(1, len(dishes) + 1)]
    return idx, cands


def _ask(idx, cands, asked=NONE, required=NONE, excluded=NONE):
    return best_question(idx, cands, asked=asked, required=required, excluded=excluded)


def _with(n, group, value, count):
    return [{group: [value]} if i < count else {} for i in range(n)]


def _merge(*parts):
    out = [{} for _ in parts[0]]
    for part in parts:
        for i, t in enumerate(part):
            for g, v in t.items():
                out[i].setdefault(g, []).extend(v)
    return out


def test_five_of_ten_beats_two():
    idx, cands = _build(_merge(_with(10, "weight", "light", 5), _with(10, "cuisine", "thai", 2)))
    q = _ask(idx, cands)
    assert q == Question(tag="weight:light", text="Something light?")


def test_non_ingredient_beats_perfect_ingredient_split():
    idx, cands = _build(
        _merge(_with(10, "ingredient", "garlic", 5), _with(10, "cuisine", "thai", 3))
    )
    assert _ask(idx, cands).tag == "cuisine:thai"
    idx, cands = _build(
        _merge(_with(10, "ingredient", "garlic", 5), _with(10, "weight", "light", 4))
    )
    assert _ask(idx, cands).tag == "weight:light"


def test_ingredient_asked_when_no_other_group_splits():
    idx, cands = _build(
        _merge(_with(10, "ingredient", "garlic", 2), _with(10, "weight", "light", 10))
    )
    q = _ask(idx, cands)
    assert q == Question(tag="ingredient:garlic", text="Would you like garlic in it?")
    idx, cands = _build(
        _merge(_with(10, "ingredient", "garlic", 5), _with(10, "cuisine", "thai", 3))
    )
    assert _ask(idx, cands, asked={"cuisine:thai"}).tag == "ingredient:garlic"


def test_closeness_to_five_decides():
    idx, cands = _build(_merge(_with(10, "cuisine", "thai", 4), _with(10, "weight", "light", 2)))
    assert _ask(idx, cands).tag == "cuisine:thai"


def test_tie_broken_by_group_priority():
    idx, cands = _build(
        _merge(_with(10, "cuisine", "thai", 5), _with(10, "temperature", "hot_dish", 5))
    )
    assert _ask(idx, cands).tag == "temperature:hot_dish"


def test_tie_broken_alphabetically_within_group():
    idx, cands = _build(_merge(_with(10, "cuisine", "thai", 5), _with(10, "cuisine", "indian", 5)))
    assert _ask(idx, cands).tag == "cuisine:indian"


def test_distance_tie_both_sides_of_five():
    idx, cands = _build(_merge(_with(10, "cuisine", "thai", 4), _with(10, "weight", "light", 6)))
    assert _ask(idx, cands).tag == "weight:light"


def test_universal_and_absent_tags_never_chosen():
    idx, cands = _build(_with(10, "weight", "light", 10))
    assert _ask(idx, cands) is None


def test_asked_required_excluded_skipped():
    idx, cands = _build(
        _merge(
            _with(10, "weight", "light", 5),
            _with(10, "temperature", "hot_dish", 5),
            _with(10, "spice", "hot", 5),
            _with(10, "cuisine", "thai", 2),
        )
    )
    q = _ask(
        idx,
        cands,
        asked={"weight:light"},
        required={"temperature:hot_dish"},
        excluded={"spice:hot"},
    )
    assert q.tag == "cuisine:thai"


def test_none_when_nothing_splits():
    idx, cands = _build([{}, {}, {}])
    assert _ask(idx, cands) is None
    idx, cands = _build(_with(4, "weight", "light", 4))
    assert _ask(idx, cands, asked={"x:y"}) is None


def test_none_when_only_blocked_tags_split():
    idx, cands = _build(_with(10, "weight", "light", 5))
    assert _ask(idx, cands, asked={"weight:light"}) is None


def test_fewer_than_ten_candidates():
    idx, cands = _build(_with(3, "weight", "light", 1))
    assert _ask(idx, cands).tag == "weight:light"
    idx, cands = _build(_with(3, "weight", "light", 3))
    assert _ask(idx, cands) is None


def test_only_candidate_rows_counted():
    tags = _with(10, "weight", "light", 10)
    tags[0] = {"weight": ["light"], "cuisine": ["thai"]}
    idx, _ = _build(tags)
    cands = [Candidate(dish_id=i, restaurant_id=1, score=1.0) for i in (1, 2, 3)]
    assert _ask(idx, cands).tag == "cuisine:thai"


def test_unknown_candidate_ignored_and_empty():
    idx, cands = _build(_with(4, "weight", "light", 2))
    cands = [*cands, Candidate(dish_id=999, restaurant_id=1, score=0.0)]
    assert _ask(idx, cands).tag == "weight:light"
    assert _ask(idx, []) is None


def test_deterministic():
    idx, cands = _build(_merge(_with(10, "cuisine", "thai", 5), _with(10, "flavor", "sweet", 5)))
    assert {_ask(idx, cands).tag for _ in range(5)} == {"cuisine:thai"}


SAMPLES = {
    TagGroup.weight: "weight:light",
    TagGroup.temperature: "temperature:hot_dish",
    TagGroup.spice: "spice:hot",
    TagGroup.diet: "diet:vegan",
    TagGroup.cuisine: "cuisine:thai",
    TagGroup.dish_type: "dish_type:rice_dish",
    TagGroup.flavor: "flavor:sweet",
    TagGroup.ingredient: "ingredient:cilantro",
    TagGroup.price: "price:budget",
}


@pytest.mark.parametrize("group", list(TagGroup))
def test_question_text_for_every_group(group):
    text = question_text(SAMPLES[group])
    assert text.endswith("?") and len(text) > 1
    assert "_" not in text


def test_question_text_examples():
    assert question_text("weight:light") == "Something light?"
    assert question_text("cuisine:thai") == "In the mood for Thai?"
    assert question_text("ingredient:cilantro") == "Would you like cilantro in it?"
