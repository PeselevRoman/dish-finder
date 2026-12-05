import pytest

from app.tracing import NoopTracer, get_tracer


def test_noop_tracer_span_is_a_context_manager_and_swallows_nothing():
    tracer = NoopTracer()
    with tracer.span("ok", a=1):
        pass
    with pytest.raises(RuntimeError), tracer.span("boom"):
        raise RuntimeError("x")
    assert isinstance(get_tracer(), NoopTracer)
