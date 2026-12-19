from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.bookings import router as bookings_router
from backend.api.errors import register_error_handlers
from backend.api.health import router as health_router
from backend.api.meeting_types import router as meeting_types_router
from backend.api.owner import router as owner_router
from backend.storage.calendar import CalendarStore

API_PREFIX = "/api"

Clock = Callable[[], datetime]


def create_app(
    calendar_store: CalendarStore | None = None,
    clock: Clock | None = None,
    *,
    frontend_dist: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="Календарь звонков")
    app.state.calendar_store = calendar_store or CalendarStore()
    app.state.clock = clock if clock is not None else lambda: datetime.now(UTC)
    register_error_handlers(app)
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(meeting_types_router, prefix=API_PREFIX)
    app.include_router(bookings_router, prefix=API_PREFIX)
    app.include_router(owner_router, prefix=API_PREFIX)

    if frontend_dist is not None:
        frontend_index = frontend_dist / "index.html"
        frontend_assets = frontend_dist / "assets"
        if not frontend_index.is_file():
            raise ValueError("frontend_dist must contain index.html")
        if not frontend_assets.is_dir():
            raise ValueError("frontend_dist must contain assets/")

        app.mount("/assets", StaticFiles(directory=frontend_assets), name="assets")

        async def serve_frontend() -> FileResponse:
            return FileResponse(frontend_index)

        for path in ("/", "/booking", "/owner"):
            app.add_api_route(path, serve_frontend, include_in_schema=False)

    return app
