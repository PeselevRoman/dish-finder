import pytest

from app import tracing
from app.settings import Settings
from app.tracing import (
    LangfuseTracer,
    NoopTracer,
    build_tracer,
    flush_tracer,
    get_tracer,
    set_tracer,
)


def test_noop_tracer_span_is_a_context_manager_and_swallows_nothing():
    tracer = NoopTracer()
    with tracer.span("ok", a=1):
        pass
    with pytest.raises(RuntimeError), tracer.span("boom"):
        raise RuntimeError("x")
    assert isinstance(get_tracer(), NoopTracer)


# ---- generations, Langfuse tracer, build_tracer ----


class FakeObs:
    def __init__(self, calls, kwargs, boom=False):
        self.calls, self.kwargs, self.boom = calls, kwargs, boom
        self.updates = []

    def __enter__(self):
        if self.boom:
            raise RuntimeError("sdk enter")
        self.calls.append(("enter", self.kwargs))
        return self

    def __exit__(self, *exc):
        if self.boom:
            raise RuntimeError("sdk exit")
        self.calls.append(("exit", exc[0]))
        return False

    def update(self, **kw):
        if self.boom:
            raise RuntimeError("sdk update")
        self.updates.append(kw)


class FakeClient:
    def __init__(self, boom=False):
        self.calls = []
        self.boom = boom
        self.last = None

    def start_as_current_observation(self, **kw):
        if self.boom:
            raise RuntimeError("sdk start")
        self.last = FakeObs(self.calls, kw, self.boom)
        return self.last

    def flush(self):
        if self.boom:
            raise RuntimeError("sdk flush")
        self.calls.append(("flush",))


def test_noop_generation_works_and_propagates():
    tracer = NoopTracer()
    with tracer.generation("g", model="m", prompt_version="m3-v1", input={"a": 1}) as gen:
        gen.set_output({"x": 1}, {"input_tokens": 1})
    with (
        pytest.raises(RuntimeError),
        tracer.generation("g", model="m", prompt_version="m3-v1", input=1),
    ):
        raise RuntimeError("x")


def test_langfuse_generation_records_everything():
    client = FakeClient()
    tracer = LangfuseTracer(client)
    with tracer.generation("agent", model="haiku", prompt_version="m3-v1", input={"q": 1}) as gen:
        gen.set_output({"picks": [1]}, {"input": 10, "output": 5})
    kw = client.calls[0][1]
    assert kw["as_type"] == "generation"
    assert kw["name"] == "agent"
    assert kw["model"] == "haiku"
    assert kw["input"] == {"q": 1}
    assert kw["version"] == "m3-v1"
    assert kw["metadata"] == {"prompt_version": "m3-v1"}
    assert client.last.updates == [
        {"output": {"picks": [1]}, "usage_details": {"input": 10, "output": 5}}
    ]
    assert client.calls[-1] == ("exit", None)


def test_langfuse_generation_without_usage_omits_usage_details():
    client = FakeClient()
    with LangfuseTracer(client).generation("g", model="m", prompt_version="v", input=1) as gen:
        gen.set_output("o")
    assert client.last.updates == [{"output": "o"}]


def test_langfuse_span_records_name_and_attrs():
    client = FakeClient()
    with LangfuseTracer(client).span("search_dishes", n=3):
        pass
    kw = client.calls[0][1]
    assert kw["as_type"] == "span"
    assert kw["name"] == "search_dishes"
    assert kw["metadata"] == {"n": 3}


def test_broken_sdk_never_breaks_body():
    tracer = LangfuseTracer(FakeClient(boom=True))
    ran = []
    with tracer.span("s", a=1):
        ran.append("span")
    with tracer.generation("g", model="m", prompt_version="v", input=1) as gen:
        gen.set_output("o", {"input": 1})
        ran.append("gen")
    assert ran == ["span", "gen"]


def test_broken_update_and_exit_do_not_break_body():
    client = FakeClient()
    tracer = LangfuseTracer(client)
    with tracer.generation("g", model="m", prompt_version="v", input=1) as gen:
        client.last.boom = True
        gen.set_output("o")


def test_body_exceptions_propagate_with_broken_and_working_sdk():
    for client in (FakeClient(boom=True), FakeClient()):
        tracer = LangfuseTracer(client)
        with pytest.raises(KeyError), tracer.span("s"):
            raise KeyError("k")
        with (
            pytest.raises(KeyError),
            tracer.generation("g", model="m", prompt_version="v", input=1),
        ):
            raise KeyError("k")


def test_body_exception_reaches_sdk_exit():
    client = FakeClient()
    with pytest.raises(ValueError), LangfuseTracer(client).span("s"):
        raise ValueError("v")
    assert client.calls[-1] == ("exit", ValueError)


def test_build_tracer_noop_without_both_keys(monkeypatch):
    for var in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"):
        monkeypatch.delenv(var, raising=False)
    assert isinstance(build_tracer(Settings(_env_file=None)), NoopTracer)
    only_pub = Settings(_env_file=None, langfuse_public_key="pk")
    assert isinstance(build_tracer(only_pub), NoopTracer)


def test_build_tracer_langfuse_with_keys(monkeypatch):
    made = []

    def fake_ctor(**kw):
        made.append(kw)
        return FakeClient()

    monkeypatch.setattr(tracing, "Langfuse", fake_ctor)
    s = Settings(_env_file=None, langfuse_public_key="pk", langfuse_secret_key="sk")
    assert isinstance(build_tracer(s), LangfuseTracer)
    assert made[0]["public_key"] == "pk"
    assert made[0]["secret_key"] == "sk"
    s2 = Settings(
        _env_file=None,
        langfuse_public_key="pk",
        langfuse_secret_key="sk",
        langfuse_host="https://h",
    )
    build_tracer(s2)
    assert made[1]["base_url"] == "https://h"


def test_build_tracer_construction_failure_returns_noop(monkeypatch):
    def boom(**kw):
        raise RuntimeError("no")

    monkeypatch.setattr(tracing, "Langfuse", boom)
    s = Settings(_env_file=None, langfuse_public_key="pk", langfuse_secret_key="sk")
    assert isinstance(build_tracer(s), NoopTracer)


def test_get_tracer_cached_and_overridable(monkeypatch):
    set_tracer(None)
    built = []
    monkeypatch.setattr(tracing, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(tracing, "build_tracer", lambda s: built.append(1) or NoopTracer())
    a = get_tracer()
    assert get_tracer() is a
    assert len(built) == 1
    mine = NoopTracer()
    set_tracer(mine)
    assert get_tracer() is mine
    set_tracer(None)


def test_flush_tracer_calls_client_and_never_raises():
    client = FakeClient()
    set_tracer(LangfuseTracer(client))
    try:
        flush_tracer()
        assert ("flush",) in client.calls
        set_tracer(LangfuseTracer(FakeClient(boom=True)))
        flush_tracer()
    finally:
        set_tracer(None)


def test_default_tracer_is_noop_even_with_langfuse_env_keys(monkeypatch):
    from app.settings import get_settings

    def boom(**kw):
        raise AssertionError("Langfuse constructor must not be called in tests")

    monkeypatch.setattr(tracing, "Langfuse", boom)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    get_settings.cache_clear()
    try:
        assert isinstance(get_tracer(), NoopTracer)
    finally:
        get_settings.cache_clear()
