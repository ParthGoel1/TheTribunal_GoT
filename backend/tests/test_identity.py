"""FR-10, FR-14; AC-10, AC-12, AC-14, AC-23: which model and provider are known to have answered.

Real PostgreSQL. The provider is an in-memory stand-in (R8A-02).
"""

import json
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.journal import CallDetails
from app.model_config import check_identity
from tests.models import paid_model
from tests.openrouter_replies import answer, completion, failure
from tests.test_live import PAID, D, LiveSite, ask
from tests.test_pipeline import ADVOCATES, ALL, JUDGES, valid_reply
from tests.test_store import execute, reply
from tests.test_store_recovery import PAID_SETUP, complete
from tests.test_trial_api import finish

pytestmark = pytest.mark.usefixtures("budget")
MISSING = ({}, {"model": None}, {"provider": None}, {"model": None, "provider": None})


def respond_with(changes: dict[str, dict[str, Any]]) -> Any:
    """Complete answers, changed for the given roles. None leaves a field out."""

    def respond(request: Any) -> Any:
        model = json.loads(request.content)["model"]
        role = model.removeprefix("paid/")
        body = completion(valid_reply(role), model=model) | changes.get(role, {})
        return answer(body={name: value for name, value in body.items() if value is not None})

    return respond


@pytest.fixture
def site(store, tmp_path) -> LiveSite:
    return LiveSite(store, tmp_path)


@pytest.fixture
def client(site, store, reviewer) -> Any:
    from tests.clients import sign_in

    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


def run(client: Any, site: LiveSite, changes: dict[str, dict[str, Any]], **options: Any) -> Any:
    site.provider.respond = respond_with(changes)
    return finish(client, ask(client, **options).json()["trial_id"])


# The rule itself


@pytest.mark.parametrize(
    ("model", "provider", "expected"),
    [
        ("test/model", "Test Provider", "verified"),
        ("test/model-1", "test-provider", "verified"),
        ("test/alias", "TEST PROVIDER", "verified"),
        (None, "Test Provider", "unverified"),
        ("test/model", None, "unverified"),
        (None, None, "unverified"),
        ("test/other", "Test Provider", "conflicting"),
        ("test/model:free", None, "conflicting"),
        (None, "Someone Else", "conflicting"),
    ],
)
def test_identity_is_verified_only_if_both_names_match(model, provider, expected) -> None:
    registered = paid_model(canonical_slug="test/model-1", aliases=["test/alias"])
    assert check_identity(registered, model, provider) == expected


def test_nothing_is_verified_without_a_reviewed_entry() -> None:
    assert check_identity(None, "test/model", "Test Provider") == "unverified"
    unreviewed = paid_model(underlying_model=None)
    assert check_identity(unreviewed, "test/model", "Test Provider") == "unverified"


# Whole trials


@pytest.mark.parametrize("missing", MISSING, ids=["both named", "no model", "no provider", "none"])
@pytest.mark.parametrize("roles", [["jon_snow"], ["judge_c"], ALL], ids=["one", "judge", "all"])
def test_an_unnamed_answer_is_used_but_its_trial_is_not_a_verified_experiment(
    client, site, store, reviewer, missing, roles
) -> None:
    result = run(client, site, dict.fromkeys(roles, missing))
    assert result["status"] == "completed"
    assert len(site.provider.requests) == 7
    expected = "unverified" if missing else "verified"
    assert result["identity"] == expected
    for role in result["roles"]:
        named = role["role_id"] not in roles or not missing
        assert role["identity"] == ("verified" if named else "unverified")
        [attempt] = role["attempts"]
        for field, sent in (("returned_model", "model"), ("provider_name", "provider")):
            assert (attempt[field] is None) == (not named and sent in missing)
        assert attempt["provider_request_id"] == "gen-1"
    trial = UUID(result["id"])
    assert store.comparable_trials(reviewer) == (() if missing else (trial,))
    # Reading it again asks nobody and says the same.
    assert client.get(f"/api/trials/{trial}").json() == result
    assert len(site.provider.requests) == 7


