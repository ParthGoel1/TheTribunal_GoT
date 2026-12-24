"""FR-17 (part), DEC-08: one origin serves the built frontend and the API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<title>Tribunal</title>")
    (site / "assets" / "app.js").write_text("console.log('app')")
    (tmp_path / "secret.txt").write_text("outside")
    return TestClient(create_app(static_dir=site))


@pytest.mark.parametrize("path", ["/", "/trials/123"])
def test_app_routes_serve_the_frontend(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert "<title>Tribunal</title>" in response.text


def test_built_assets_are_served(client: TestClient) -> None:
    response = client.get("/assets/app.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_health_is_not_shadowed_by_the_frontend(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"


@pytest.mark.parametrize("path", ["/api", "/api/unknown", "/assets/missing.js"])
def test_missing_api_routes_and_assets_are_404_not_html(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert "<title>" not in response.text


def test_files_outside_the_site_are_not_served(client: TestClient) -> None:
    assert "outside" not in client.get("/%2e%2e/secret.txt").text


def test_missing_build_fails_at_startup(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="index.html"):
        create_app(static_dir=tmp_path)
