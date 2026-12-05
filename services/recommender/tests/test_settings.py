from app.settings import Settings, get_settings


def test_settings_defaults(monkeypatch):
    for name in (
        "CATALOG_URL",
        "PROFILE_URL",
        "HTTP_TIMEOUT",
        "INDEX_TTL_SECONDS",
        "INDEX_MAX_STALE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert s.catalog_url == "http://localhost:8001"
    assert s.profile_url == "http://localhost:8002"
    assert s.http_timeout == 2.0
    assert s.index_ttl_seconds == 300
    assert s.index_max_stale_seconds == 900


def test_settings_read_env(monkeypatch):
    monkeypatch.setenv("CATALOG_URL", "http://catalog.test:9000")
    get_settings.cache_clear()
    try:
        assert get_settings().catalog_url == "http://catalog.test:9000"
    finally:
        get_settings.cache_clear()
