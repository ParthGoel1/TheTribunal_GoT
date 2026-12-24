"""FR-17 (part), NFR-02: service health without external dependencies."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_health_reports_service_status(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "tribunal"}


def test_health_is_not_cached(client: TestClient) -> None:
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_health_needs_no_configuration_and_leaks_none(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "canary-value")

    response = client.get("/api/health")

    assert response.status_code == 200
    assert "canary-value" not in response.text
