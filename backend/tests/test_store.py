"""FR-04, FR-08 to FR-10, FR-18, FR-19; AC-05, AC-11, AC-22, AC-24 (storage parts)."""

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from app.case_assets import Case, load_case
from app.contracts import OutputInvalid
from app.database import connect
from app.issues import Issue
from app.main import MODEL_ALLOWLIST
from app.model_config import Allowlist, load_allowlist
from app.pipeline import ConfigurationInvalid, Settings
from app.snapshots import snapshot_trial
from app.store import (
    ActiveTrialExists,
    InvalidTransition,
    RecordConflict,
    Reply,
    ReviewerNotAllowed,
    StorageUnavailable,
    TrialNotFound,
    TrialStore,
    UnresolvedAttempt,
)
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_pipeline import ADVOCATES, ALL, DISTINCT, JUDGES, SAME, valid_reply


@pytest.fixture
def case(tmp_path: Path) -> Case:
    return load_case(tmp_path / "case", write_case(tmp_path / "case"))


@pytest.fixture
def store(database: Engine) -> TrialStore:
    return TrialStore(database)


@pytest.fixture
def reviewer(store: TrialStore) -> UUID:
    return store.add_reviewer("First reviewer")


@pytest.fixture
def start(store: TrialStore, case: Case) -> Callable[..., UUID]:
    def start_trial(reviewer: UUID, **changes: Any) -> UUID:
        options = {"mode": "seven_models", "assignments": DISTINCT, "allowlist": allowlist()}
        return store.start_trial(reviewer, case, **(options | changes))

    return start_trial


def allowlist() -> Allowlist:
    return load_allowlist(MODEL_ALLOWLIST)


def count(store: TrialStore, table: str) -> int:
    with store.engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def execute(store: TrialStore, sql: str) -> None:
    with store.engine.begin() as connection:
        connection.execute(text(sql))


def reply(role_id: str, **details: Any) -> Reply:
    return Reply(text=valid_reply(role_id), **details)


def succeed(store: TrialStore, trial: UUID, *roles: str) -> None:
    for role in roles:
        attempt = uuid4()
        store.begin_attempt(trial, role, attempt)
        store.record_success(attempt, reply(role))


def simultaneously(calls: list[Callable[[], Any]]) -> list[Any]:
    """Release every call at the same moment and return each result or exception."""
    barrier = Barrier(len(calls))

    def run(call: Callable[[], Any]) -> Any:
        barrier.wait()
        try:
            return call()
        except Exception as error:
            return error

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def break_writes(store: TrialStore, table: str, operation: str) -> None:
    """Make the database fail part-way through a transaction."""
    execute(
        store,
        "CREATE FUNCTION break_write() RETURNS trigger LANGUAGE plpgsql AS"
        " $$ BEGIN RAISE EXCEPTION 'injected failure'; END $$",
    )
    execute(
        store,
        f"CREATE TRIGGER zz_broken BEFORE {operation} ON {table}"
        " FOR EACH ROW EXECUTE FUNCTION break_write()",
    )


# Starting trials


def test_new_trial_is_queued_with_seven_pending_roles(store, reviewer, start) -> None:
    trial = store.get_trial(start(reviewer), reviewer)
    assert trial.status == "queued"
    assert trial.mode == "seven_models"
    assert trial.synthetic is True
    assert trial.allowlist_version == "synthetic-1"
    assert [role.role_id for role in trial.roles] == ALL
    assert {role.role_id: role.model for role in trial.roles} == DISTINCT
    assert {role.status for role in trial.roles} == {"pending"}
    assert trial.created_at.tzinfo is not None
    assert trial.started_at is None and trial.finished_at is None


def test_each_trial_gets_its_own_identifier(store, reviewer, start) -> None:
    first = start(reviewer)
    store.fail_trial(first, "cancelled")
    second = start(reviewer)
    assert first != second
    assert store.get_trial(first, reviewer).status == "failed"
    assert store.get_trial(second, reviewer).status == "queued"


def test_duplicate_start_names_the_active_trial(store, reviewer, start) -> None:
    trial = start(reviewer)
    with pytest.raises(ActiveTrialExists) as caught:
        start(reviewer)
    assert caught.value.trial_id == trial
    assert store.active_trial(reviewer) == trial
    assert count(store, "trials") == 1


