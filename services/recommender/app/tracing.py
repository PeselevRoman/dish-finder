import logging
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from typing import Any, Protocol

from langfuse import Langfuse

from app.settings import Settings, get_settings

log = logging.getLogger(__name__)


class Generation(Protocol):
    def set_output(self, output: object, usage: Mapping[str, int] | None = None) -> None: ...


class Tracer(Protocol):
    def span(self, name: str, **attrs: object) -> AbstractContextManager[None]: ...

    def generation(
        self, name: str, *, model: str, prompt_version: str, input: object
    ) -> AbstractContextManager[Generation]: ...


class _NoopGeneration:
    def set_output(self, output: object, usage: Mapping[str, int] | None = None) -> None:
        return None


class NoopTracer:
    @contextmanager
    def span(self, name: str, **attrs: object) -> Iterator[None]:
        yield

    @contextmanager
    def generation(
        self, name: str, *, model: str, prompt_version: str, input: object
    ) -> Iterator[Generation]:
        yield _NoopGeneration()


class _LangfuseGeneration:
    def __init__(self, obs: Any) -> None:
        self._obs = obs

    def set_output(self, output: object, usage: Mapping[str, int] | None = None) -> None:
        try:
            kwargs: dict[str, Any] = {"output": output}
            if usage:
                kwargs["usage_details"] = dict(usage)
            self._obs.update(**kwargs)
        except Exception:
            log.warning("langfuse set_output failed", exc_info=True)


@contextmanager
def _guarded(start: Callable[[], Any]) -> Iterator[Any]:
    """Run the SDK observation around the body; SDK errors are logged, body errors propagate."""
    cm: Any = None
    obs: Any = None
    try:
        cm = start()
        obs = cm.__enter__()
    except Exception:
        log.warning("langfuse start failed", exc_info=True)
        cm = None
    try:
        yield obs
    except BaseException:
        _safe_exit(cm, sys.exc_info())
        raise
    else:
        _safe_exit(cm, (None, None, None))


def _safe_exit(cm: Any, exc_info: tuple[Any, Any, Any]) -> None:
    if cm is None:
        return
    try:
        cm.__exit__(*exc_info)
    except Exception:
        log.warning("langfuse end failed", exc_info=True)


class LangfuseTracer:
    def __init__(self, client: Any) -> None:
        self._client = client

    @contextmanager
    def span(self, name: str, **attrs: object) -> Iterator[None]:
        with _guarded(
            lambda: self._client.start_as_current_observation(
                name=name, as_type="span", metadata=attrs or None
            )
        ):
            yield

    @contextmanager
    def generation(
        self, name: str, *, model: str, prompt_version: str, input: object
    ) -> Iterator[Generation]:
        with _guarded(
            lambda: self._client.start_as_current_observation(
                name=name,
                as_type="generation",
                model=model,
                input=input,
                version=prompt_version,
                metadata={"prompt_version": prompt_version},
            )
        ) as obs:
            yield _LangfuseGeneration(obs) if obs is not None else _NoopGeneration()

    def flush(self) -> None:
        self._client.flush()


def build_tracer(settings: Settings) -> Tracer:
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return NoopTracer()
    try:
        kwargs: dict[str, Any] = {
            "public_key": settings.langfuse_public_key,
            "secret_key": settings.langfuse_secret_key,
        }
        if settings.langfuse_host:
            kwargs["base_url"] = settings.langfuse_host
        return LangfuseTracer(Langfuse(**kwargs))
    except Exception:
        log.warning("langfuse client construction failed; tracing disabled", exc_info=True)
        return NoopTracer()


_TRACER: Tracer | None = None


def get_tracer() -> Tracer:
    global _TRACER
    if _TRACER is None:
        _TRACER = build_tracer(get_settings())
    return _TRACER


def set_tracer(tracer: Tracer | None) -> None:
    global _TRACER
    _TRACER = tracer


def flush_tracer() -> None:
    try:
        tracer = _TRACER
        flush = getattr(tracer, "flush", None)
        if flush is not None:
            flush()
    except Exception:
        log.warning("langfuse flush failed", exc_info=True)
