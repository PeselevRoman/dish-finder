from app.settings import Settings, get_settings


def test_settings_defaults(monkeypatch):
    for name in (
        "CATALOG_URL",
        "PROFILE_URL",
        "HTTP_TIMEOUT",
        "SNAPSHOT_TIMEOUT",
        "INDEX_TTL_SECONDS",
        "INDEX_MAX_STALE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert s.catalog_url == "http://localhost:8001"
    assert s.profile_url == "http://localhost:8002"
    assert s.http_timeout == 2.0
    assert s.snapshot_timeout == 15.0
    assert s.index_ttl_seconds == 300
    assert s.index_max_stale_seconds == 900


def test_settings_read_env(monkeypatch):
    monkeypatch.setenv("CATALOG_URL", "http://catalog.test:9000")
    get_settings.cache_clear()
    try:
        assert get_settings().catalog_url == "http://catalog.test:9000"
    finally:
        get_settings.cache_clear()


def test_snapshot_timeout_env_override(monkeypatch):
    monkeypatch.setenv("SNAPSHOT_TIMEOUT", "30")
    assert Settings(_env_file=None).snapshot_timeout == 30.0


def test_real_deps_build_without_connecting(monkeypatch):
    from app import deps
    from app.clients import CatalogClient, ProfileClient
    from app.provider import IndexProvider

    monkeypatch.setenv("CATALOG_URL", "http://catalog.invalid:1")
    monkeypatch.setenv("PROFILE_URL", "http://profile.invalid:1")
    monkeypatch.setenv("SNAPSHOT_TIMEOUT", "7")
    get_settings.cache_clear()
    deps.get_index_provider.cache_clear()
    deps.get_profile_client.cache_clear()
    try:
        provider = deps.get_index_provider()
        client = deps.get_profile_client()
        assert isinstance(provider, IndexProvider)
        assert isinstance(provider._client, CatalogClient)
        assert provider._client._timeout == 7.0
        assert isinstance(client, ProfileClient)
        assert client._timeout == 2.0
        assert provider._state is None  # nothing loaded: the build did not connect
    finally:
        get_settings.cache_clear()
        deps.get_index_provider.cache_clear()
        deps.get_profile_client.cache_clear()