def test_simultaneous_starts_create_exactly_one_trial(store, reviewer, start) -> None:
    results = simultaneously([lambda: start(reviewer)] * 8)
    created = [result for result in results if isinstance(result, UUID)]
    refused = [result for result in results if isinstance(result, ActiveTrialExists)]
    assert (len(created), len(refused)) == (1, 7)
    assert {error.trial_id for error in refused} == set(created)
    assert count(store, "trials") == 1
    assert count(store, "role_executions") == 7


def test_different_reviewers_can_each_have_an_active_trial(store, start) -> None:
    reviewers = [store.add_reviewer(f"Reviewer {n}") for n in range(4)]
    results = simultaneously([lambda r=r: start(r) for r in reviewers])
    assert len({result for result in results if isinstance(result, UUID)}) == 4


def test_invalid_configuration_stores_nothing(store, reviewer, start) -> None:
    with pytest.raises(ConfigurationInvalid):
        start(reviewer, assignments=SAME)
    assert count(store, "trials") == count(store, "snapshots") == 0


def test_unknown_or_revoked_reviewer_cannot_start(store, reviewer, start) -> None:
    with pytest.raises(ReviewerNotAllowed):
        start(uuid4())
    execute(store, "UPDATE reviewers SET revoked_at = now()")
    with pytest.raises(ReviewerNotAllowed):
        start(reviewer)
    assert count(store, "trials") == 0


def test_failure_while_starting_leaves_nothing_behind(store, reviewer, start) -> None:
    break_writes(store, "role_executions", "INSERT")
    with pytest.raises(Exception, match="injected failure"):
        start(reviewer)
    assert count(store, "trials") == count(store, "snapshots") == 0
    assert store.active_trial(reviewer) is None


# Ownership


def test_trials_belong_to_the_reviewer_across_restarts(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, "jon_snow")
    before = store.get_trial(trial, reviewer)
    url = store.engine.url.render_as_string(hide_password=False)
    store.engine.dispose()

    restarted = TrialStore(connect(url))
    assert restarted.get_trial(trial, reviewer) == before
    assert before.roles[0].output is not None
    assert restarted.active_trial(reviewer) == trial
    restarted.engine.dispose()


def test_other_reviewers_cannot_tell_that_a_trial_exists(store, reviewer, start) -> None:
    trial, other = start(reviewer), store.add_reviewer("Other")
    errors = []
    for wanted in (trial, uuid4()):
        with pytest.raises(TrialNotFound) as caught:
            store.get_trial(wanted, other)
        errors.append(str(caught.value))
    assert errors[0] == errors[1]
    assert store.active_trial(other) is None


# Snapshots


def test_history_is_unaffected_by_later_changes_to_the_case_and_models(
    store, reviewer, start, case, tmp_path
) -> None:
    first = start(reviewer)
    store.fail_trial(first, "cancelled")
    original = store.get_trial(first, reviewer)

    assets = synthetic_assets()
    assets["jon_snow"]["title"] = "Changed profile"
    changed = load_case(tmp_path / "new", write_case(tmp_path / "new", assets))
    data = json.loads(MODEL_ALLOWLIST.read_text()) | {"version": "synthetic-2"}
    second = store.start_trial(
        reviewer, changed, "seven_models", DISTINCT, Allowlist.model_validate(data)
    )

    assert store.get_trial(first, reviewer) == original
    assert store.get_snapshot(original.snapshot_hash) == snapshot_trial(case, Settings())
    latest = store.get_trial(second, reviewer)
    assert latest.snapshot_hash != original.snapshot_hash
    assert (original.allowlist_version, latest.allowlist_version) == ("synthetic-1", "synthetic-2")
    assert b"Changed profile" in store.get_snapshot(latest.snapshot_hash).content


def test_identical_snapshots_are_stored_once(store, start) -> None:
    for number in range(3):
        start(store.add_reviewer(f"Reviewer {number}"))
    assert count(store, "trials") == 3
    assert count(store, "snapshots") == 1


# Attempts and outputs


