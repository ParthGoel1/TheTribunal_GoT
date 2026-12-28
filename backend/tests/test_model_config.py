"""FR-02, FR-03, AC-02, AC-03: which models may play the seven roles."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import MODEL_ALLOWLIST, create_app
from app.model_config import AllowlistInvalid, configuration_issues, load_allowlist

# The frontend runs the same cases, so the two validators cannot drift apart unnoticed.
SHARED = json.loads(
    (Path(__file__).parents[2] / "frontend/src/setup/configuration-cases.json").read_text()
)
CASES = [pytest.param(case, id=case["name"]) for case in SHARED["cases"]]


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize("case", CASES)
def test_shared_configuration_cases(case: dict[str, Any]) -> None:
    issues = configuration_issues(case["mode"], case["assignments"], SHARED["approved_models"])
    assert sorted([i.path, i.code] for i in issues) == sorted(case["issues"])
    assert all(issue.message for issue in issues)


def test_messages_do_not_repeat_submitted_names() -> None:
    issues = configuration_issues("seven_models", {"<script>": "<script>"}, ["a"])
    assert "<script>" not in repr(issues)


def test_shipped_allowlist_is_synthetic_and_offers_seven_models() -> None:
    allowlist = load_allowlist(MODEL_ALLOWLIST)
    assert allowlist.synthetic is True
    assert len({model.id for model in allowlist.models}) >= 7
    assert all(model.id.startswith("synthetic/") for model in allowlist.models)
    assert [model.id for model in allowlist.models] == SHARED["approved_models"]


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data["models"].append(data["models"][0]),
        lambda data: data.update(models=data["models"][:6]),
        lambda data: data["models"][0].update(id=" "),
        lambda data: data["models"][0].update(id="provider/real-model"),
        lambda data: data.update(extra=1),
        lambda data: data.pop("version"),
    ],
    ids=["repeated id", "six models", "blank id", "unlabeled real id", "extra field", "no version"],
)
def test_unsafe_allowlist_is_rejected(tmp_path: Path, change: Any) -> None:
    data = json.loads(MODEL_ALLOWLIST.read_text())
    change(data)
    path = tmp_path / "models.json"
    path.write_text(json.dumps(data))
    with pytest.raises(AllowlistInvalid):
        load_allowlist(path)


def test_models_endpoint_labels_synthetic_models(client: TestClient) -> None:
    response = client.get("/api/models")
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True
    assert body["version"] == "synthetic-2"
    # Prices and provider settings stay on the server.
    assert body["models"][0] == {
        "id": "synthetic/model-1",
        "label": "Synthetic model 1",
        "problem": None,
    }


@pytest.mark.parametrize("case", CASES)
def test_check_endpoint_applies_the_same_rules(client: TestClient, case: dict[str, Any]) -> None:
    body = {"mode": case["mode"], "assignments": case["assignments"]}
    response = client.post("/api/configuration-checks", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["valid"] is (not case["issues"])
    assert sorted([i["path"], i["code"]] for i in result["issues"]) == sorted(case["issues"])


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"mode": "three_models", "assignments": {}},
        {"mode": "single_model", "assignments": []},
        {"mode": "single_model", "assignments": {"jon_snow": 1}},
        {"mode": "single_model", "assignments": {}, "prompt": "x"},
        {"mode": "single_model", "assignments": {f"role-{n}": "m" for n in range(21)}},
        {"mode": "single_model", "assignments": {"jon_snow": "m" * 201}},
    ],
)
def test_check_endpoint_rejects_malformed_requests(client: TestClient, body: object) -> None:
    assert client.post("/api/configuration-checks", json=body).status_code == 422


def test_starting_a_trial_needs_a_session(client: TestClient) -> None:
    """The remaining rules for starting a trial are in test_trial_api.py."""
    assert client.post("/api/trials", json={}).status_code == 401
