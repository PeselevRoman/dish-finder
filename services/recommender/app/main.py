from dish_common import create_app

from app.routes import router

app = create_app("recommender")
app.include_router(router)
