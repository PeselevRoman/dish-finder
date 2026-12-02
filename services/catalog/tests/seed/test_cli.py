from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from dish_embeddings import FakeEmbeddingProvider
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dish
from app.seed import __main__ as cli
from app.seed.enrich import RuleEnricher

CUISINES = ["Italian", "Thai"]


def _parquet(path: Path, n: int = 8) -> Path:
    cols = {
        "dish_id": list(range(1, n + 1)),
        "dish_name": [f"Dish {i}" for i in range(1, n + 1)],
        "cuisine": [CUISINES[i % 2] for i in range(n)],
        "description": ["desc"] * n,
        "ingredients": ["onion, garlic"] * n,
        "dietary_tags": ["none"] * n,
        "spice_level": ["mild"] * n,
        "flavor_profile": ["savory"] * n,
        "price_range": ["mid"] * n,
    }
    pq.write_table(pa.table(cols), path)
    return path


def test_dry_run_prints_summary_without_db_or_bedrock(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    src = _parquet(tmp_path / "m.parquet")
    assert cli.main(["--dry-run", "--source", str(src)]) == 0
    out = capsys.readouterr().out
    assert "dishes: 8" in out and "restaurants: 6" in out and "fallbacks: 0" in out


def test_main_loads_into_temp_schema_with_injected_factories(tmp_path, temp_engine, capsys):
    src = _parquet(tmp_path / "m.parquet")
    args = ["--source", str(src)]
    kw = {
        "embedder_factory": FakeEmbeddingProvider,
        "enricher_factory": RuleEnricher,
        "engine_factory": lambda: temp_engine,
    }
    assert cli.main(args, **kw) == 0
    assert cli.main(args, **kw) == 0
    with Session(temp_engine) as s:
        assert s.scalar(select(func.count()).select_from(Dish)) == 8
    assert "dishes: 8" in capsys.readouterr().out


def test_missing_database_url_is_a_clean_error(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    src = _parquet(tmp_path / "m.parquet")
    code = cli.main(
        ["--source", str(src)],
        embedder_factory=lambda: FakeEmbeddingProvider(),
        enricher_factory=lambda: RuleEnricher(),
    )
    assert code == 2
    assert "DATABASE_URL" in capsys.readouterr().err


def test_missing_aws_credentials_is_a_clean_error(tmp_path, temp_engine, capsys):
    src = _parquet(tmp_path / "m.parquet")

    def no_creds():
        raise cli.CliError("AWS credentials not found")

    code = cli.main(
        ["--source", str(src)], embedder_factory=no_creds, engine_factory=lambda: temp_engine
    )
    assert code == 2
    assert "AWS" in capsys.readouterr().err


def test_download_uses_http_client_when_source_missing(tmp_path):
    payload = _parquet(tmp_path / "src.parquet").read_bytes()
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=payload)

    dest = tmp_path / "raw" / "menuvision.parquet"
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    cli.download_dataset(dest, client=client)
    assert dest.read_bytes() == payload
    assert seen[0].endswith("data/train-00000-of-00001.parquet")
    cli.download_dataset(dest, client=client)  # present: no second download
    assert len(seen) == 1


def test_download_failure_is_a_clean_error(tmp_path, capsys):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    code = cli.main(
        ["--source", str(tmp_path / "missing.parquet")],
        http_client=client,
        embedder_factory=lambda: FakeEmbeddingProvider(),
        enricher_factory=lambda: RuleEnricher(),
    )
    assert code == 2
    assert "download" in capsys.readouterr().err.lower()
    assert not (tmp_path / "missing.parquet").exists()


def test_default_embedder_checks_aws_credentials_and_region(monkeypatch):
    import boto3

    class Sess:
        region_name = None

        def __init__(self, region_name=None):
            pass

        def get_credentials(self):
            return None

    monkeypatch.setattr(boto3, "Session", Sess)
    with pytest.raises(cli.CliError, match="AWS"):
        cli.default_embedder()


def _fake_boto(monkeypatch):
    import boto3

    seen = {}

    class Sess:
        def __init__(self, region_name=None):
            import os

            self.region_name = region_name or os.environ.get("AWS_DEFAULT_REGION")
            seen["region"] = self.region_name

        def get_credentials(self):
            return object()

    monkeypatch.setattr(boto3, "Session", Sess)
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    return seen


def test_aws_region_env_passes_region_check(monkeypatch):
    seen = _fake_boto(monkeypatch)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    emb = cli.default_embedder()
    assert seen["region"] == "us-east-1"
    assert emb._region_name == "us-east-1"


def test_missing_region_exits_2_with_one_line(tmp_path, monkeypatch, temp_engine, capsys):
    _fake_boto(monkeypatch)
    src = _parquet(tmp_path / "m.parquet")
    code = cli.main(
        ["--source", str(src)],
        engine_factory=lambda: temp_engine,
        enricher_factory=lambda: RuleEnricher(),
    )
    err = capsys.readouterr().err
    assert code == 2
    assert err.count("\n") == 1
    assert "AWS_REGION (or AWS_DEFAULT_REGION)" in err
    assert "Traceback" not in err


class _CountingEmbedder(FakeEmbeddingProvider):
    calls = 0

    def embed_documents(self, texts):
        type(self).calls += 1
        return super().embed_documents(texts)


def _assert_preflight_failure(tmp_path, capsys, engine):
    _CountingEmbedder.calls = 0
    enriched = []

    class CountingEnricher(RuleEnricher):
        def enrich_many(self, dishes):
            enriched.append(len(dishes))
            return super().enrich_many(dishes)

    code = cli.main(
        ["--source", str(_parquet(tmp_path / "m.parquet"))],
        embedder_factory=_CountingEmbedder,
        enricher_factory=CountingEnricher,
        engine_factory=lambda: engine,
    )
    err = capsys.readouterr().err
    assert code == 2
    assert "DATABASE_URL" in err and "alembic upgrade head" in err
    assert "Traceback" not in err and len(err.strip().splitlines()) == 1
    assert _CountingEmbedder.calls == 0 and enriched == []


def test_unmigrated_schema_fails_before_any_enrichment_or_embedding(tmp_path, capsys):
    from dish_common.testing import temp_schema_engine
    from sqlalchemy import MetaData

    with temp_schema_engine("catalog", MetaData()) as engine:
        _assert_preflight_failure(tmp_path, capsys, engine)


def test_unreachable_database_fails_before_any_enrichment_or_embedding(tmp_path, capsys):
    from sqlalchemy import create_engine

    engine = create_engine(
        "postgresql+psycopg://nobody:pw@127.0.0.1:1/none", connect_args={"connect_timeout": 2}
    )
    _assert_preflight_failure(tmp_path, capsys, engine)


class _FailingEnricher(RuleEnricher):
    """Looks like BedrockEnricher: every dish fell back and a first error was remembered."""

    first_error = "ValidationException: on-demand throughput isn't supported"

    def enrich_many(self, dishes):
        self.fallback_count = len(dishes)
        return super().enrich_many(dishes)


def test_all_dishes_fell_back_aborts_before_embedding_and_database(tmp_path, temp_engine, capsys):
    _CountingEmbedder.calls = 0
    code = cli.main(
        ["--source", str(_parquet(tmp_path / "m.parquet"))],
        embedder_factory=_CountingEmbedder,
        enricher_factory=_FailingEnricher,
        engine_factory=lambda: temp_engine,
    )
    err = capsys.readouterr().err
    assert code == 2
    assert "ValidationException" in err and "on-demand throughput" in err
    assert _CountingEmbedder.calls == 0
    with Session(temp_engine) as s:
        assert s.scalar(select(func.count()).select_from(Dish)) == 0


def test_partial_fallback_does_not_abort(tmp_path, temp_engine):
    class Partial(_FailingEnricher):
        def enrich_many(self, dishes):
            out = RuleEnricher.enrich_many(self, dishes)
            self.fallback_count = len(dishes) - 1
            return out

    code = cli.main(
        ["--source", str(_parquet(tmp_path / "m.parquet"))],
        embedder_factory=FakeEmbeddingProvider,
        enricher_factory=Partial,
        engine_factory=lambda: temp_engine,
    )
    assert code == 0


def test_all_fallback_without_a_remembered_error_does_not_abort(tmp_path, temp_engine):
    class Throttled(_FailingEnricher):
        first_error = None  # throttling alone is not remembered

    code = cli.main(
        ["--source", str(_parquet(tmp_path / "m.parquet"))],
        embedder_factory=FakeEmbeddingProvider,
        enricher_factory=Throttled,
        engine_factory=lambda: temp_engine,
    )
    assert code == 0
