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


# Samples of retries, failures and reuse (FR-08, FR-11; AC-09, AC-10, AC-23)

ADVOCATES = [role.id for role in ROLES if role.kind == "advocate"]
JUDGES = [role.id for role in ROLES if role.kind == "judge"]


def sample(client: TestClient, scenario: str) -> dict[str, Any]:
    response = client.post("/api/sample-trials", json=SEVEN | {"scenario": scenario})
    assert response.status_code == 200
    assert response.json()["sample"] is True
    return response.json()["trial"]


@pytest.mark.parametrize(
    ("scenario", "status", "different"),
    [
        ("completed", "completed", {}),
        ("retried", "completed", {}),
        ("recovered", "completed_recovered", {"grey_worm": "recovered"}),
        (
            "in_progress",
            "running_advocates",
            {"tyrion_lannister": "running", "grey_worm": "running"}
            | dict.fromkeys(JUDGES, "pending"),
        ),
        (
            "advocate_failed",
            "failed",
            {"daenerys_targaryen": "failed"} | dict.fromkeys(JUDGES, "pending"),
        ),
        ("judge_failed", "failed", {"judge_c": "failed"}),
        (
            "outcome_unknown",
            "failed",
            {"jon_snow": "uncertain"} | dict.fromkeys(JUDGES, "pending"),
        ),
    ],
)
def test_each_scenario_shows_its_state(
    client: TestClient, scenario: str, status: str, different: dict[str, str]
) -> None:
    trial = sample(client, scenario)
    assert trial["status"] == status
    expected = {role.id: "succeeded" for role in ROLES} | different
    assert {role["role_id"]: role["status"] for role in trial["roles"]} == expected
    for role in trial["roles"]:
        assert (role["output"] is not None) == (role["status"] in {"succeeded", "recovered"})


def test_retry_samples_show_each_attempt(client: TestClient) -> None:
    roles = {role["role_id"]: role for role in sample(client, "retried")["roles"]}
    attempts = roles["tyrion_lannister"]["attempts"]
    assert [attempt["status"] for attempt in attempts] == ["failed", "succeeded"]
    assert attempts[0]["error"]["category"] == "invalid_output"
    assert attempts[0]["error"]["issues"]
    assert roles["judge_b"]["attempts"][0]["error"]["category"] == "model_error"
    assert len(roles["jon_snow"]["attempts"]) == 1


def test_reused_sample_names_its_source(client: TestClient) -> None:
    [reused] = [r for r in sample(client, "recovered")["roles"] if r["recovered_from"]]
    source = reused["recovered_from"]
    assert reused["role_id"] == "grey_worm"
    assert source["model"] == reused["model"]
    assert source["trial_id"] and source["attempt_id"] and source["completed_at"]
    assert [attempt["status"] for attempt in reused["attempts"]] == ["failed", "failed"]


def test_unknown_scenario_is_rejected(client: TestClient) -> None:
    response = client.post("/api/sample-trials", json=ONE | {"scenario": "real"})
    assert response.status_code == 422
