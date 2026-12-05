import os

import pytest


@pytest.mark.parametrize(
    "name",
    ["LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"],
)
def test_langsmith_tracing_is_off_in_tests(name):
    assert os.environ[name] == "false"
