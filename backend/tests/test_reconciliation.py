"""NFR-01; AC-18: the background loop outlives any ordinary error and still stops on request."""

import asyncio
import logging
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app import reconciliation
from app.main import create_app
from app.reconciliation import keep_reconciling, reconcile_interrupted
from tests.clients import url
from tests.test_crash import wait_until
from tests.test_store_recovery import age, begin

SECRET = "private text"


async def run_until(condition, store) -> asyncio.Task[None]:
    task = asyncio.create_task(keep_reconciling(store, seconds=0.01))
    async with asyncio.timeout(10):
        while not condition() and not task.done():
            await asyncio.sleep(0.01)
    return task


async def stop(task: asyncio.Task[None]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 5)


def interrupted(store, start, reviewer: UUID) -> UUID:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    begin(store, trial)
    age(store, 1000)
    return trial


@pytest.mark.parametrize("where", ["interrupted_trials", "storage_status"])
@pytest.mark.parametrize("error", [RuntimeError, KeyError, MemoryError])
def test_the_loop_survives_unexpected_errors(
    store, reviewer, start, monkeypatch, caplog, where, error
) -> None:
    interrupted(store, start, reviewer)
    owner = store if where == "interrupted_trials" else reconciliation
    original, left = getattr(owner, where), 3

    def broken(*values):
        nonlocal left
        if left:
            left -= 1
            raise error(SECRET)
        return original(*values)

    monkeypatch.setattr(owner, where, broken)

    async def check() -> None:
        task = await run_until(lambda: store.active_trial(reviewer) is None, store)
        assert not task.done()
        await stop(task)

    asyncio.run(check())
    assert store.active_trial(reviewer) is None
    assert caplog.text.count(error.__name__) == 3
    assert SECRET not in caplog.text


def test_one_broken_trial_does_not_keep_the_others_waiting(
    store, reviewer, start, monkeypatch, caplog
) -> None:
    other = store.add_reviewer("Another")
    bad, good = interrupted(store, start, reviewer), interrupted(store, start, other)
    original = store.reconcile_trial

    def broken(trial: UUID):
        if trial == bad:
            raise ValueError(SECRET)
        return original(trial)

    monkeypatch.setattr(store, "reconcile_trial", broken)
    with caplog.at_level(logging.ERROR):
        reconcile_interrupted(store)
    assert store.get_trial(good, other).status == "failed"
    assert store.get_trial(bad, reviewer).status == "running_advocates"
    assert str(bad) in caplog.text and "ValueError" in caplog.text
    assert SECRET not in caplog.text


def test_the_app_still_shuts_down_cleanly_after_an_error(
    store, reviewer, start, monkeypatch
) -> None:
    trial = interrupted(store, start, reviewer)
    app = create_app(database_url=url(store.engine), reconcile_seconds=0.01)
    calls: list[int] = []
    original = app.state.store.interrupted_trials

    def broken():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError(SECRET)
        return original()

    monkeypatch.setattr(app.state.store, "interrupted_trials", broken)
    with TestClient(app) as client:
        wait_until(lambda: store.active_trial(reviewer) is None)
        assert client.get("/api/health").status_code == 200
    assert store.get_trial(trial, reviewer).error_category == "interrupted"
