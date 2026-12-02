from dish_common import create_app

from app.deps import get_session
from app.routes import router

__all__ = ["app", "get_session"]

app = create_app("profile")
app.include_router(router)