def test_attempt_is_saved_before_any_call_is_made(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    number = store.begin_attempt(
        trial, "jon_snow", attempt, estimated_cost_usd=Decimal("0.01"), reserved_cost_usd=Decimal(1)
    )
    role = store.get_trial(trial, reviewer).roles[0]
    assert number == 1
    assert role.status == "running"
    [saved] = role.attempts
    assert (saved.id, saved.status, saved.requested_model) == (attempt, "pending", role.model)
    assert saved.actual_cost_usd is None
    assert (saved.estimated_cost_usd, saved.reserved_cost_usd) == (Decimal("0.01"), Decimal(1))


def test_attempt_cannot_begin_outside_its_stage(store, reviewer, start) -> None:
    trial = start(reviewer)
    with pytest.raises(InvalidTransition):
        store.begin_attempt(trial, "jon_snow", uuid4())
    store.advance_trial(trial, "running_advocates")
    with pytest.raises(InvalidTransition):
        store.begin_attempt(trial, "judge_a", uuid4())
    assert count(store, "model_calls") == 0


def test_simultaneous_attempts_for_one_role_record_only_one(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    results = simultaneously(
        [lambda: store.begin_attempt(trial, "jon_snow", uuid4()) for _ in range(6)]
    )
    assert results.count(1) == 1
    assert sum(isinstance(result, UnresolvedAttempt) for result in results) == 5
    assert count(store, "model_calls") == 1


def test_success_keeps_the_original_reply_and_its_details(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    original = " " + valid_reply("jon_snow") + "\n"
    details = {
        "returned_model": "synthetic/model-1-build-7",
        "provider_request_id": "request-1",
        "input_tokens": 1200,
        "output_tokens": 340,
        "actual_cost_usd": Decimal("0.00012345"),
        "latency_ms": 2100,
    }
    store.record_success(attempt, Reply(text=original, **details))
    role = store.get_trial(trial, reviewer).roles[0]
    [saved] = role.attempts
    assert role.status == "succeeded"
    assert role.output.model_dump(mode="json") == json.loads(original)
    assert saved.status == "succeeded"
    assert saved.response_text == original
    assert {name: getattr(saved, name) for name in details} == details


def test_invalid_reply_cannot_be_saved_as_a_success(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    with pytest.raises(OutputInvalid):
        store.record_success(attempt, reply("judge_a"))
    assert store.get_trial(trial, reviewer).roles[0].status == "running"


def test_failed_role_can_be_retried_without_touching_the_others(store, reviewer, start) -> None:
    trial, first, second = start(reviewer), uuid4(), uuid4()
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, *ADVOCATES[1:])
    others = store.get_trial(trial, reviewer).roles[1:4]

    issue = Issue("closing", "too_long", "Must be 120 words or fewer; it has 130")
    store.begin_attempt(trial, "jon_snow", first)
    store.record_failure(first, "invalid_output", (issue,), Reply(text="not valid"))
    failed = store.get_trial(trial, reviewer).roles[0]
    assert (failed.status, failed.error_category, failed.output) == (
        "failed",
        "invalid_output",
        None,
    )
    assert store.begin_attempt(trial, "jon_snow", second) == 2
    store.record_success(second, reply("jon_snow"))

    record = store.get_trial(trial, reviewer)
    assert record.roles[1:4] == others
    assert [attempt.status for attempt in record.roles[0].attempts] == ["failed", "succeeded"]
    assert record.roles[0].attempts[0].response_text == "not valid"
    assert record.roles[0].attempts[0].validation_issues == (issue,)


def test_successful_role_cannot_be_run_again(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, "jon_snow")
    with pytest.raises(InvalidTransition):
        store.begin_attempt(trial, "jon_snow", uuid4())
    assert count(store, "model_calls") == 1


def test_uncertain_attempt_blocks_a_repeat_until_resolved(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    store.record_uncertain(attempt)
    role = store.get_trial(trial, reviewer).roles[0]
    assert (role.status, role.attempts[0].status) == ("uncertain", "uncertain")
    with pytest.raises(UnresolvedAttempt):
        store.begin_attempt(trial, "jon_snow", uuid4())
    assert count(store, "model_calls") == 1
    store.record_failure(attempt, "lost_response")
    assert store.begin_attempt(trial, "jon_snow", uuid4()) == 2


def test_partial_results_survive_a_failed_trial(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, *ADVOCATES[1:])
    store.begin_attempt(trial, "jon_snow", attempt)
    store.record_failure(attempt, "timeout")
    with pytest.raises(InvalidTransition):
        store.advance_trial(trial, "running_judges")
    store.fail_trial(trial, "role_failed")
    record = store.get_trial(trial, reviewer)
    assert (record.status, record.error_category) == ("failed", "role_failed")
    assert [role.output is not None for role in record.roles] == [False, *[True] * 3, *[False] * 3]


def test_completed_trial_keeps_three_separate_verdicts(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    succeed(store, trial, *ADVOCATES)
    store.advance_trial(trial, "running_judges")
    succeed(store, trial, *JUDGES[:2])
    with pytest.raises(InvalidTransition):
        store.advance_trial(trial, "completed")
    succeed(store, trial, JUDGES[2])
    store.advance_trial(trial, "completed")
    record = store.get_trial(trial, reviewer)
    assert record.status == "completed"
    assert [role.output.verdict for role in record.roles[4:]] == [
        "JUSTIFIED",
        "NOT JUSTIFIED",
        "JUSTIFIED",
    ]
    assert record.duration == record.finished_at - record.started_at
    assert store.active_trial(reviewer) is None


# Saving again after a failure


def test_failed_save_rolls_back_and_can_be_repeated_without_a_new_call(
    store, reviewer, start
) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    break_writes(store, "role_executions", "UPDATE")
    with pytest.raises(Exception, match="injected failure"):
        store.record_success(attempt, reply("jon_snow"))
    role = store.get_trial(trial, reviewer).roles[0]
    assert (role.status, role.attempts[0].status) == ("running", "pending")

    execute(store, "DROP TRIGGER zz_broken ON role_executions")
    store.record_success(attempt, reply("jon_snow"))
    assert store.get_trial(trial, reviewer).roles[0].status == "succeeded"
    assert count(store, "model_calls") == 1


def test_repeating_a_save_after_an_unclear_commit_changes_nothing(store, reviewer, start) -> None:
    trial, good, bad = start(reviewer), uuid4(), uuid4()
    store.advance_trial(trial, "running_advocates")
    assert store.begin_attempt(trial, "jon_snow", good) == 1
    assert store.begin_attempt(trial, "jon_snow", good) == 1
    store.record_success(good, reply("jon_snow"))
    store.begin_attempt(trial, "grey_worm", bad)
    store.record_failure(bad, "timeout")
    before = store.get_trial(trial, reviewer)
    store.record_success(good, reply("jon_snow"))
    store.record_failure(bad, "timeout")
    assert store.get_trial(trial, reviewer) == before


def test_a_different_result_for_the_same_attempt_is_refused(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    store.record_success(attempt, reply("jon_snow"))
    before = store.get_trial(trial, reviewer)
    with pytest.raises(RecordConflict):
        store.record_success(attempt, reply("grey_worm"))
    with pytest.raises(RecordConflict):
        store.record_failure(attempt, "timeout")
    with pytest.raises(RecordConflict):
        store.begin_attempt(trial, "grey_worm", attempt)
    assert store.get_trial(trial, reviewer) == before


def test_reply_with_a_null_character_can_still_be_saved(store, reviewer, start) -> None:
    trial, attempt = start(reviewer), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", attempt)
    for _ in range(2):
        store.record_failure(attempt, "invalid_output", reply=Reply(text="a\x00b"))
    [saved] = store.get_trial(trial, reviewer).roles[0].attempts
    assert saved.response_text == "a\ufffdb"


# Cost


def test_known_cost_is_kept_apart_from_missing_cost(store, reviewer, start) -> None:
    trial, first, second = start(reviewer), uuid4(), uuid4()
    store.advance_trial(trial, "running_advocates")
    store.begin_attempt(trial, "jon_snow", first)
    store.record_failure(
        first, "invalid_output", reply=Reply(text="x", actual_cost_usd=Decimal("0.002"))
    )
    store.begin_attempt(trial, "jon_snow", second)
    store.record_success(second, reply("jon_snow", actual_cost_usd=Decimal("0.003")))
    record = store.get_trial(trial, reviewer)
    assert (record.known_cost_usd, record.cost_is_complete) == (Decimal("0.005"), True)

    third = uuid4()
    store.begin_attempt(trial, "grey_worm", third, estimated_cost_usd=Decimal("0.5"))
    store.record_failure(third, "timeout")
    record = store.get_trial(trial, reviewer)
    assert (record.known_cost_usd, record.cost_is_complete) == (Decimal("0.005"), False)


# Unavailable storage


def test_unreachable_database_is_reported_without_credentials(case) -> None:
    store = TrialStore(connect("postgresql://user:canary-password@127.0.0.1:1/none"))
    with pytest.raises(StorageUnavailable) as caught:
        store.start_trial(uuid4(), case, "seven_models", DISTINCT, allowlist())
    assert "canary" not in str(caught.value)
