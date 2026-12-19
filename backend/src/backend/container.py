from pathlib import Path

from fastapi import FastAPI

from backend.app import create_app as create_backend_app

FRONTEND_DIST = Path("/app/frontend/dist")


def create_app() -> FastAPI:
    return create_backend_app(frontend_dist=FRONTEND_DIST)
