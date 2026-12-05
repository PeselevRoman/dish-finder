from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Protocol


class Tracer(Protocol):
    def span(self, name: str, **attrs: object) -> AbstractContextManager[None]: ...


class NoopTracer:
    @contextmanager
    def span(self, name: str, **attrs: object) -> Iterator[None]:
        yield


_TRACER: Tracer = NoopTracer()


def get_tracer() -> Tracer:
    return _TRACER
