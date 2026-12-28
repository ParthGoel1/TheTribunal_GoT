"""AC-10 (part): sample results come from the real pipeline and are always labeled."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import MODEL_ALLOWLIST, create_app
from app.model_config import load_allowlist
from app.roles import ROLES
from app.sample_api import sample_router

MODELS = [f"synthetic/model-{number}" for number in range(1, 8)]
SEVEN = {
    "mode": "seven_models",
    "assignments": {role.id: model for role, model in zip(ROLES, MODELS, strict=True)},
}
ONE = {"mode": "single_model", "assignments": {role.id: MODELS[2] for role in ROLES}}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize("setup", [ONE, SEVEN], ids=["version 1", "version 2"])
def test_sample_is_complete_and_uses_the_chosen_models(client: TestClient, setup: Any) -> None:
    response = client.post("/api/sample-trials", json=setup)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["sample"] is True
    assert body["trial"]["status"] == "completed"
    assert body["trial"]["mode"] == setup["mode"]
    models = {role["role_id"]: role["model"] for role in body["trial"]["roles"]}
    assert models == setup["assignments"]


def test_every_sample_text_says_it_is_a_sample(client: TestClient) -> None:
    def texts(value: Any) -> list[str]:
        if isinstance(value, dict):
            return [text for key, item in value.items() if key != "verdict" for text in texts(item)]
        if isinstance(value, list):
            return [text for item in value for text in texts(item)]
        return [value]

    roles = client.post("/api/sample-trials", json=SEVEN).json()["trial"]["roles"]
    found = [text for role in roles for text in texts(role["output"])]
    assert len(found) > 40
    assert [text for text in found if not text.startswith("Sample ")] == []


def test_samples_do_not_need_or_use_the_real_case(client: TestClient) -> None:
    assert client.get("/api/case").status_code == 503
    assert client.post("/api/sample-trials", json=ONE).status_code == 200


def test_invalid_setup_is_rejected_with_reasons(client: TestClient) -> None:
    body = {"mode": "seven_models", "assignments": ONE["assignments"]}
    response = client.post("/api/sample-trials", json=body)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "configuration_invalid"
    assert len(detail["issues"]) == 7


def test_samples_are_unavailable_with_real_models(tmp_path: Path) -> None:
    data = json.loads(MODEL_ALLOWLIST.read_text().replace("synthetic/", "provider/"))
    path = tmp_path / "models.json"
    path.write_text(json.dumps(data | {"synthetic": False}))
    app = FastAPI()
    app.include_router(sample_router(load_allowlist(path)))
    assert TestClient(app).post("/api/sample-trials", json=ONE).status_code == 404