@pytest.mark.parametrize("value", ["", "  ", 123, ["paid/jon_snow"], {"id": "x"}, "x" * 501, False])
@pytest.mark.parametrize("field", ["model", "provider"])
def test_an_unusable_name_is_unverified_and_not_guessed(
    client, site, store, reviewer, field, value
) -> None:
    result = run(client, site, {"jon_snow": {field: value}})
    assert (result["status"], result["identity"]) == ("completed", "unverified")
    assert result["roles"][0]["identity"] == "unverified"
    assert store.comparable_trials(reviewer) == ()


@pytest.mark.parametrize("changes", [{"model": "paid/grey_worm"}, {"provider": "Someone Else"}])
def test_a_named_substitute_is_never_a_result(client, site, store, reviewer, changes) -> None:
    result = run(client, site, {"jon_snow": changes})
    assert (result["status"], result["identity"]) == ("failed", None)
    assert (result["roles"][0]["output"], result["roles"][0]["identity"]) == (None, None)
    assert store.comparable_trials(reviewer) == ()


def test_a_failed_attempt_does_not_change_who_gave_the_accepted_answer(
    client, site, store, reviewer
) -> None:
    normal, refused = respond_with({}), []

    def respond(request: Any) -> Any:
        if b"paid/jon_snow" in request.content and not refused:
            refused.append(True)
            return answer(429, failure(429), retry_after="0")
        return normal(request)

    site.provider.respond = respond
    result = finish(client, ask(client).json()["trial_id"])
    assert len(result["roles"][0]["attempts"]) == 2
    assert result["identity"] == "verified"
    assert store.comparable_trials(reviewer) == (UUID(result["id"]),)


def test_simulated_trials_are_never_listed_with_verified_ones(store, reviewer, start) -> None:
    simulated = start(reviewer)
    complete(store, simulated)
    assert store.get_trial(simulated, reviewer).identity == "simulated"
    assert {role.identity for role in store.get_trial(simulated, reviewer).roles} == {"simulated"}
    assert store.comparable_trials(reviewer) == ()
    assert store.comparable_trials(reviewer, simulated=True) == (simulated,)
    real = paid_trial(store, reviewer, start)
    assert store.comparable_trials(reviewer) == (real,)
    assert store.comparable_trials(reviewer, simulated=True) == (simulated,)


# Stored trials: later information, reuse and older records


def answered(store, trial: UUID, role: str, **changes: Any) -> UUID:
    attempt = uuid4()
    store.begin_attempt(trial, role, attempt, D("0.001"), D("0.002"))
    names = {"returned_model": f"paid/{role}", "provider_name": "Test Provider"} | changes
    store.record_success(attempt, reply(role, **names))
    return attempt


def paid_trial(store, reviewer, start, unnamed: tuple[str, ...] = (), **options: Any) -> UUID:
    trial = start(reviewer, **PAID_SETUP | options)
    for stage, roles in (("running_advocates", ADVOCATES), ("running_judges", JUDGES)):
        store.advance_trial(trial, stage)
        for role in roles:
            answered(store, trial, role, **({"provider_name": None} if role in unnamed else {}))
    store.advance_trial(trial, "completed")
    return trial


def test_later_information_can_only_take_a_verified_identity_away(store, reviewer, start) -> None:
    trial = paid_trial(store, reviewer, start)
    attempt = store.get_trial(trial, reviewer).roles[0].accepted_attempt_id
    store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=D("0.005")))
    store.record_correction(uuid4(), attempt, CallDetails(returned_model="paid/jon_snow"))
    assert store.comparable_trials(reviewer) == (trial,)

    store.record_correction(uuid4(), attempt, CallDetails(provider_name="Someone Else"))
    record = store.get_trial(trial, reviewer)
    assert (record.roles[0].identity, record.identity) == ("conflicting", "unverified")
    assert record.roles[0].attempts[0].provider_name == "Test Provider"
    assert store.comparable_trials(reviewer) == ()


def test_a_name_added_later_does_not_verify_an_answer(store, reviewer, start) -> None:
    trial = paid_trial(store, reviewer, start, unnamed=("jon_snow",))
    attempt = store.get_trial(trial, reviewer).roles[0].accepted_attempt_id
    store.record_correction(uuid4(), attempt, CallDetails(provider_name="Test Provider"))
    assert store.get_trial(trial, reviewer).roles[0].identity == "unverified"
    assert store.comparable_trials(reviewer) == ()


