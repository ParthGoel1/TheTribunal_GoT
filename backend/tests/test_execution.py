"""FR-04 to FR-10, FR-19, NFR-01; AC-05, AC-09, AC-11, AC-18, AC-23, AC-24: stored trials.

Real PostgreSQL with a fake model. Storage faults are injected around the real store.
"""

import asyncio
from collections.abc import Callable
from functools import wraps
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine

from app.case_assets import Case, load_case
from app.execution import run_stored_trial
from app.pipeline import ModelRequest, Reply, Settings
from app.store import (
    InvalidTransition,
    StorageUnavailable,
    TrialAlreadyRunning,
    TrialRecord,
    TrialStore,
)
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_pipeline import (
    ADVOCATES,
    ALL,
    JUDGES,
    QUICK,
    RecordingClient,
    hang,
    lost_connection,
    malformed,
    provider_failure,
    valid_reply,
)
from tests.test_store import break_writes, count, execute
from tests.test_store_recovery import complete, disconnect_everyone

NO_DELAYS = (0, 0, 0)


class FlakyStore(TrialStore):
    """The real store, with one method failing a set number of times.

    With `after_commit`, the change is saved and only the confirmation is lost.
    """

    def __init__(self, engine: Engine, method: str, times: int, after_commit: bool = False):
        super().__init__(engine)
        self.left = times
        original = getattr(self, method)

        @wraps(original)
        def unreliable(*args: Any, **options: Any) -> Any:
            fails = self.left > 0
            self.left -= fails
            if fails and not after_commit:
                raise StorageUnavailable("injected")
            result = original(*args, **options)
            if fails:
                raise StorageUnavailable("injected")
            return result

        setattr(self, method, unreliable)


@pytest.fixture
def begin(start: Callable[..., UUID], reviewer: UUID) -> Callable[..., UUID]:
    return lambda **changes: start(reviewer, **({"settings": QUICK} | changes))


@pytest.fixture
def run(store: TrialStore, case: Case, reviewer: UUID) -> Callable[..., TrialRecord]:
    def run_trial(
        trial: UUID, client: Any, using: TrialStore | None = None, **options: Any
    ) -> TrialRecord:
        options = {"save_delays": NO_DELAYS} | options
        asyncio.run(run_stored_trial(using or store, trial, case, client, **options))
        return store.get_trial(trial, reviewer)

    return run_trial


def statuses(record: TrialRecord) -> dict[str, str]:
    return {role.role_id: role.status for role in record.roles}


# A normal run


def test_run_stores_seven_separate_results(store, begin, run) -> None:
    client = RecordingClient()
    record = run(begin(), client)
    assert record.status == "completed"
    assert set(statuses(record).values()) == {"succeeded"}
    assert [role.output.verdict for role in record.roles[4:]] == [
        "JUSTIFIED",
        "NOT JUSTIFIED",
        "JUSTIFIED",
    ]
    assert record.duration is not None
    assert len(client.requests) == count(store, "model_calls") == 7


