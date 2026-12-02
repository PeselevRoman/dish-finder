import os
from collections.abc import Iterator

import pytest
from dish_common.testing import temp_schema_engine
from sqlalchemy.engine import Engine

from app.models import Base


def pytest_configure(config: pytest.Config) -> None:
    if not os.environ.get("DATABASE_URL"):
        raise pytest.UsageError(
            "DATABASE_URL is not set. Run tests with: "
            "uv run --env-file ../../.env pytest"
        )


@pytest.fixture
def temp_engine() -> Iterator[Engine]:
    with temp_schema_engine("catalog", Base.metadata) as engine:
        yield engine
