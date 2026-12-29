"""FR-16, FR-10, FR-12, FR-19, NFR-02, NFR-07; AC-11, AC-16, AC-17, AC-27: the two
private downloads.

Real PostgreSQL; the models are fake or an in-memory stand-in for the provider.
"""

import json
import re
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from app.budget import set_budget
from app.journal import CallDetails
from app.roles import ROLES
from tests.clients import browser, sign_in
from tests.openrouter_replies import KEY
from tests.test_human_judgment import everything_else, judge
from tests.test_identity import paid_trial
from tests.test_live import LiveSite, ask
from tests.test_pipeline import DISTINCT, RecordingClient, lost_connection, provider_failure
from tests.test_store import reply
from tests.test_store_recovery import PAID_SETUP
from tests.test_trial_api import Gate, Site, _text, begin, error, finish

D = Decimal
EXPORTS = ("protocol", "ledger")


@pytest.fixture
def site(store, tmp_path) -> Site:
    return Site(store, tmp_path)


@pytest.fixture
def client(site, store, reviewer) -> Any:
    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


def export(client: Any, trial: object, name: str) -> dict[str, Any]:
    response = client.get(f"/api/trials/{trial}/{name}")
    assert response.status_code == 200, response.text
    content = response.json()
    assert all(isinstance(amount, str | None) for amount in amounts(content)), "exact amounts"
    return content


def amounts(content: Any) -> list[Any]:
    """Every value whose name says that it is an amount of money."""
    if isinstance(content, list):
        return [amount for part in content for amount in amounts(part)]
    if not isinstance(content, dict):
        return []
    own = [value for name, value in content.items() if name.endswith("_usd")]
    return own + amounts(list(content.values()))


def test_the_protocol_holds_every_original_result(client) -> None:
    trial = begin(client)
    shown = finish(client, trial)
    found = export(client, trial, "protocol")
    assert (found["schema_name"], found["schema_version"]) == ("tribunal.trial-protocol", "1.0")
    assert (found["trial"]["id"], found["trial"]["mode"]) == (trial, "seven_models")
    assert found["trial"]["status"] == "completed"
    assert found["trial"]["simulated"] is True
    assert found["trial"]["duration_ms"] == shown["duration_ms"]
    assert [role["role_id"] for role in found["participants"]] == [role.id for role in ROLES]
    assert {role["role_id"]: role["model"] for role in found["participants"]} == DISTINCT
    for role, original in zip(found["participants"], shown["roles"], strict=True):
        assert role["output"] == original["output"]
        assert role["recovered_from"] is None
    case = found["case"]
    assert (case["case_id"], case["title"]) == ("SYNTHETIC-1", "The missing kettle")
    assert case["snapshot_sha256"] == shown["snapshot_hash"]
    assert case["versions"] == shown["versions"]
    assert "verdict" not in found and "verdict" not in found["trial"], "nothing is combined"


@pytest.mark.parametrize("name", EXPORTS)
def test_downloads_have_a_sensible_name(client, name) -> None:
    trial = begin(client)
    finish(client, trial)
    response = client.get(f"/api/trials/{trial}/{name}")
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    pattern = rf'attachment; filename="tribunal-{name}-\d{{4}}-\d\d-\d\d-{trial[:8]}\.json"'
    assert re.fullmatch(pattern, response.headers["content-disposition"])


def test_exports_hold_nothing_private(client, site, store, reviewer) -> None:
    site.model = RecordingClient(judge_a=[lambda: _text("RAW REPLY"), None])
    trial = begin(client)
    finish(client, trial)
    judge(client, trial, reasoning="PRIVATE OPINION")
    with store.engine.connect() as connection:
        attempts = connection.exec_driver_sql("SELECT id FROM model_calls").scalars().all()
    token = client.cookies["__Host-tribunal_session"]
    secrets = ["RAW REPLY", "PRIVATE OPINION", "UNDECIDED", str(reviewer), "First reviewer", token]
    # The charge sheet, the profiles and the prompts all contain this.
    secrets += ["Synthetic", *map(str, attempts)]
    for name in EXPORTS:
        text = client.get(f"/api/trials/{trial}/{name}").text
        assert not [secret for secret in secrets if secret in text]
        assert "human judgment" in " ".join(json.loads(text)["not_included"])


