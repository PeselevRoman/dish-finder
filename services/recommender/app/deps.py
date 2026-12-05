from collections.abc import Iterator
from functools import lru_cache

from dish_common.db import make_engine
from dish_embeddings.bedrock_provider import BedrockEmbeddingProvider
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.agent.graph import AgentDeps, AgentRunner
from app.agent.llm import build_llm
from app.clients import CatalogClient, ProfileClient
from app.provider import IndexProvider
from app.settings import get_settings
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
    )


@lru_cache(maxsize=1)
def get_profile_client() -> ProfileClient:
    s = get_settings()
    return ProfileClient(s.profile_url, s.http_timeout)


@lru_cache(maxsize=1)
def get_agent_runner() -> AgentRunner:
    s = get_settings()
    # The Bedrock embedder creates its AWS client on first use, so nothing runs at startup.
    embedder = (
        BedrockEmbeddingProvider(region_name=s.aws_region) if s.bedrock_llm_model_id else None
    )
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
