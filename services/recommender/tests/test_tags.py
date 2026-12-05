import pytest

from app.tags import parse_tag, tag


def test_parse_tag_accepts_valid():
    assert parse_tag("cuisine:italian") == "cuisine:italian"


def test_tag_joins_group_and_value():
    assert tag("diet", "vegan") == "diet:vegan"


@pytest.mark.parametrize("raw", ["italian", "cuisine:klingon", "flavour:savory", ""])
def test_parse_tag_rejects_bad(raw):
    with pytest.raises(ValueError):
        parse_tag(raw)