def test_a_retry_and_an_unknown_outcome_are_both_in_the_ledger(client, site) -> None:
    site.model = RecordingClient(jon_snow=lost_connection, grey_worm=[lambda: _text("{}"), None])
    trial = begin(client)
    finish(client, trial)
    ledger = export(client, trial, "ledger")
    calls = {(call["role_id"], call["attempt_number"]): call for call in ledger["calls"]}
    assert len(calls) == 5
    lost = calls["jon_snow", 1]
    assert (lost["outcome"], lost["error_category"]) == ("uncertain", "outcome_unknown")
    assert lost["accepted"] is False
    rejected = calls["grey_worm", 1]
    assert (rejected["outcome"], rejected["error_category"]) == ("failed", "invalid_output")
    assert rejected["validation_issues"]
    assert calls["grey_worm", 2]["accepted"] is True
    assert ledger["totals"]["calls"] == {
        "recorded": 5,
        "not_sent": 0,
        "succeeded": 3,
        "failed": 1,
        "uncertain": 1,
        "retries": 1,
    }
    protocol = export(client, trial, "protocol")
    assert protocol["trial"]["status"] == "failed"
    assert protocol["participants"][0]["output"] is None
    assert protocol["participants"][4]["status"] == "pending"


def test_a_simulated_trial_has_no_costs_at_all(client) -> None:
    trial = begin(client)
    finish(client, trial)
    ledger = export(client, trial, "ledger")
    assert ledger["totals"]["cost"] is None
    assert [call["cost"] for call in ledger["calls"]] == [None] * 7


def test_a_reused_argument_names_its_origin(client, site) -> None:
    source = begin(client)
    finish(client, source)
    site.model = RecordingClient(grey_worm=provider_failure)
    trial = begin(client, recovery_allowed=True)
    assert finish(client, trial)["status"] == "completed_recovered"
    protocol = export(client, trial, "protocol")
    role = protocol["participants"][3]
    assert (role["status"], role["recovered_from"]["trial_id"]) == ("recovered", source)
    assert set(role["recovered_from"]) == {
        "trial_id",
        "attempt_number",
        "model",
        "returned_model",
        "completed_at",
    }
    [reused] = export(client, trial, "ledger")["reused_arguments"]
    assert (reused["role_id"], reused["recovered_from"]["trial_id"]) == ("grey_worm", source)


def test_a_running_trial_cannot_be_exported_yet(client, site) -> None:
    site.model = Gate()
    trial = begin(client)
    for name in EXPORTS:
        assert error(client.get(f"/api/trials/{trial}/{name}")) == (409, "trial_running")
    site.model.opened.set()
    finish(client, trial)


def test_another_reviewer_finds_nothing_to_export(client, store) -> None:
    trial = begin(client)
    finish(client, trial)
    other = browser(client.app)
    other.portal = client.portal
    sign_in(other, store, store.add_reviewer("Second reviewer"))
    for name in EXPORTS:
        private = other.get(f"/api/trials/{trial}/{name}")
        missing = other.get(f"/api/trials/{uuid4()}/{name}")
        assert error(private) == (404, "trial_not_found")
        assert private.json() == missing.json()


def test_exporting_calls_nobody_and_changes_nothing(client, site, store) -> None:
    trial = begin(client)
    finish(client, trial)
    before, asked = everything_else(store), len(site.model.requests)
    first = [export(client, trial, name) for name in EXPORTS]
    second = [export(client, trial, name) for name in EXPORTS]
    for one, other in zip(first, second, strict=True):
        assert one.pop("exported_at") <= other.pop("exported_at")
        assert one == other
    assert everything_else(store) == before
    assert len(site.model.requests) == asked


# Paid calls


def test_the_ledger_of_a_paid_trial_keeps_every_kind_of_cost_apart(
    store, reviewer, tmp_path
) -> None:
    set_budget(store.engine, D("3"), 5, "Private note")
    site = LiveSite(store, tmp_path)
    with site.running() as client:
        sign_in(client, store, reviewer)
        trial = ask(client).json()["trial_id"]
        shown = finish(client, trial)
        ledger = export(client, trial, "ledger")
        texts = [client.get(f"/api/trials/{trial}/{name}").text for name in EXPORTS]
    assert (ledger["schema_name"], ledger["schema_version"]) == ("tribunal.model-calls", "1.0")
    call = ledger["calls"][0]
    assert call["requested_model"] == call["returned_model"] == "paid/jon_snow"
    assert call["requested_provider"] == "test-provider"
    assert call["returned_provider"] == "Test Provider"
    assert call["tokens"] == {
        "input": 1200,
        "output": 300,
        "reasoning_included_in_output": 120,
    }
    assert D(call["cost"]["counted_usd"]) == D("0.002")
    assert D(call["cost"]["reported_during_trial_usd"]) == D("0.002")
    assert call["cost"]["status"] == "reported"
    assert D(call["cost"]["estimated_usd"]) < D(call["cost"]["reserved_usd"])
    totals = ledger["totals"]
    assert D(totals["cost"]["known_usd"]) == D(shown["cost"]["known_usd"]) == D("0.014")
    assert (totals["cost"]["complete"], totals["cost"]["calls_of_unknown_cost"]) == (True, 0)
    assert D(totals["cost"]["reserved_before_start_usd"]) == D(shown["cost"]["maximum_usd"])
    assert totals["tokens"]["output"] == {"known": 2100, "complete": True}, "reasoning only once"
    assert totals["tokens"]["reasoning_included_in_output"] == {"known": 840, "complete": True}
    assert len(site.provider.requests) == 7
    for text in texts:
        assert not [secret for secret in (KEY, "gen-1", "Private note") if secret in text]


