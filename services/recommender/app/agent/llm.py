"""LLM client: one Bedrock Converse call with a forced tool, returning the tool input as a dict.

The Bedrock client is injectable so tests never touch the network. Every failure becomes LlmError.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.settings import Settings

log = logging.getLogger(__name__)

MAX_TOKENS = 600


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict


@dataclass(frozen=True)
class LlmResult:
    data: dict
    input_tokens: int
    output_tokens: int
    latency_s: float


class LlmError(Exception):
    pass


class LlmClient(Protocol):
    model_id: str

    def call(self, system: str, user: str, tool: ToolSpec) -> LlmResult: ...


class BedrockLlm:
    def __init__(
        self, model_id: str, region: str | None, timeout: float, client: Any | None = None
    ) -> None:
        self.model_id = model_id
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=region or None,
                config=Config(
                    read_timeout=timeout, connect_timeout=1.0, retries={"max_attempts": 0}
                ),
            )
        self._client = client

    def call(self, system: str, user: str, tool: ToolSpec) -> LlmResult:
        started = time.perf_counter()
        try:
            response = self._client.converse(
                modelId=self.model_id,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                toolConfig={
                    "tools": [
                        {
                            "toolSpec": {
                                "name": tool.name,
                                "description": tool.description,
                                "inputSchema": {"json": tool.schema},
                            }
                        }
                    ],
                    "toolChoice": {"tool": {"name": tool.name}},
                },
                inferenceConfig={"maxTokens": MAX_TOKENS},
            )
        except Exception as exc:
            raise LlmError(f"bedrock call failed: {type(exc).__name__}") from exc
        latency = time.perf_counter() - started
        try:
            blocks = response["output"]["message"]["content"]
            usage = response.get("usage") or {}
            input_tokens = int(usage.get("inputTokens", 0))
            output_tokens = int(usage.get("outputTokens", 0))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise LlmError("malformed bedrock response") from exc
        for block in blocks:
            use = block.get("toolUse") if isinstance(block, dict) else None
            if use is None:
                continue
            if use.get("name") != tool.name:
                raise LlmError("unexpected tool name")
            data = use.get("input")
            if not isinstance(data, dict):
                raise LlmError("tool input is not an object")
            return LlmResult(data, input_tokens, output_tokens, latency)
        raise LlmError("no toolUse block in response")


def build_llm(settings: Settings) -> LlmClient | None:
    if not settings.bedrock_llm_model_id:
        log.info("BEDROCK_LLM_MODEL_ID is empty: agent disabled, using fallback")
        return None
    try:
        return BedrockLlm(
            settings.bedrock_llm_model_id, settings.aws_region, settings.agent_timeout_seconds
        )
    except Exception as exc:  # noqa: BLE001 - no LLM means fallback, never a failure
        log.warning("cannot build Bedrock client (%s): agent disabled", type(exc).__name__)
        return None
