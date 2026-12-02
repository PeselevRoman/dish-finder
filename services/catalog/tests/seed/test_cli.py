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


def test_missing_aws_credentials_is_a_clean_error(tmp_path, monkeypatch, capsys):
    src = _parquet(tmp_path / "m.parquet")

    def no_creds():
        raise cli.CliError("AWS credentials not found")

    code = cli.main(["--source", str(src)], embedder_factory=no_creds)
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


def test_missing_region_exits_2_with_one_line(tmp_path, monkeypatch, capsys):
    _fake_boto(monkeypatch)
    src = _parquet(tmp_path / "m.parquet")
    code = cli.main(
        ["--source", str(src)],
        engine_factory=lambda: object(),
        enricher_factory=lambda: RuleEnricher(),
    )
    err = capsys.readouterr().err
    assert code == 2
    assert err.count("\n") == 1
    assert "AWS_REGION (or AWS_DEFAULT_REGION)" in err
    assert "Traceback" not in err
