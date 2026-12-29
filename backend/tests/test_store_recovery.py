"""FR-08 to FR-10, FR-14 (part), FR-19, NFR-03; AC-17, AC-18, AC-23, AC-24 (storage parts)."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.case_assets import load_case
from app.issues import Issue
from app.store import (
    ActiveTrialExists,
    InvalidTransition,
    PaidTrialActive,
    RecordConflict,
    Reply,
    StorageUnavailable,
    TrialAlreadyRunning,
    TrialStore,
    UnresolvedAttempt,
)
from tests.conftest import allowlist
from tests.models import paid_list
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_pipeline import ADVOCATES, ALL, DISTINCT, JUDGES, SAME, valid_reply
from tests.test_store import break_writes, count, reply, simultaneously, succeed

# Invented identifiers standing for paid models. No client for them exists.
PAID = paid_list()
PAID_SETUP = {"assignments": {role: f"paid/{role}" for role in ALL}, "allowlist": PAID}


def complete(store: TrialStore, trial: UUID) -> None:
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, *ADVOCATES)
    store.advance_trial(trial, "running_judges")
    succeed(store, trial, *JUDGES)
    store.advance_trial(trial, "completed")


def begin(store: TrialStore, trial: UUID, role: str = "jon_snow") -> UUID:
    attempt = uuid4()
    store.begin_attempt(trial, role, attempt)
    return attempt


def fail(store: TrialStore, trial: UUID, role: str = "jon_snow") -> None:
    store.record_failure(begin(store, trial, role), "model_error")


def role_of(store: TrialStore, trial: UUID, reviewer: UUID, role: str = "jon_snow") -> Any:
    return store.get_trial(trial, reviewer).roles[ALL.index(role)]


# Replies are saved before they are checked


def test_reply_is_saved_before_its_validation(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    received = reply("jon_snow", actual_cost_usd=Decimal("0.002"), latency_ms=5)
    store.record_reply(attempt, received)
    store.record_reply(attempt, received)
    role = role_of(store, trial, reviewer)
    assert (role.status, role.output, role.attempts[0].status) == ("running", None, "received")
    assert role.attempts[0].original_text == received.text
    ended = role.attempts[0].finished_at

    with pytest.raises(RecordConflict):
        store.record_reply(attempt, reply("grey_worm"))
    with pytest.raises(UnresolvedAttempt):
        begin(store, trial)
    store.record_success(attempt, received)
    store.record_reply(attempt, received)
    role = role_of(store, trial, reviewer)
    assert (role.status, role.attempts[0].status) == ("succeeded", "succeeded")
    assert role.attempts[0].finished_at == ended


@pytest.mark.parametrize("original", ["a\x00b", "a\ud800b", "\ud83d\ude00", "\x00", "é\ufffd\x00"])
def test_unstorable_replies_are_kept_exactly(store, reviewer, start, original) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    issue = Issue("doubt", "invalid_character", "Must not contain a null character")
    for _ in range(2):
        store.record_reply(attempt, Reply(text=original))
    for _ in range(2):
        store.record_failure(attempt, "invalid_output", (issue,), Reply(text=original))
    [saved] = role_of(store, trial, reviewer).attempts
    assert saved.original_text == original
    assert saved.response_text.encode()
    assert "\x00" not in saved.response_text
    assert saved.validation_issues == (issue,)


def test_ordinary_replies_are_not_stored_twice(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, "jon_snow")
    [saved] = role_of(store, trial, reviewer).attempts
    assert saved.response_original is None
    assert saved.original_text == saved.response_text == valid_reply("jon_snow")


def test_unusual_provider_details_do_not_lose_a_reply(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    details = {"returned_model": "m\x00", "provider_request_id": "\ud800id"}
    store.record_reply(attempt, reply("jon_snow", **details))
    store.record_success(attempt, reply("jon_snow", **details))
    [saved] = role_of(store, trial, reviewer).attempts
    assert (saved.returned_model, saved.provider_request_id) == ("m\ufffd", "\ufffdid")


def test_uncertain_attempt_records_why(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.record_uncertain(attempt, "timeout")
    store.record_uncertain(attempt, "timeout")
    [saved] = role_of(store, trial, reviewer).attempts
    assert (saved.status, saved.error_category) == ("uncertain", "timeout")


# Safe repeats and limits


def test_third_attempt_is_refused(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    fail(store, trial)
    with pytest.raises(InvalidTransition):
        begin(store, trial)
    assert count(store, "model_calls") == 2


def test_repeating_a_stage_change_is_harmless(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    before = store.get_trial(trial, reviewer)
    store.advance_trial(trial, "running_advocates")
    assert store.get_trial(trial, reviewer) == before
    store.fail_trial(trial, "role_failed")
    ended = store.get_trial(trial, reviewer)
    store.fail_trial(trial, "role_failed")
    assert store.get_trial(trial, reviewer) == ended
    with pytest.raises(RecordConflict):
        store.fail_trial(trial, "interrupted")


def test_attempt_that_already_ended_cannot_be_begun_again(store, reviewer, start) -> None:
    """The caller would otherwise send a call for an attempt that was reconciled meanwhile."""
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.record_uncertain(attempt)
    with pytest.raises(UnresolvedAttempt):
        store.begin_attempt(trial, "jon_snow", attempt)


# One active paid trial


def test_only_one_paid_trial_runs_across_all_reviewers(store, start, budget) -> None:
    reviewers = [store.add_reviewer(f"Reviewer {n}") for n in range(6)]
    results = simultaneously([lambda r=r: start(r, **PAID_SETUP) for r in reviewers])
    created = [result for result in results if isinstance(result, UUID)]
    refused = [result for result in results if isinstance(result, PaidTrialActive)]
    assert (len(created), len(refused)) == (1, 5)
    assert all(str(created[0]) not in f"{error} {vars(error)}" for error in refused)
    assert count(store, "trials") == 1

    store.fail_trial(created[0], "cancelled")
    start(reviewers[0], **PAID_SETUP)


def test_paid_limit_still_names_the_reviewers_own_trial(store, reviewer, start, budget) -> None:
    trial = start(reviewer, **PAID_SETUP)
    with pytest.raises(ActiveTrialExists) as caught:
        start(reviewer, **PAID_SETUP)
    assert caught.value.trial_id == trial
    start(store.add_reviewer("Another"))  # Synthetic trials don't use the paid slot.


# Reusing an earlier argument


@pytest.fixture
def earlier(store, reviewer, start) -> UUID:
    trial = start(reviewer)
    complete(store, trial)
    return trial


def test_recovery_records_the_original_execution(store, reviewer, start, earlier) -> None:
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    first = store.recover_argument(trial, "jon_snow")
    assert store.recover_argument(trial, "jon_snow") == first

    original = role_of(store, earlier, reviewer)
    role = role_of(store, trial, reviewer)
    assert first == role.output == original.output
    assert role.status == "recovered"
    assert role.accepted_attempt_id is None
    assert role.recovered_from.trial_id == earlier
    assert role.recovered_from.attempt_id == original.accepted_attempt_id
    assert role.recovered_from.model == original.model
    assert role.recovered_from.completed_at == original.attempts[0].finished_at
    assert [attempt.status for attempt in role.attempts] == ["failed"]
    assert original.recovered_from is None


def test_recovery_after_an_unknown_outcome_keeps_the_doubt(store, reviewer, start, earlier) -> None:
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    store.record_uncertain(begin(store, trial), "timeout")
    assert store.recover_argument(trial, "jon_snow") is not None
    role = role_of(store, trial, reviewer)
    assert (role.status, role.attempts[0].status) == ("recovered", "uncertain")
    assert store.get_trial(trial, reviewer).cost_is_complete is False


def test_recovery_uses_the_latest_eligible_trial(store, reviewer, start, earlier) -> None:
    latest = start(reviewer)
    complete(store, latest)
    unfinished = start(reviewer)
    store.advance_trial(unfinished, "running_advocates")
    succeed(store, unfinished, "jon_snow")
    store.fail_trial(unfinished, "role_failed")
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    store.recover_argument(trial, "jon_snow")
    assert role_of(store, trial, reviewer).recovered_from.trial_id == latest


def test_nothing_is_reused_without_the_reviewers_choice(store, reviewer, start, earlier) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    assert store.recover_argument(trial, "jon_snow") is None
    assert role_of(store, trial, reviewer).status == "failed"


@pytest.mark.parametrize("difference", ["profile", "model", "owner", "none exists"])
def test_incompatible_arguments_are_not_reused(
    store, reviewer, start, difference, tmp_path: Path
) -> None:
    if difference != "none exists":
        complete(store, start(reviewer))
    owner, options = reviewer, {}
    if difference == "owner":
        owner = store.add_reviewer("Another")
    if difference == "model":
        options = {"mode": "single_model", "assignments": dict.fromkeys(SAME, DISTINCT["judge_c"])}
    if difference == "profile":
        assets = synthetic_assets()
        assets["jon_snow"]["title"] = "Changed profile"
        changed = load_case(tmp_path / "new", write_case(tmp_path / "new", assets))
        trial = store.start_trial(
            owner, changed, "seven_models", DISTINCT, allowlist(), recovery_allowed=True
        )
    else:
        trial = start(owner, recovery_allowed=True, **options)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    assert store.recover_argument(trial, "jon_snow") is None


def test_judgments_are_never_reused(store, reviewer, start, earlier) -> None:
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, *ADVOCATES)
    store.advance_trial(trial, "running_judges")
    fail(store, trial, "judge_a")
    with pytest.raises(InvalidTransition):
        store.recover_argument(trial, "judge_a")


def test_recovered_trials_are_left_out_of_comparisons_by_default(
    store, reviewer, start, earlier
) -> None:
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    store.recover_argument(trial, "jon_snow")
    succeed(store, trial, *ADVOCATES[1:])
    store.advance_trial(trial, "running_judges")
    succeed(store, trial, *JUDGES)
    store.advance_trial(trial, "completed_recovered")
    assert store.comparable_trials(reviewer, simulated=True) == (earlier,)
    assert store.comparable_trials(reviewer, include_recovered=True, simulated=True) == (
        trial,
        earlier,
    )
    assert store.comparable_trials(store.add_reviewer("Another")) == ()


# Interrupted trials


def test_claimed_trial_cannot_be_claimed_or_reconciled_by_anyone_else(
    store, reviewer, start
) -> None:
    trial = start(reviewer)
    other = TrialStore(store.engine)  # Stands for another process.
    with store.claim(trial):
        store.advance_trial(trial, "running_advocates")
        begin(store, trial)
        with pytest.raises(TrialAlreadyRunning), other.claim(trial):
            pass
        assert other.reconcile_trial(trial, calls_are_over=True) is None
        assert store.reconcile_trial(trial, calls_are_over=True) is None
        assert store.get_trial(trial, reviewer).status == "running_advocates"
    assert other.reconcile_trial(trial, calls_are_over=True) == "failed"


def test_same_process_keeps_its_trial_when_the_database_drops_the_claim(
    store, reviewer, start
) -> None:
    trial = start(reviewer)
    with store.claim(trial):
        store.advance_trial(trial, "running_advocates")
        disconnect_everyone(store)
        assert store.reconcile_trial(trial, calls_are_over=True) is None


def disconnect_everyone(store: TrialStore) -> None:
    """Return only when the other sessions have ended. Until then they still hold their claims."""
    with store.engine.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity"
                " WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        )


def age(store: TrialStore, seconds: float) -> None:
    """Move every trial into the past. Only a superuser can switch the protecting triggers off."""
    with store.engine.begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        for table, columns in (
            ("trials", ("created_at", "started_at", "finished_at")),
            ("role_executions", ("started_at", "finished_at")),
            ("model_calls", ("created_at", "finished_at")),
        ):
            changes = ", ".join(f"{name} = {name} - make_interval(secs => :s)" for name in columns)
            connection.execute(text(f"UPDATE {table} SET {changes}"), {"s": seconds})


def test_reconciliation_tells_the_kinds_of_call_apart(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, "jon_snow")
    fail(store, trial, "tyrion_lannister")
    begin(store, trial, "daenerys_targaryen")
    saved = store.get_trial(trial, reviewer).roles[0]

    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    record = store.get_trial(trial, reviewer)
    assert (record.status, record.error_category) == ("failed", "interrupted")
    assert [role.status for role in record.roles] == [
        "succeeded",
        "failed",
        "uncertain",
        *["pending"] * 4,
    ]
    assert record.roles[0] == saved
    assert record.roles[2].attempts[0].error_category == "interrupted"
    assert record.duration is None  # When it really stopped is not known.
    assert count(store, "model_calls") == 3
    assert store.reconcile_trial(trial, calls_are_over=True) is None
    start(reviewer)


@pytest.mark.parametrize("valid", [True, False])
def test_saved_reply_is_checked_during_reconciliation(store, reviewer, start, valid) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.record_reply(attempt, reply("jon_snow") if valid else Reply(text="not\x00valid"))
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    role = role_of(store, trial, reviewer)
    [saved] = role.attempts
    assert role.status == saved.status == ("succeeded" if valid else "failed")
    assert (role.output is not None) == valid
    assert bool(saved.validation_issues) != valid


@pytest.mark.parametrize("recovered", [False, True])
def test_trial_with_every_result_saved_is_completed(store, reviewer, start, recovered) -> None:
    complete(store, start(reviewer))
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    if recovered:
        fail(store, trial)
        store.recover_argument(trial, "jon_snow")
    succeed(store, trial, *ADVOCATES[recovered:])
    store.advance_trial(trial, "running_judges")
    succeed(store, trial, *JUDGES)
    expected = "completed_recovered" if recovered else "completed"
    assert store.reconcile_trial(trial, calls_are_over=True) == expected
    record = store.get_trial(trial, reviewer)
    assert record.status == expected
    assert record.finished_at == max(role.finished_at for role in record.roles)


def test_failure_during_reconciliation_changes_nothing(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    begin(store, trial)
    before = store.get_trial(trial, reviewer)
    break_writes(store, "trials", "UPDATE")
    with pytest.raises(Exception, match="injected failure"):
        store.reconcile_trial(trial, calls_are_over=True)
    assert store.get_trial(trial, reviewer) == before


def test_simultaneous_reconciliations_agree(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    begin(store, trial)
    stores = [TrialStore(store.engine) for _ in range(5)]
    results = simultaneously(
        [lambda s=s: s.reconcile_trial(trial, calls_are_over=True) for s in stores]
    )
    assert sorted(results, key=str) == [None] * 4 + ["failed"]


def test_new_queued_trials_are_left_for_their_runner(store, reviewer, start) -> None:
    trial = start(reviewer)
    assert store.interrupted_trials() == ()
    assert store.interrupted_trials(queued_for=timedelta(0)) == (trial,)
    store.advance_trial(trial, "running_advocates")
    assert store.interrupted_trials() == (trial,)
    store.reconcile_trial(trial, calls_are_over=True)
    assert store.interrupted_trials() == ()


# Lost connections


def test_lost_connection_is_reported_as_unavailable_storage(store, reviewer) -> None:
    with pytest.raises(StorageUnavailable), store._transaction() as connection:
        disconnect_everyone(store)
        connection.execute(text("SELECT 1"))
    assert store.active_trial(reviewer) is None


def test_deadlock_is_reported_as_something_to_repeat(store) -> None:
    with pytest.raises(StorageUnavailable):
        execute_in(store, "DO $$ BEGIN RAISE EXCEPTION 'x' USING ERRCODE = '40P01'; END $$")


def execute_in(store: TrialStore, sql: str) -> None:
    with store._transaction() as connection:
        connection.execute(text(sql))
