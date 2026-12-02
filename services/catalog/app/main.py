from collections.abc import Iterator
from functools import lru_cache

from dish_common import create_app
from dish_common.db import make_engine
from sqlalchemy import Engine
from sqlalchemy.orm import Session


@lru_cache(maxsize=1)
def _engine() -> Engine:
    return make_engine()


def get_session() -> Iterator[Session]:
    with Session(_engine()) as session:
        yield session


app = create_app("catalog")

from app.routes import router

app.include_router(router)
