"""FR-02, FR-05, FR-10, NFR-02, NFR-03; AC-03, AC-11, AC-17, AC-27: when real calls are possible.

The provider is an in-memory stand-in, so nothing is ever sent or bought.
"""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import pytest

from app import live, main
from app.budget import read_budget, set_budget
from app.costs import trial_cost
from app.journal import CallDetails
from app.live import LiveInference, LiveInferenceMisconfigured, load_live
from app.main import create_app
from app.pipeline import Settings
from tests.clients import browser, sign_in, url
from tests.models import paid_list, paid_model
from tests.openrouter_replies import KEY, Provider, answer, completion, failure
from tests.synthetic_case import write_case
from tests.test_pipeline import ALL, DISTINCT, valid_reply
from tests.test_store import count
from tests.test_trial_api import error, finish

PAID = paid_list()
OWN = {role: f"paid/{role}" for role in ALL}
D = Decimal


# Switching it on


@pytest.fixture
def registry(tmp_path: Path) -> Path:
    path = tmp_path / "live_models.json"
    path.write_text(PAID.model_dump_json())
    return path


ON = {
    "TRIBUNAL_LIVE_INFERENCE": "enabled",
    "OPENROUTER_API_KEY": KEY,
    "TRIBUNAL_DATABASE_URL": "postgresql://unused",
}


@pytest.mark.parametrize("switch", [None, "", "disabled", "false", "0"])
def test_a_key_alone_enables_nothing(registry, switch) -> None:
    settings = ON | {"TRIBUNAL_LIVE_INFERENCE": switch}
    assert load_live({k: v for k, v in settings.items() if v is not None}, registry) is None


@pytest.mark.parametrize("switch", ["true", "1", "yes", "Enabled "])
def test_an_unclear_switch_stops_the_app(registry, switch) -> None:
    with pytest.raises(LiveInferenceMisconfigured):
        load_live(ON | {"TRIBUNAL_LIVE_INFERENCE": switch}, registry)


@pytest.mark.parametrize("missing", ["OPENROUTER_API_KEY", "TRIBUNAL_DATABASE_URL"])
@pytest.mark.parametrize("value", [None, "", "  "])
def test_live_inference_needs_a_key_and_a_database(registry, missing, value) -> None:
    settings = {k: v for k, v in (ON | {missing: value}).items() if v is not None}
    with pytest.raises(LiveInferenceMisconfigured, match=missing):
        load_live(settings, registry)


def test_live_inference_needs_a_list_of_real_models(registry, tmp_path) -> None:
    with pytest.raises(LiveInferenceMisconfigured):
        load_live(ON, tmp_path / "missing.json")
    with pytest.raises(LiveInferenceMisconfigured):
        load_live(ON, main.MODEL_ALLOWLIST)  # Synthetic.
    registry.write_text(paid_list(status="proposed").model_dump_json())
    with pytest.raises(LiveInferenceMisconfigured):
        load_live(ON, registry)


def test_a_malformed_key_is_not_repeated(registry) -> None:
    with pytest.raises(LiveInferenceMisconfigured) as caught:
        load_live(ON | {"OPENROUTER_API_KEY": "sk-or bad key"}, registry)
    assert "bad key" not in str(caught.value)


def test_a_complete_configuration_is_accepted(registry) -> None:
    found = load_live(ON, registry)
    assert found is not None and found.allowlist == PAID
    assert KEY not in repr(found)


def test_no_real_models_are_registered_yet() -> None:
    """Approving them is a decision of its own, for a later turn."""
    assert not live.LIVE_MODELS.exists()
    with pytest.raises(LiveInferenceMisconfigured):
        load_live(ON)


# A signed-in reviewer with real models, up to the edge of the network


def respond(request: httpx2.Request) -> httpx2.Response:
    body = json.loads(request.content)
    model = body["model"]
    text = valid_reply(model.removeprefix("paid/"))
    return answer(body=completion(text, model=model, usage={"cost": 0.002}))


class LiveSite:
    def __init__(self, store, directory: Path) -> None:
        self.store = store
        self.assets = directory / "private"
        self.manifest = write_case(self.assets)
        self.provider = Provider(respond)

    @contextmanager
    def running(self, **options: Any) -> Iterator[Any]:
        client = self.provider.client(*PAID.models)
        settings = {
            "asset_dir": self.assets,
            "manifest_path": self.manifest,
            "database_url": url(self.store.engine),
            "live": LiveInference(PAID, client),
        }
        with browser(create_app(**(settings | options))) as page:
            yield page


@pytest.fixture
def site(store, tmp_path) -> LiveSite:
    return LiveSite(store, tmp_path)


@pytest.fixture
def client(site, store, reviewer) -> Iterator[Any]:
    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


