from app.clients import ProfileData
from app.context import build_context
from app.domain import SessionTags
from app.index import CatalogIndex, DishMeta
from app.reason import reason_for
from tests.helpers import make_snapshot


def _ctx():
    idx = CatalogIndex.from_snapshot(make_snapshot([]))
    p = ProfileData(favorites=[], hard_prefs=[], preferables=[])
    return build_context(idx, p, SessionTags(frozenset(), frozenset(), frozenset()), None, [])


def _meta(tags):
    return DishMeta("Secret Dish", "desc", "Secret Place", 12.5, tags)


def test_cuisine_and_dish_type():
    m = _meta({"cuisine": ["italian"], "dish_type": ["pizza"]})
    assert reason_for(m, _ctx(), False) == "Italian pizza"


def test_underscores_become_spaces():
    m = _meta({"cuisine": ["middle_eastern"], "dish_type": ["main_course"]})
    assert reason_for(m, _ctx(), False) == "Middle eastern main course"


def test_similar_phrase_only_with_want():
    m = _meta({"cuisine": ["italian"]})
    assert "similar to your favorites" not in reason_for(m, _ctx(), False)
    assert reason_for(m, _ctx(), True) == "Italian, similar to your favorites"


def test_fallback_first_tag_value():
    assert reason_for(_meta({"spice": ["mild"]}), _ctx(), False) == "Mild"


def test_fallback_to_name_and_nonempty():
    assert reason_for(_meta({}), _ctx(), False) == "Secret Dish"
    assert reason_for(_meta({"cuisine": []}), _ctx(), True).startswith("Secret Dish")


def test_no_foreign_text():
    r = reason_for(_meta({"cuisine": ["thai"]}), _ctx(), True)
    assert "Place" not in r and "12" not in r and "desc" not in r