@pytest.mark.parametrize("unnamed", [(), ("jon_snow",)], ids=["verified", "unverified"])
def test_a_reused_argument_brings_its_own_identity(store, reviewer, start, unnamed) -> None:
    earlier = paid_trial(store, reviewer, start, unnamed)
    trial = start(reviewer, **PAID_SETUP, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    lost = uuid4()
    store.begin_attempt(trial, "jon_snow", lost, D("0.001"), D("0.002"))
    store.record_uncertain(lost, "timeout")
    assert store.recover_argument(trial, "jon_snow") is not None
    for role in ADVOCATES[1:]:
        answered(store, trial, role)
    store.advance_trial(trial, "running_judges")
    for role in JUDGES:
        answered(store, trial, role)
    store.advance_trial(trial, "completed_recovered")
    record = store.get_trial(trial, reviewer)
    expected = "unverified" if unnamed else "verified"
    assert (record.roles[0].identity, record.identity) == (expected, expected)
    assert trial not in store.comparable_trials(reviewer)
    asked_for = store.comparable_trials(reviewer, include_recovered=True)
    assert asked_for == (() if unnamed else (trial, earlier))


def test_an_argument_that_turned_out_to_be_a_substitute_is_not_reused(
    store, reviewer, start
) -> None:
    earlier = paid_trial(store, reviewer, start)
    attempt = store.get_trial(earlier, reviewer).roles[0].accepted_attempt_id
    store.record_correction(uuid4(), attempt, CallDetails(returned_model="paid/other"))
    trial = start(reviewer, **PAID_SETUP, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    lost = uuid4()
    store.begin_attempt(trial, "jon_snow", lost, D("0.001"), D("0.002"))
    store.record_uncertain(lost, "timeout")
    assert store.recover_argument(trial, "jon_snow") is None


def test_an_older_cut_off_result_is_neither_reused_nor_compared(store, reviewer, start) -> None:
    """R8A-09: it was accepted under an earlier rule. The record itself stays as it is."""
    earlier = start(reviewer)
    complete(store, earlier)
    before = store.get_trial(earlier, reviewer).roles[0].output
    execute(store, "ALTER TABLE model_calls DISABLE TRIGGER USER")
    execute(store, "UPDATE model_calls SET finish_reason = 'length' WHERE role_id = 'jon_snow'")
    execute(store, "ALTER TABLE model_calls ENABLE TRIGGER USER")
    assert store.comparable_trials(reviewer, simulated=True) == ()
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    lost = uuid4()
    store.begin_attempt(trial, "jon_snow", lost)
    store.record_uncertain(lost, "timeout")
    assert store.recover_argument(trial, "jon_snow") is None
    assert store.get_trial(earlier, reviewer).roles[0].output == before


def test_a_trial_from_before_identities_were_reviewed_stays_unverified(
    store, reviewer, start
) -> None:
    older = PAID.model_dump(mode="json")
    for model in older["models"]:
        del model["underlying_model"], model["aliases"]
    trial = paid_trial(store, reviewer, start)
    execute(store, "ALTER TABLE trials DISABLE TRIGGER USER")
    models = json.dumps({model["id"]: model for model in older["models"]}).replace(":", "\\:")
    execute(
        store,
        "UPDATE trials SET model_configuration ="
        f" jsonb_set(model_configuration, '{{models}}', '{models}')",
    )
    execute(store, "ALTER TABLE trials ENABLE TRIGGER USER")
    assert store.get_trial(trial, reviewer).identity == "unverified"
    assert store.comparable_trials(reviewer) == ()


def test_an_unfinished_trial_has_no_identity_yet(store, reviewer, start) -> None:
    trial = start(reviewer, **PAID_SETUP)
    store.advance_trial(trial, "running_advocates")
    answered(store, trial, "jon_snow")
    record = store.get_trial(trial, reviewer)
    assert (record.identity, record.roles[0].identity) == (None, "verified")
    assert record.roles[1].identity is None
