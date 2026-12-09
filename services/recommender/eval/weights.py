"""Temporarily override the scoring weights in app.search for one eval run."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager

import app.search as search_module


@contextmanager
def use_weights(overrides: Mapping[str, float]) -> Iterator[None]:
    for name in overrides:
        if not name.startswith("W_") or not hasattr(search_module, name):
            raise ValueError(f"unknown weight {name}")
    saved = {name: getattr(search_module, name) for name in overrides}
    try:
        for name, value in overrides.items():
            setattr(search_module, name, value)
        yield
    finally:
        for name, value in saved.items():
            setattr(search_module, name, value)
