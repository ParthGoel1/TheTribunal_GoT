"""FR-02, FR-03, AC-02, AC-03: which models may play the seven roles."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.live import LIVE_MODELS
from app.main import MODEL_ALLOWLIST, create_app
from app.model_api import model_router
from app.model_config import (
    Allowlist,
    AllowlistInvalid,
    RegisteredModel,
    configuration_issues,
    load_allowlist,
)
from app.roles import ROLES
from tests.models import paid_list, paid_model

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
    issues = configuration_issues("seven_models", {"<script>": "<script>"}, {"a": "a"})
    assert "<script>" not in repr(issues)


def test_shipped_allowlist_is_synthetic_and_offers_seven_models() -> None:
    allowlist = load_allowlist(MODEL_ALLOWLIST)
    assert allowlist.synthetic is True
    assert len({model.id for model in allowlist.models}) >= 7
    assert all(model.id.startswith("synthetic/") for model in allowlist.models)
    assert allowlist.approved.items() <= SHARED["approved_models"].items()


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


# Which registered names stand for the same underlying model (R8A-03)


def listed(**changes: Any) -> Allowlist:
    """Seven models, with changes to the second one."""
    models = list(paid_list().models)
    models[1] = paid_model(models[1].id, **changes)
    return Allowlist(version="1", synthetic=False, models=tuple(models))


def test_a_model_without_a_reviewed_identity_is_unusable() -> None:
    assert paid_model(underlying_model=None).problem == "unidentified"
    assert paid_model(underlying_model=None, status="proposed").problem == "not_approved"
    found = listed(underlying_model=None)
    assert len(found.approved) == len(found.ids) == 6


@pytest.mark.parametrize("name", ["", " ", "a b", "Test/Model", "test/model:free", "/model"])
def test_an_underlying_model_has_one_spelling(name: str) -> None:
    with pytest.raises(ValueError):
        paid_model(underlying_model=name)


@pytest.mark.parametrize(
    "changes",
    [
        {"canonical_slug": "paid/jon_snow"},
        {"canonical_slug": "PAID/Jon_Snow"},
        {"canonical_slug": "paid/jon_snow:free"},
        {"aliases": ["paid/jon_snow"]},
        {"underlying_model": "paid/jon_snow", "aliases": ["paid/grey_worm"]},
    ],
    ids=["slug", "letter case", "variant", "alias", "someone else's alias"],
)
def test_one_name_cannot_stand_for_two_models(changes: dict[str, Any]) -> None:
    """Otherwise a list could declare aliases of one model to be different models."""
    with pytest.raises(ValueError, match="same name"):
        listed(**changes)


def test_two_models_with_one_canonical_slug_must_be_declared_as_one() -> None:
    models = [paid_model(f"paid/m{n}", canonical_slug="maker/model") for n in range(7)]
    with pytest.raises(ValueError, match="same name"):
        Allowlist(version="1", synthetic=False, models=tuple(models))


def test_a_variant_of_an_identifier_is_the_same_model() -> None:
    models = [*paid_list().models, None]
    models[-1] = paid_model("paid/jon_snow:nitro", underlying_model="paid/other")
    with pytest.raises(ValueError, match="same name"):
        Allowlist(version="1", synthetic=False, models=tuple(models))
    models[-1] = paid_model("paid/jon_snow:nitro", underlying_model="paid/jon_snow")
    found = Allowlist(version="1", synthetic=False, models=tuple(models))
    assert found.approved["paid/jon_snow:nitro"] == "paid/jon_snow"


def test_default_assignments_must_be_ones_a_trial_could_use() -> None:
    models = paid_list().models
    seven = {role.id: f"paid/{role.id}" for role in ROLES}
    one = dict.fromkeys(seven, "paid/judge_a")
    good = {"single_model": one, "seven_models": seven}
    assert Allowlist(version="1", synthetic=False, models=models).default_assignments is None
    listed = Allowlist(version="1", synthetic=False, models=models, default_assignments=good)
    assert listed.default_assignments == good
    for wrong in (
        {"single_model": seven, "seven_models": seven},
        {"single_model": one, "seven_models": one},
        {"single_model": one, "seven_models": seven | {"judge_a": "paid/unknown"}},
        {"single_model": one},
    ):
        with pytest.raises(ValueError, match="Default assignments"):
            Allowlist(version="1", synthetic=False, models=models, default_assignments=wrong)


def test_models_endpoint_passes_on_the_approved_assignments() -> None:
    allowlist = load_allowlist(LIVE_MODELS)
    app = FastAPI()
    app.include_router(model_router(allowlist))
    body = TestClient(app).get("/api/models").json()
    assert body["default_assignments"] == allowlist.default_assignments


def test_older_registry_entries_can_still_be_read() -> None:
    entry = paid_model().model_dump(mode="json")
    del entry["underlying_model"], entry["aliases"]
    assert RegisteredModel.model_validate(entry).underlying_model is None


def test_models_endpoint_labels_synthetic_models(client: TestClient) -> None:
    response = client.get("/api/models")
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True
    assert body["version"] == "synthetic-3"
    # Prices and provider settings stay on the server.
    assert body["models"][0] == {
        "id": "synthetic/model-1",
        "label": "Synthetic model 1",
        "underlying_model": "synthetic/model-1",
        "problem": None,
    }


@pytest.mark.parametrize("case", CASES)
def test_check_endpoint_applies_the_same_rules(case: dict[str, Any]) -> None:
    entry = json.loads(MODEL_ALLOWLIST.read_text())["models"][0]
    models = [
        RegisteredModel.model_validate(entry | {"id": name, "underlying_model": underlying})
        for name, underlying in SHARED["approved_models"].items()
    ]
    app = FastAPI()
    app.include_router(model_router(Allowlist(version="1", synthetic=True, models=models)))
    client = TestClient(app)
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
