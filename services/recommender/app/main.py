from dish_common import create_app

from app.routes import router
from app.tracing import flush_tracer

app = create_app("recommender")
app.include_router(router)
app.router.on_shutdown.append(flush_tracer)
