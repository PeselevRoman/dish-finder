# Build context is the repository root (the service depends on libs/common and libs/embeddings).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY libs/common /app/libs/common
COPY libs/embeddings /app/libs/embeddings
COPY services/recommender /app/services/recommender

WORKDIR /app/services/recommender
RUN uv sync --frozen --no-dev

ENV PATH="/app/services/recommender/.venv/bin:$PATH"
USER nobody
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
