"""Free-text helpers: embedding blend into the want vector and tag merging."""

import logging

import numpy as np
from dish_embeddings import EmbeddingProvider

from app.agent.parse import Intent
from app.domain import SessionTags
from app.index import CatalogIndex

logger = logging.getLogger(__name__)

FREE_TEXT_BLEND = 1.0


def _normalized(vec: np.ndarray) -> np.ndarray | None:
    if not np.all(np.isfinite(vec)):
        return None
    norm = float(np.linalg.norm(vec))
    if not np.isfinite(norm) or norm == 0.0:
        return None
    return (vec / norm).astype(np.float32)


def blend_want(
    old: np.ndarray | None, text_vec: np.ndarray, weight: float = FREE_TEXT_BLEND
) -> np.ndarray | None:
    text = np.asarray(text_vec, dtype=np.float32)
    if text.ndim != 1 or not np.all(np.isfinite(text)):
        return None
    text_unit = _normalized(text)
    if text_unit is None:
        return None
    if old is None:
        return text_unit
    old_arr = np.asarray(old, dtype=np.float32)
    if old_arr.shape != text.shape or not np.all(np.isfinite(old_arr)):
        return None
    combined = old_arr + np.float32(weight) * text_unit
    return _normalized(combined)


def failure_reason(exc: BaseException) -> str:
    """Exception class names (and a boto error code if present), never a message: messages can
    echo request details."""
    names = [type(exc).__name__]
    cause = exc.__cause__
    if cause is not None:
        names.append(type(cause).__name__)
        response = getattr(cause, "response", None)
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        if isinstance(code, str) and code.isidentifier():
            names.append(code)
    return " <- ".join(names)


def embed_text(
    embedder: EmbeddingProvider | None, index: CatalogIndex, text: str
) -> np.ndarray | None:
    """Embed free text; None on any problem. Never raises, never logs the text."""
    if embedder is None:
        return None
    try:
        model_id = embedder.model_id
        dimensions = embedder.dimensions
        if index.embedding_model != model_id or index.dimensions != dimensions:
            logger.warning("free-text embedding skipped: embedder does not match catalog index")
            return None
        vec = np.asarray(embedder.embed_query(text), dtype=np.float32)
    except Exception as exc:  # noqa: BLE001 - embed_text must never raise
        logger.warning("free-text embedding failed: %s", failure_reason(exc))
        return None
    if vec.ndim != 1 or vec.shape[0] != dimensions or not np.all(np.isfinite(vec)):
        logger.warning("free-text embedding unusable (bad shape or non-finite values)")
        return None
    return vec


def merge_intent(tags: SessionTags, intent: Intent) -> SessionTags | None:
    required = tags.required | intent.required
    excluded = tags.excluded | intent.excluded
    if required & excluded:
        return None
    return SessionTags(required, excluded, tags.preferred | intent.preferred)
