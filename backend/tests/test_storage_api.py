"""NFR-01, NFR-02: storage problems are reported plainly and never break the rest of the app."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app
from app.roles import ROLES

UNREACHABLE = "postgresql://user:canary-password@127.0.0.1:1/none"
SAMPLE = {
    "mode": "single_model",
    "assignments": {role.id: "synthetic/model-1" for role in ROLES},
}


def url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def status(database_url: str | None) -> str:
    response = TestClient(create_app(database_url=database_url)).get("/api/storage")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()["status"]


def test_storage_is_ready_after_migration(database: Engine) -> None:
    assert status(url(database)) == "ready"


def test_unmigrated_database_is_not_called_ready(empty_database: Engine) -> None:
    assert status(url(empty_database)) == "needs_migration"


def test_missing_database_is_reported() -> None:
    assert status(None) == "not_configured"


def test_unreachable_database_is_reported() -> None:
    assert status(UNREACHABLE) == "unavailable"


@pytest.mark.parametrize("database_url", [None, UNREACHABLE])
def test_samples_health_and_models_work_without_a_database(
    database_url: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    client = TestClient(create_app(database_url=database_url))
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/models").status_code == 200
    sample = client.post("/api/sample-trials", json=SAMPLE).json()
    assert (sample["sample"], sample["trial"]["status"]) == (True, "completed")
    assert "canary" not in client.get("/api/storage").text + caplog.text


def test_sample_trials_are_never_stored(database: Engine) -> None:
    client = TestClient(create_app(database_url=url(database)))
    assert client.post("/api/sample-trials", json=SAMPLE).status_code == 200
    with database.connect() as connection:
        for table in ("trials", "snapshots", "model_calls"):
            assert connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0