def test_unknown_values_stay_unknown_and_are_never_zero(
    client, store, reviewer, start, budget
) -> None:
    trial = start(reviewer, **PAID_SETUP)
    store.advance_trial(trial, "running_advocates")
    known, silent = uuid4(), uuid4()
    store.begin_attempt(trial, "jon_snow", known, D("0.001"), D("0.002"))
    details = {"actual_cost_usd": D("0.01"), "input_tokens": 10, "output_tokens": 0}
    store.record_success(known, reply("jon_snow", **details))
    store.begin_attempt(trial, "grey_worm", silent, D("0.001"), D("0.002"))
    store.record_uncertain(silent, "timeout")
    store.fail_trial(trial, "role_failed")
    ledger = export(client, trial, "ledger")
    first, second = ledger["calls"]
    assert first["tokens"] == {"input": 10, "output": 0, "reasoning_included_in_output": None}
    assert second["tokens"] == dict.fromkeys(first["tokens"])
    assert (second["cost"]["counted_usd"], second["cost"]["status"]) == (None, "unknown")
    assert D(second["cost"]["reserved_usd"]) == D("0.002")
    totals = ledger["totals"]
    assert D(totals["cost"]["known_usd"]) == D("0.01")
    assert (totals["cost"]["complete"], totals["cost"]["calls_of_unknown_cost"]) == (False, 1)
    assert totals["tokens"]["input"] == {"known": 10, "complete": False}
    assert totals["tokens"]["reasoning_included_in_output"] == {"known": None, "complete": False}


def test_a_later_correction_stands_beside_the_first_record(client, store, reviewer, start) -> None:
    set_budget(store.engine, D(100), 100, "Test")
    trial = paid_trial(store, reviewer, start)
    attempt = store.get_trial(trial, reviewer).roles[0].accepted_attempt_id
    correction = CallDetails(actual_cost_usd=D("0.005"), provider_request_id="gen-secret")
    store.record_correction(uuid4(), attempt, correction)
    text = client.get(f"/api/trials/{trial}/ledger").text
    assert "gen-secret" not in text
    call = json.loads(text)["calls"][0]
    assert call["cost"]["reported_during_trial_usd"] is None
    assert (D(call["cost"]["counted_usd"]), call["cost"]["status"]) == (D("0.005"), "corrected")
    [later] = call["later_information"]
    assert later["source"] == "provider_record"
    assert D(later["reported_cost_usd"]) == D("0.005")


def test_a_call_that_was_never_sent_cost_nothing_and_lacks_nothing(
    client, store, reviewer, start, budget
) -> None:
    trial = start(reviewer, **PAID_SETUP)
    store.advance_trial(trial, "running_advocates")
    unsent = uuid4()
    store.begin_attempt(trial, "jon_snow", unsent, D("0.001"), D("0.002"))
    store.record_not_sent(unsent)
    store.fail_trial(trial, "deadline_passed")
    ledger = export(client, trial, "ledger")
    assert ledger["calls"][0]["cost"]["status"] == "not_sent"
    assert D(ledger["calls"][0]["cost"]["counted_usd"]) == 0
    assert ledger["totals"]["calls"]["not_sent"] == 1
    assert ledger["totals"]["cost"]["complete"] is True
    assert ledger["totals"]["tokens"]["input"] == {"known": 0, "complete": True}


def test_a_live_trial_can_be_exported_in_simulation_mode(client, store, reviewer, start) -> None:
    set_budget(store.engine, D(100), 100, "Test")
    trial = paid_trial(store, reviewer, start)
    assert export(client, trial, "protocol")["trial"]["identity"] == "verified"
