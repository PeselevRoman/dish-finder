from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Any

from dish_common.db import make_engine
from dish_embeddings.bedrock_provider import BedrockEmbeddingProvider
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.agent.graph import AgentDeps, AgentRunner
from app.agent.llm import build_llm
from app.clients import CatalogClient, ProfileClient
from app.provider import IndexProvider
from app.settings import Settings, get_settings
from app.tracing import get_tracer


@lru_cache(maxsize=1)
def _engine() -> Engine:
    return make_engine()


def get_db() -> Iterator[Session]:
    with Session(_engine()) as session:
        yield session


@lru_cache(maxsize=1)
def get_index_provider() -> IndexProvider:
    s = get_settings()
    return IndexProvider(
        CatalogClient(s.catalog_url, s.snapshot_timeout),
        s.index_ttl_seconds,
        s.index_max_stale_seconds,
        retry_backoff=s.index_retry_backoff_seconds,
    )


@lru_cache(maxsize=1)
def get_catalog_client() -> CatalogClient:
    s = get_settings()
    return CatalogClient(s.catalog_url, s.http_timeout)


@lru_cache(maxsize=1)
def get_profile_client() -> ProfileClient:
    s = get_settings()
    return ProfileClient(s.profile_url, s.http_timeout)


class _LazyBedrockClient:
    """bedrock-runtime client created on first call, with tight timeouts and no retries."""

    def __init__(self, settings: Settings, factory: Callable[..., Any] | None = None) -> None:
        self._settings = settings
        self._factory = factory
        self._client: Any = None

    def _get(self) -> Any:
        if self._client is None:
            factory = self._factory
            if factory is None:
                import boto3

                factory = boto3.client
            from botocore.config import Config

            config = Config(
                read_timeout=self._settings.embed_timeout_seconds,
                connect_timeout=1.0,
                retries={"max_attempts": 0},
            )
            self._client = factory(
                "bedrock-runtime", region_name=self._settings.aws_region, config=config
            )
        return self._client

    def invoke_model(self, **kwargs: Any) -> Any:
        return self._get().invoke_model(**kwargs)


def build_embedder(
    settings: Settings, factory: Callable[..., Any] | None = None
) -> BedrockEmbeddingProvider:
    return BedrockEmbeddingProvider(client=_LazyBedrockClient(settings, factory))


@lru_cache(maxsize=1)
def get_agent_runner() -> AgentRunner:
    s = get_settings()
    # The Bedrock embedder creates its AWS client on first use, so nothing runs at startup.
    embedder = build_embedder(s) if s.bedrock_llm_model_id else None
    return AgentRunner(
        AgentDeps(
            provider=get_index_provider(),
            profile_client=get_profile_client(),
            llm=build_llm(s),
            embedder=embedder,
            tracer=get_tracer(),
            max_agent_questions=s.max_agent_questions,
        )
    )
