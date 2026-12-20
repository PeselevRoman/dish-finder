from pathlib import Path

import pytest

from eval.scenarios import Rule, load_scenarios


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "s.toml"
    path.write_text(body)
    return path


def test_loads_minimal_scenario(tmp_path):
    path = _write(tmp_path, '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n')
    [s] = load_scenarios(path)
    assert (s.id, s.name, s.split) == ("a", "A", "tune")
    assert s.required == frozenset() and s.free_text is None and s.like_x is False
    assert s.must == Rule(frozenset(), frozenset()) and s.hit == Rule(frozenset(), frozenset())


def test_loads_tags_and_rules(tmp_path):
    path = _write(
        tmp_path,
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "holdout"\n'
        'required = ["cuisine:italian"]\nlike_x = true\nfree_text = "like pasta"\n'
        '[scenario.must]\nall_of = ["cuisine:italian"]\nnone_of = ["cuisine:thai"]\n',
    )
    [s] = load_scenarios(path)
    assert s.required == {"cuisine:italian"} and s.like_x and s.free_text == "like pasta"
    assert s.must == Rule(frozenset({"cuisine:italian"}), frozenset({"cuisine:thai"}))


def test_duplicate_id_rejected(tmp_path):
    body = '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n' * 2
    with pytest.raises(ValueError, match="duplicate.*a"):
        load_scenarios(_write(tmp_path, body))


def test_unknown_key_rejected(tmp_path):
    path = _write(tmp_path, '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\nbogus = 1\n')
    with pytest.raises(ValueError, match="a.*bogus"):
        load_scenarios(path)


def test_bad_split_rejected(tmp_path):
    path = _write(tmp_path, '[[scenario]]\nid = "a"\nname = "A"\nsplit = "train"\n')
    with pytest.raises(ValueError, match="a.*split"):
        load_scenarios(path)


def test_bad_tag_rejected(tmp_path):
    path = _write(
        tmp_path,
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\nrequired = ["cuisine:atlantis"]\n',
    )
    with pytest.raises(ValueError, match="a.*atlantis"):
        load_scenarios(path)


def test_rule_any_of_is_loaded(tmp_path):
    path = _write(
        tmp_path,
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n'
        '[scenario.hit]\nany_of = ["spice:hot", "spice:very_hot"]\n',
    )
    [s] = load_scenarios(path)
    assert s.hit.any_of == {"spice:hot", "spice:very_hot"}


def test_answers_are_loaded_as_session_tag_weights(tmp_path):
    path = _write(
        tmp_path,
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n'
        '[scenario.answers]\n"spice:hot" = 1.0\n"weight:heavy" = -1.0\n',
    )
    [s] = load_scenarios(path)
    assert s.answers == {"spice:hot": 1.0, "weight:heavy": -1.0}


def test_bad_answer_tag_rejected(tmp_path):
    path = _write(
        tmp_path,
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n'
        '[scenario.answers]\n"cuisine:atlantis" = 1.0\n',
    )
    with pytest.raises(ValueError, match="a.*atlantis"):
        load_scenarios(path)


def test_unknown_cuisine_in_favorites_rejected(tmp_path):
    body = '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\nfavorite_cuisines = ["atlantis"]\n'
    with pytest.raises(ValueError, match="atlantis"):
        load_scenarios(_write(tmp_path, body))


def test_unknown_hated_ingredient_rejected(tmp_path):
    body = (
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\nhated_ingredients = ["unobtainium"]\n'
    )
    with pytest.raises(ValueError, match="unobtainium"):
        load_scenarios(_write(tmp_path, body))


def test_unknown_tag_weight_key_rejected(tmp_path):
    body = (
        '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\n'
        'tag_weights = { "cuisine:atlantis" = 1.0 }\n'
    )
    with pytest.raises(ValueError, match="atlantis"):
        load_scenarios(_write(tmp_path, body))


def test_favorite_dish_ids_must_be_integers(tmp_path):
    body = '[[scenario]]\nid = "a"\nname = "A"\nsplit = "tune"\nfavorite_dish_ids = ["12"]\n'
    with pytest.raises(TypeError, match="integers"):
        load_scenarios(_write(tmp_path, body))
