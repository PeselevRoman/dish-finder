from dish_common.testing import describe_fingerprint_diff

BASE = {
    "catalog": {"columns": [("dish", "id", "integer", "NO")], "versions": [("0001",)]},
    "profile": {"columns": [], "versions": []},
}


def test_identical_fingerprints_have_no_diff():
    assert describe_fingerprint_diff(BASE, {k: dict(v) for k, v in BASE.items()}) == ""


def test_added_column_and_changed_version_are_reported():
    after = {
        "catalog": {
            "columns": [*BASE["catalog"]["columns"], ("dish", "photo_credit_url", "text", "YES")],
            "versions": [("0002",)],
        },
        "profile": BASE["profile"],
    }
    diff = describe_fingerprint_diff(BASE, after)
    assert "catalog.columns: added ('dish', 'photo_credit_url', 'text', 'YES')" in diff
    assert "catalog.versions: added ('0002',)" in diff
    assert "catalog.versions: removed ('0001',)" in diff


def test_schema_appearing_or_disappearing_is_reported():
    absent = {"catalog": {"columns": [], "versions": []}, "profile": BASE["profile"]}
    assert "removed" in describe_fingerprint_diff(BASE, absent)
    assert "added" in describe_fingerprint_diff(absent, BASE)
