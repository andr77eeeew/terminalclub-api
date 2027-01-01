from fastapi import FastAPI

from terminalclub_api.core.errors import register_exception_handlers
from terminalclub_api.core.logging import configure_logging
from terminalclub_api.core.middleware import RequestLoggingMiddleware
from terminalclub_api.core.settings import Settings
from terminalclub_api.health.router import router as health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()
    configure_logging(settings)
    app = FastAPI(
        title="TerminalClub API",
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    register_exception_handlers(app)
    app.add_middleware(RequestLoggingMiddleware)
    app.include_router(health_router)
    return app
