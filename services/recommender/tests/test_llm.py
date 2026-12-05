import pytest

from app.agent.llm import BedrockLlm, LlmError, LlmResult, ToolSpec, build_llm
from app.settings import Settings

TOOL = ToolSpec(
    name="pick",
    description="Pick dishes",
    schema={"type": "object", "properties": {"ids": {"type": "array"}}},
)


class FakeBoto:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def _response(name="pick", data=None, usage=None):
    data = {"ids": [1, 2]} if data is None else data
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"toolUse": {"toolUseId": "t1", "name": name, "input": data}}],
            }
        },
        "usage": usage or {"inputTokens": 11, "outputTokens": 7},
    }


def _llm(boto):
    return BedrockLlm("model-x", "us-east-1", 2.5, client=boto)


def test_call_returns_parsed_result():
    boto = FakeBoto(_response())
    result = _llm(boto).call("sys", "user", TOOL)
    assert isinstance(result, LlmResult)
    assert result.data == {"ids": [1, 2]}
    assert result.input_tokens == 11
    assert result.output_tokens == 7
    assert result.latency_s >= 0


def test_request_forces_tool_and_sets_limits():
    boto = FakeBoto(_response())
    llm = _llm(boto)
    llm.call("sys", "user", TOOL)
    assert llm.model_id == "model-x"
    req = boto.calls[0]
    assert req["modelId"] == "model-x"
    assert req["system"] == [{"text": "sys"}]
    assert req["messages"] == [{"role": "user", "content": [{"text": "user"}]}]
    assert req["toolConfig"]["toolChoice"] == {"tool": {"name": "pick"}}
    spec = req["toolConfig"]["tools"][0]["toolSpec"]
    assert spec["name"] == "pick"
    assert spec["inputSchema"] == {"json": TOOL.schema}
    assert req["inferenceConfig"] == {"maxTokens": 600}
    assert "temperature" not in req["inferenceConfig"]


def test_client_error_raises_llm_error():
    with pytest.raises(LlmError):
        _llm(FakeBoto(error=RuntimeError("throttled"))).call("s", "u", TOOL)


def test_no_tool_use_raises():
    resp = {"output": {"message": {"content": [{"text": "hi"}]}}, "usage": {}}
    with pytest.raises(LlmError):
        _llm(FakeBoto(resp)).call("s", "u", TOOL)


def test_wrong_tool_name_raises():
    with pytest.raises(LlmError):
        _llm(FakeBoto(_response(name="other"))).call("s", "u", TOOL)


def test_non_dict_input_raises():
    with pytest.raises(LlmError):
        _llm(FakeBoto(_response(data=[1, 2]))).call("s", "u", TOOL)


def test_malformed_response_raises():
    with pytest.raises(LlmError):
        _llm(FakeBoto({})).call("s", "u", TOOL)


def test_build_llm_none_for_empty_model_id():
    assert build_llm(Settings(_env_file=None, bedrock_llm_model_id="")) is None


def test_build_llm_returns_client_without_network():
    llm = build_llm(Settings(_env_file=None, bedrock_llm_model_id="m", aws_region="us-east-1"))
    assert llm is not None
    assert llm.model_id == "m"
