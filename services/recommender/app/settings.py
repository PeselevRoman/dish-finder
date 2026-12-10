from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    catalog_url: str = "http://localhost:8001"
    profile_url: str = "http://localhost:8002"
    http_timeout: float = 2.0
    snapshot_timeout: float = 15.0
    index_ttl_seconds: float = 300.0
    index_max_stale_seconds: float = 900.0
    index_retry_backoff_seconds: float = 30.0
    bedrock_llm_model_id: str = ""
    aws_region: str | None = None
    agent_timeout_seconds: float = 2.5
    embed_timeout_seconds: float = 1.0
    max_agent_questions: int = 3
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
