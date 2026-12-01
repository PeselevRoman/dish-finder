"""Builds a FastAPI app with the shared conventions applied."""

from fastapi import FastAPI

from dish_common.errors import install_error_handlers
from dish_common.logs import configure_logging
from dish_common.settings import CommonSettings


def create_app(service_name: str, *, version: str = "0.1.0") -> FastAPI:
    settings = CommonSettings()
    configure_logging(settings.log_level, service_name)

    app = FastAPI(title=f"Dish Finder {service_name}", version=version)
    install_error_handlers(app)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    return app
