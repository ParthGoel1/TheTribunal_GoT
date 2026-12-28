"""FR-08, NFR-01, NFR-03; AC-17, AC-18: a lost claim ends no healthy trial and frees no paid slot.

A claim is a lock on a connection, so losing the connection looks like losing the runner. These
tests use separate processes and real dropped connections.
"""

import asyncio
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import pytest

from app import database, execution
from app.execution import run_stored_trial
from app.pipeline import Settings
from app.reconciliation import reconcile_interrupted
from app.store import SETTLE_MARGIN, PaidTrialActive, StorageUnavailable
from tests.synthetic_case import write_case
from tests.test_crash import url, wait_until
from tests.test_execution import FlakyStore, statuses
from tests.test_pipeline import ADVOCATES, ALL, JUDGES, QUICK, RecordingClient, hang
from tests.test_store import count, reply, succeed
from tests.test_store_recovery import PAID_SETUP, age, begin, complete, disconnect_everyone, fail

MARGIN = SETTLE_MARGIN.total_seconds()
CALL = Settings().timeout_seconds
# Every role of a healthy trial may be waiting to retry.
WAIT = Settings().longest_wait_seconds


@dataclass
class Worker:
    process: subprocess.Popen[str]
    trial: UUID
    go: Path


@pytest.fixture
def paid_worker(store, reviewer, start, budget, tmp_path: Path) -> Iterator[Worker]:
    """Another process with four paid calls in progress."""
    trial = start(reviewer, **PAID_SETUP)
    manifest, go = write_case(tmp_path / "case"), tmp_path / "go"
    process = subprocess.Popen(
        [
            *(sys.executable, "-m", "tests.patient_worker", url(store.engine), str(trial)),
            *(str(tmp_path / "case"), str(manifest), str(go)),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        assert sorted(process.stdout.readline().strip() for _ in range(4)) == sorted(ADVOCATES)
        yield Worker(process, trial, go)
    finally:
        process.kill()
        process.wait()


# A healthy runner in another process


def test_healthy_trial_survives_a_lost_claim(store, reviewer, start, paid_worker) -> None:
    disconnect_everyone(store)
    for _ in range(3):
        reconcile_interrupted(store)
    assert store.get_trial(paid_worker.trial, reviewer).status == "running_advocates"
    with pytest.raises(PaidTrialActive):
        start(store.add_reviewer("Another"), **PAID_SETUP)

    paid_worker.go.touch()
    output, _ = paid_worker.process.communicate(timeout=30)
    assert output.split() == [*output.split()[:3], "completed"]
    record = store.get_trial(paid_worker.trial, reviewer)
    assert set(statuses(record).values()) == {"succeeded"}
    assert count(store, "model_calls") == 7
    start(store.add_reviewer("A third"), **PAID_SETUP)


def test_killed_runner_keeps_the_paid_slot_while_its_calls_may_be_active(
    store, reviewer, start, paid_worker
) -> None:
    paid_worker.process.kill()
    paid_worker.process.wait()
    another = store.add_reviewer("Another")

    age(store, CALL + MARGIN - 5)
    reconcile_interrupted(store)
    with pytest.raises(PaidTrialActive):
        start(another, **PAID_SETUP)

    age(store, 10)
    wait_until(lambda: store.reconcile_trial(paid_worker.trial) == "failed")
    record = store.get_trial(paid_worker.trial, reviewer)
    assert record.error_category == "interrupted"
    assert statuses(record) == dict.fromkeys(ADVOCATES, "uncertain") | dict.fromkeys(
        JUDGES, "pending"
    )
    # What a budget needs to know: four calls that may have been billed.
    assert record.cost_is_complete is False
    start(another, **PAID_SETUP)


# How long reconciliation waits


@pytest.mark.parametrize("seconds", [20, 200])
def test_the_wait_follows_the_trials_own_call_timeout(store, reviewer, start, seconds) -> None:
    trial = start(reviewer, settings=Settings(timeout_seconds=seconds))
    store.advance_trial(trial, "running_advocates")
    begin(store, trial)
    age(store, max(seconds, WAIT) + MARGIN - 5)
    assert store.reconcile_trial(trial) is None
    age(store, 10)
    assert store.reconcile_trial(trial) == "failed"


@pytest.mark.parametrize("step", ["started", "failed call", "saved reply", "all results"])
def test_a_trial_between_two_steps_is_not_mistaken_for_an_interrupted_one(
    store, reviewer, start, step
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    age(store, 1000)
    if step == "started":
        trial = start(store.add_reviewer("Another"))
        store.advance_trial(trial, "running_advocates")
    if step == "failed call":
        fail(store, trial)
    if step == "saved reply":
        store.record_reply(begin(store, trial), reply("jon_snow"))
    if step == "all results":
        succeed(store, trial, *ADVOCATES)
        store.advance_trial(trial, "running_judges")
        succeed(store, trial, *JUDGES)
    age(store, WAIT + MARGIN - 5)
    assert store.reconcile_trial(trial) is None
    age(store, 6)
    assert store.reconcile_trial(trial) == ("completed" if step == "all results" else "failed")


def test_the_margin_covers_the_longest_save() -> None:
    last_try = database.POOL_SECONDS + database.CLIENT_SECONDS + database.CONNECT_SECONDS
    assert execution.SAVE_SECONDS + last_try <= MARGIN


def test_saving_is_given_up_in_time(store, database, reviewer, start, case, monkeypatch) -> None:
    monkeypatch.setattr(execution, "SAVE_SECONDS", 0.3)
    trial = start(reviewer, settings=QUICK)
    flaky = FlakyStore(database, "record_reply", times=1000)
    with pytest.raises(StorageUnavailable):
        asyncio.run(run_stored_trial(flaky, trial, case, RecordingClient(), (0.1,) * 1000))
    assert flaky.left > 900


# When this process knows better


def test_a_trial_whose_calls_have_all_returned_is_settled_at_once(
    store, database, reviewer, start, case
) -> None:
    trial = start(reviewer, settings=QUICK)
    flaky = FlakyStore(database, "record_reply", times=1000)
    with pytest.raises(StorageUnavailable):
        asyncio.run(run_stored_trial(flaky, trial, case, RecordingClient(), (0,)))
    assert store.reconcile_trial(trial) is None, "another process can't know that"
    reconcile_interrupted(flaky)
    assert store.get_trial(trial, reviewer).error_category == "storage_failed"


def test_cancelled_calls_may_still_be_active(store, reviewer, start, case) -> None:
    trial = start(reviewer, settings=QUICK)
    client = RecordingClient(**dict.fromkeys(ALL, hang))

    async def cancel_midway() -> None:
        task = asyncio.create_task(run_stored_trial(store, trial, case, client))
        while len(client.requests) < 4:
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(cancel_midway())
    assert store.reconcile_trial(trial) is None
    age(store, CALL + MARGIN + 1)
    assert store.reconcile_trial(trial) == "failed"


def test_a_finished_trial_is_never_settled_again(store, reviewer, start) -> None:
    trial = start(reviewer)
    complete(store, trial)
    age(store, 1000)
    assert store.reconcile_trial(trial) is None