def body(**changes: Any) -> dict[str, Any]:
    start = {"mode": "seven_models", "assignments": OWN, "request_id": str(uuid4())}
    return start | changes


def ask(client, **changes: Any) -> Any:
    return client.post("/api/trials", json=body(**changes))


def test_a_paid_trial_records_what_was_asked_answered_and_charged(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = ask(client).json()["trial_id"]
    result = finish(client, trial)
    assert (result["status"], result["simulated"]) == ("completed", False)
    assert len(site.provider.requests) == 7
    cost = result["cost"]
    assert (D(cost["known_usd"]), cost["complete"]) == (D("0.014"), True)
    assert D(cost["known_usd"]) < D(cost["maximum_usd"])
    assert D(0) < D(cost["estimated_usd"]) < D(cost["maximum_usd"])
    [attempt] = result["roles"][0]["attempts"]
    assert attempt["returned_model"] == "paid/jon_snow"
    assert attempt["provider_name"] == "Test Provider"
    assert attempt["provider_request_id"] == "gen-1"
    assert attempt["finish_reason"] == "stop"
    assert (attempt["output_tokens"], attempt["reasoning_tokens"]) == (300, 120)
    assert (D(attempt["cost"]["usd"]), attempt["cost"]["status"]) == (D("0.002"), "reported")
    assert D(attempt["cost"]["estimated_usd"]) < D(attempt["cost"]["maximum_usd"])
    assert attempt["requested_settings"]["max_output_tokens"] == 2000
    assert read_budget(store.engine).committed_usd == D("0.014")


def test_judges_are_asked_only_with_the_four_arguments(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    finish(client, ask(client).json()["trial_id"])
    models = [sent["model"] for sent in site.provider.bodies]
    assert {m.removeprefix("paid/") for m in models[4:]} == {"judge_a", "judge_b", "judge_c"}


def test_an_unknown_cost_is_shown_as_unknown(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    site.provider.respond = lambda request: (
        answer(401, failure(401)) if b"paid/jon_snow" in request.content else respond(request)
    )
    result = finish(client, ask(client).json()["trial_id"])
    assert (result["status"], result["error_category"]) == ("failed", "role_failed")
    assert len(site.provider.requests) == 4, "a wrong key is not tried twice"
    [attempt] = result["roles"][0]["attempts"]
    assert attempt["error"]["category"] == "authentication_failed"
    assert (attempt["cost"]["usd"], attempt["cost"]["status"]) == (None, "unknown")
    assert (D(result["cost"]["known_usd"]), result["cost"]["complete"]) == (D("0.006"), False)


def test_a_corrected_cost_is_shown_everywhere(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = ask(client).json()["trial_id"]
    finish(client, trial)
    with store.engine.connect() as connection:
        attempt = connection.exec_driver_sql(
            "SELECT id FROM model_calls WHERE role_id = 'jon_snow'"
        ).scalar_one()
    store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=D("0.005")))
    one = client.get(f"/api/trials/{trial}").json()
    [listed] = client.get("/api/trials").json()["trials"]
    assert D(one["cost"]["known_usd"]) == D(listed["cost"]["known_usd"]) == D("0.017")
    assert one["roles"][0]["attempts"][0]["cost"]["status"] == "corrected"


@pytest.mark.parametrize(
    ("limit", "daily", "expected"),
    [
        (None, 0, (409, "budget_refused")),
        ("0.0001", 5, (409, "budget_refused")),
        ("3", 0, (429, "trial_limit_reached")),
    ],
)
def test_a_refused_trial_sends_nothing_and_reveals_no_amounts(
    client, site, store, limit, daily, expected
) -> None:
    if limit is not None:
        set_budget(store.engine, D(limit), daily, "Private note")
    response = ask(client)
    assert error(response) == expected
    assert not re.search(r"\d", response.json()["detail"]["message"])
    assert "Private note" not in response.text
    assert site.provider.requests == []
    assert count(store, "trials") == 0


def test_an_unavailable_budget_refuses_paid_trials(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    with store.engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE inference_budgets RENAME TO gone")
    response = ask(client)
    assert response.status_code == 503
    assert site.provider.requests == []


@pytest.mark.parametrize("behavior", ["completed", "judge_failed"])
def test_simulation_controls_are_refused_for_real_models(client, site, store, behavior) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    assert error(ask(client, behavior=behavior)) == (422, "simulation_only")
    assert (count(store, "trials"), site.provider.requests) == (0, [])


def test_synthetic_and_unknown_models_are_refused(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    assert error(ask(client, assignments=DISTINCT)) == (422, "configuration_invalid")
    assert (count(store, "trials"), site.provider.requests) == (0, [])


ALIASES = {
    "another name": {"underlying_model": "paid/jon_snow"},
    "another provider": {
        "underlying_model": "paid/jon_snow",
        "provider": {"slug": "second", "name": "Second Provider"},
    },
    "a dated version": {"underlying_model": "paid/jon_snow", "canonical_slug": "paid/jon_snow-1"},
    "no reviewed identity": {"underlying_model": None},
}


@pytest.mark.parametrize("changes", ALIASES.values(), ids=ALIASES)
@pytest.mark.parametrize("path", ["/api/trials", "/api/trial-estimates"])
def test_version_2_needs_seven_underlying_models_whatever_the_browser_says(
    site, store, reviewer, path, changes
) -> None:
    """R8A-03, AC-03. The same names are still fine for Version 1, unless one has no identity."""
    set_budget(store.engine, D("3"), 5, "Test")
    models = (*PAID.models[:6], paid_model("paid/judge_c", **changes))
    registered = PAID.model_copy(update={"models": models})
    with site.running(live=LiveInference(registered, site.provider.client(*models))) as client:
        sign_in(client, store, reviewer)
        setup = body() if path == "/api/trials" else {"mode": "seven_models", "assignments": OWN}
        response = client.post(path, json=setup)
        assert error(response) == (422, "configuration_invalid")
        assert "assignments.judge_c" in {i["path"] for i in response.json()["detail"]["issues"]}
        assert (count(store, "trials"), site.provider.requests) == (0, [])
        for model in ("paid/jon_snow", "paid/judge_c"):
            one = {"mode": "single_model", "assignments": dict.fromkeys(ALL, model)}
            usable = model == "paid/jon_snow" or changes["underlying_model"]
            status = client.post("/api/trial-estimates", json=one).status_code
            assert status == (200 if usable else 422)


def test_simulated_samples_never_stand_beside_real_models(client, site) -> None:
    response = client.post("/api/sample-trials", json={"mode": "seven_models", "assignments": OWN})
    assert response.status_code in {404, 405}
    assert site.provider.requests == []


def test_reading_and_replaying_ask_nobody(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = ask(client).json()["trial_id"]
    finish(client, trial)
    for path in (f"/api/trials/{trial}", "/api/trials", "/api/models", "/api/health"):
        assert client.get(path).status_code == 200
    assert len(site.provider.requests) == 7


def test_the_key_appears_in_no_answer_or_record(client, site, store) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = ask(client).json()["trial_id"]
    finish(client, trial)
    pages = [client.get(p).text for p in (f"/api/trials/{trial}", "/api/models", "/api/storage")]
    with store.engine.connect() as connection:
        for table in ("trials", "model_calls", "snapshots", "role_executions"):
            rows = connection.exec_driver_sql(f"SELECT {table}::text FROM {table}")
            pages += [row[0] for row in rows]
    assert not [page for page in pages if KEY in page]


# Estimates


def estimate(client, **changes: Any) -> Any:
    setup = {"mode": "seven_models", "assignments": OWN} | changes
    return client.post("/api/trial-estimates", json=setup)


def test_an_estimate_matches_what_the_trial_then_reserves(client, site, store, case) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    found = estimate(client).json()
    expected = trial_cost(case, OWN, PAID.models, Settings())
    assert found == {
        "synthetic": False,
        "estimated_usd": str(expected.estimated),
        "maximum_usd": str(expected.maximum),
        "refusal": None,
    }
    assert (count(store, "trials"), site.provider.requests) == (0, [])


def test_an_estimate_foresees_a_refusal_without_details(client, store) -> None:
    assert estimate(client).json()["refusal"] == "budget_refused"
    set_budget(store.engine, D("3"), 0, "Test")
    assert estimate(client).json()["refusal"] == "trial_limit_reached"


def test_an_estimate_needs_a_valid_configuration(client) -> None:
    assert error(estimate(client, assignments={})) == (422, "configuration_invalid")


def test_a_simulated_estimate_says_so(site, store, reviewer) -> None:
    with site.running(live=None) as client:
        sign_in(client, store, reviewer)
        found = estimate(client, assignments=DISTINCT).json()
    assert (found["synthetic"], found["refusal"]) == (True, None)
    assert D(0) < D(found["estimated_usd"]) < D(found["maximum_usd"])
    assert site.provider.requests == []


def test_a_model_that_cannot_hold_the_prompt_is_explained(site, store, reviewer) -> None:
    small = LiveInference(paid_list(context_tokens=3000), site.provider.client(*PAID.models))
    with site.running(live=small) as client:
        sign_in(client, store, reviewer)
        response = estimate(client)
    assert error(response) == (422, "configuration_invalid")
    assert {i["code"] for i in response.json()["detail"]["issues"]} == {"context_too_small"}
