from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app


def create_frontend_dist(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text("<!doctype html><title>Booking app</title>")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.css").write_text("body { color: red; }")
    return tmp_path


@pytest.mark.parametrize("path", ["/", "/booking", "/owner"])
def test_frontend_pages_serve_index_html(tmp_path: Path, path: str) -> None:
    client = TestClient(create_app(frontend_dist=create_frontend_dist(tmp_path)))

    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Booking app" in response.text


def test_frontend_assets_are_served(tmp_path: Path) -> None:
    client = TestClient(create_app(frontend_dist=create_frontend_dist(tmp_path)))

    response = client.get("/assets/app.css")

    assert response.status_code == 200
    assert response.text == "body { color: red; }"


@pytest.mark.parametrize("path", ["/unknown", "/api/unknown", "/assets/missing.css"])
def test_unknown_paths_return_404_without_frontend_html(tmp_path: Path, path: str) -> None:
    client = TestClient(create_app(frontend_dist=create_frontend_dist(tmp_path)))

    response = client.get(path)

    assert response.status_code == 404
    assert "Booking app" not in response.text


def test_frontend_routes_do_not_change_api_or_openapi(tmp_path: Path) -> None:
    client = TestClient(create_app(frontend_dist=create_frontend_dist(tmp_path)))

    health_response = client.get("/api/health")
    openapi_response = client.get("/openapi.json")
    documented_paths = openapi_response.json()["paths"]

    assert health_response.status_code == 200
    assert health_response.json() == {"status": "ok"}
    assert openapi_response.status_code == 200
    assert "/" not in documented_paths
    assert "/booking" not in documented_paths
    assert "/owner" not in documented_paths


def test_app_without_frontend_dist_remains_api_only() -> None:
    client = TestClient(create_app())

    assert client.get("/api/health").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/").status_code == 404


@pytest.mark.parametrize(
    ("missing_path", "message"),
    [("index.html", "index.html"), ("assets", "assets/")],
)
def test_invalid_frontend_dist_fails_on_app_creation(
    tmp_path: Path, missing_path: str, message: str
) -> None:
    frontend_dist = tmp_path / "dist"
    frontend_dist.mkdir()
    if missing_path == "index.html":
        (frontend_dist / "assets").mkdir()
    else:
        (frontend_dist / "index.html").write_text("index")

    with pytest.raises(ValueError, match=message):
        create_app(frontend_dist=frontend_dist)