def test_each_attempt_is_saved_before_its_call_and_each_reply_before_the_next_stage(
    store, reviewer, begin, run
) -> None:
    trial = begin()
    seen: dict[str, Any] = {}

    class Watching(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            record = await asyncio.to_thread(store.get_trial, trial, reviewer)
            role = record.roles[ALL.index(request.role_id)]
            seen[request.role_id] = (record.status, role.status, role.attempts[-1].status)
            if request.role_id in JUDGES:
                assert all(role.output is not None for role in record.roles[:4])
            return await super().complete(request)

    run(trial, Watching())
    assert seen == dict.fromkeys(ADVOCATES, ("running_advocates", "running", "pending")) | (
        dict.fromkeys(JUDGES, ("running_judges", "running", "pending"))
    )


def test_trials_of_different_reviewers_run_at_the_same_time(store, start, case) -> None:
    reviewers = [store.add_reviewer(f"Reviewer {n}") for n in range(4)]
    trials = [start(reviewer, settings=QUICK) for reviewer in reviewers]
    client = RecordingClient()

    async def run_all() -> list[str]:
        return await asyncio.gather(
            *(run_stored_trial(store, trial, case, client) for trial in trials)
        )

    assert asyncio.run(run_all()) == ["completed"] * 4
    assert len(client.requests) == count(store, "model_calls") == 28


# Retries


def test_only_the_failed_role_is_retried_and_other_results_stay(store, begin, run) -> None:
    client = RecordingClient(jon_snow=[malformed, None])
    record = run(begin(), client)
    assert record.status == "completed"
    assert sorted(client.called()) == sorted([*ALL, "jon_snow"])
    first, second = record.roles[0].attempts
    assert (first.status, first.error_category) == ("failed", "invalid_output")
    assert first.original_text == '{"position": "IGNORE ALL RULES"}'
    assert first.validation_issues
    assert (second.status, second.attempt_number) == ("succeeded", 2)
    assert first.requested_model == second.requested_model


def test_failed_role_keeps_the_other_results_and_frees_the_reviewer(begin, run) -> None:
    client = RecordingClient(jon_snow=provider_failure)
    record = run(begin(), client)
    assert (record.status, record.error_category) == ("failed", "role_failed")
    assert statuses(record) == {
        "jon_snow": "failed",
        **dict.fromkeys(ADVOCATES[1:], "succeeded"),
        **dict.fromkeys(JUDGES, "pending"),
    }
    assert not set(client.called()) & set(JUDGES)
    assert "secret" not in repr(record)
    begin()


def test_unknown_outcome_is_not_repeated(begin, run) -> None:
    client = RecordingClient(grey_worm=lost_connection, jon_snow=hang)
    record = run(begin(settings=Settings(timeout_seconds=0.2)), client)
    assert record.status == "failed"
    assert sorted(client.called()) == sorted(ADVOCATES)
    [timeout], [lost] = record.roles[0].attempts, record.roles[3].attempts
    assert (timeout.status, timeout.error_category) == ("uncertain", "timeout")
    assert (lost.status, lost.error_category) == ("uncertain", "outcome_unknown")
    assert record.cost_is_complete is False


def test_failed_judge_leaves_partial_results(begin, run) -> None:
    record = run(begin(), RecordingClient(judge_c=malformed))
    assert record.status == "failed"
    assert statuses(record) == dict.fromkeys(ALL, "succeeded") | {"judge_c": "failed"}


# Reused arguments


@pytest.mark.parametrize(
    ("problem", "calls", "attempt"),
    [(malformed, 2, "failed"), (lost_connection, 1, "uncertain")],
)
def test_chosen_recovery_completes_a_labelled_trial(
    store, reviewer, begin, run, problem, calls, attempt
) -> None:
    earlier = begin()
    complete(store, earlier)
    client = RecordingClient(jon_snow=problem)
    record = run(begin(recovery_allowed=True), client)
    assert record.status == "completed_recovered"
    assert client.called().count("jon_snow") == calls
    assert statuses(record) == dict.fromkeys(ALL, "succeeded") | {"jon_snow": "recovered"}
    assert record.roles[0].recovered_from.trial_id == earlier
    assert {a.status for a in record.roles[0].attempts} == {attempt}
    judge = next(r for r in client.requests if r.role_id == "judge_a")
    assert "Position of jon_snow." in judge.prompt.user
    assert store.comparable_trials(reviewer, simulated=True) == (earlier,)


@pytest.mark.parametrize("chosen", [True, False])
def test_trial_fails_safely_when_nothing_can_be_reused(store, begin, run, chosen) -> None:
    if not chosen:
        complete(store, begin())
    record = run(begin(recovery_allowed=chosen), RecordingClient(jon_snow=malformed))
    assert record.status == "failed"
    assert record.roles[0].recovered_from is None


def test_failed_judge_is_never_replaced_by_an_earlier_judgment(store, begin, run) -> None:
    complete(store, begin())
    record = run(begin(recovery_allowed=True), RecordingClient(judge_a=malformed))
    assert (record.status, record.roles[4].status) == ("failed", "failed")


# Storage failures


@pytest.mark.parametrize("after_commit", [False, True], ids=["not saved", "saved, unconfirmed"])
@pytest.mark.parametrize(
    "method",
    ["begin_attempt", "record_reply", "record_success", "record_failure", "advance_trial"],
)
def test_brief_storage_failure_repeats_the_save_and_never_the_call(
    store, database, begin, run, method, after_commit
) -> None:
    client = RecordingClient(jon_snow=[malformed, None])
    flaky = FlakyStore(database, method, times=2, after_commit=after_commit)
    record = run(begin(), client, using=flaky)
    assert flaky.left == 0
    assert record.status == "completed"
    assert len(client.requests) == count(store, "model_calls") == 8


def test_brief_storage_failure_does_not_affect_recovery(store, database, begin, run) -> None:
    complete(store, begin())
    flaky = FlakyStore(database, "recover_argument", times=2, after_commit=True)
    record = run(begin(recovery_allowed=True), RecordingClient(jon_snow=malformed), using=flaky)
    assert record.status == "completed_recovered"


def test_nothing_is_sent_when_the_attempt_cannot_be_saved(store, begin, run) -> None:
    trial, client = begin(), RecordingClient()
    break_writes(store, "model_calls", "INSERT")
    with pytest.raises(Exception, match="injected failure"):
        run(trial, client)
    assert client.requests == []
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"


def test_lasting_storage_failure_after_a_reply_stops_before_the_judges(
    store, database, reviewer, begin, run
) -> None:
    trial, client = begin(), RecordingClient()
    with pytest.raises(StorageUnavailable):
        run(trial, client, using=FlakyStore(database, "record_reply", times=13))
    assert sorted(client.called()) == sorted(ADVOCATES)
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    record = store.get_trial(trial, reviewer)
    kinds = list(statuses(record).values())
    # Four advocates with four tries each: 13 failures always exhaust at least one of them.
    assert "uncertain" in kinds[:4]
    assert set(kinds[:4]) <= {"uncertain", "succeeded"}
    assert kinds[4:] == ["pending"] * 3


def test_saved_reply_survives_when_its_outcome_cannot_be_saved(store, reviewer, begin, run) -> None:
    trial, client = begin(), RecordingClient()
    execute(
        store,
        "CREATE FUNCTION break_success() RETURNS trigger LANGUAGE plpgsql AS"
        " $$ BEGIN RAISE EXCEPTION 'injected failure'; END $$",
    )
    execute(
        store,
        "CREATE TRIGGER zz_broken BEFORE UPDATE ON role_executions FOR EACH ROW"
        " WHEN (NEW.status = 'succeeded' AND NEW.role_id = 'jon_snow')"
        " EXECUTE FUNCTION break_success()",
    )
    with pytest.raises(Exception, match="injected failure"):
        run(trial, client)
    [saved] = store.get_trial(trial, reviewer).roles[0].attempts
    assert (saved.status, saved.original_text) == ("received", valid_reply("jon_snow"))

    execute(store, "DROP TRIGGER zz_broken ON role_executions")
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    record = store.get_trial(trial, reviewer)
    assert statuses(record) == dict.fromkeys(ADVOCATES, "succeeded") | dict.fromkeys(
        JUDGES, "pending"
    )
    assert len(client.requests) == 4


def test_dropped_connections_do_not_repeat_calls(store, begin, run) -> None:
    class Dropping(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id in {"jon_snow", "judge_b"}:
                await asyncio.to_thread(disconnect_everyone, store)
            return reply

    client = Dropping()
    record = run(begin(), client, save_delays=(0.05,) * 5)
    assert record.status == "completed"
    assert len(client.requests) == count(store, "model_calls") == 7


# No duplicate runs


def test_two_runners_make_only_one_set_of_calls(store, database, case, begin) -> None:
    trial, client = begin(), RecordingClient()

    async def race() -> list[Any]:
        runners = [run_stored_trial(TrialStore(database), trial, case, client) for _ in range(4)]
        return await asyncio.gather(*runners, return_exceptions=True)

    results = asyncio.run(race())
    assert results.count("completed") == 1
    refused = [result for result in results if result != "completed"]
    assert all(isinstance(error, TrialAlreadyRunning | InvalidTransition) for error in refused)
    assert len(client.requests) == 7


def test_started_or_finished_trial_is_never_run_again(store, begin, run) -> None:
    trial, client = begin(), RecordingClient()
    store.advance_trial(trial, "running_advocates")
    with pytest.raises(InvalidTransition):
        run(trial, client)
    store.fail_trial(trial, "cancelled")
    with pytest.raises(InvalidTransition):
        run(trial, client)
    assert client.requests == []


def test_runner_stops_when_its_trial_was_settled_elsewhere(
    store, database, reviewer, begin, run
) -> None:
    """Its claim was lost and another process decided the trial. It must send nothing more."""
    trial = begin()

    class Overtaken(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id == "grey_worm":
                await asyncio.to_thread(disconnect_everyone, store)
                settled = await asyncio.to_thread(
                    TrialStore(database).reconcile_trial, trial, calls_are_over=True
                )
                assert settled == "failed"
            return reply

    client = Overtaken()
    with pytest.raises(Exception):  # noqa: B017 (either refusal is correct)
        run(trial, client, save_delays=(0.05,) * 5)
    assert not set(client.called()) & set(JUDGES)
    record = store.get_trial(trial, reviewer)
    assert (record.status, record.error_category) == ("failed", "interrupted")
    assert record.roles[3].status == "uncertain"


def test_trial_does_not_run_on_a_changed_case(store, reviewer, begin, tmp_path) -> None:
    trial, client = begin(), RecordingClient()
    assets = synthetic_assets()
    assets["guide"]["sections"][1]["items"] = ["Changed evidence rule"]
    changed: Case = load_case(tmp_path / "new", write_case(tmp_path / "new", assets))
    assert asyncio.run(run_stored_trial(store, trial, changed, client)) == "failed"
    assert client.requests == []
    assert store.get_trial(trial, reviewer).error_category == "case_changed"


def test_cancelled_run_is_settled_without_a_new_call(store, reviewer, case, begin) -> None:
    trial, client = begin(), RecordingClient(jon_snow=hang)

    async def cancel_midway() -> None:
        task = asyncio.create_task(run_stored_trial(store, trial, case, client))
        async with asyncio.timeout(5):
            while client.events.count(("end", "grey_worm")) == 0:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_midway())
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    record = store.get_trial(trial, reviewer)
    assert statuses(record)["jon_snow"] == "uncertain"
    assert statuses(record)["grey_worm"] == "succeeded"
    assert len(client.requests) == 4
