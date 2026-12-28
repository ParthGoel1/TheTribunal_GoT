"""NFR-01, NFR-04; AC-05, AC-18: trials run in the background, once."""

import asyncio
import logging
from collections.abc import Callable
from uuid import UUID, uuid4

import pytest

from app.case_assets import Case
from app.store import TrialStore
from app.worker import TrialRunner
from tests.test_execution import QUICK
from tests.test_pipeline import RecordingClient
from tests.test_store import count


@pytest.fixture
def begin(start: Callable[..., UUID], reviewer: UUID) -> Callable[[], UUID]:
    return lambda: start(reviewer, settings=QUICK)


async def idle(runner: TrialRunner) -> None:
    async with asyncio.timeout(10):
        while runner.active:
            await asyncio.sleep(0.01)


def test_launching_repeatedly_runs_a_trial_once(store, case: Case, reviewer, begin) -> None:
    trial, client = begin(), RecordingClient()

    async def launch_everywhere() -> None:
        # Two runners with their own stores stand for two processes.
        runners = [TrialRunner(store), TrialRunner(TrialStore(store.engine))]
        for _ in range(3):
            for runner in runners:
                runner.launch(trial, case, client)
        for runner in runners:
            await idle(runner)
        runners[0].launch(trial, case, client)
        await idle(runners[0])

    asyncio.run(launch_everywhere())
    assert store.get_trial(trial, reviewer).status == "completed"
    assert len(client.requests) == count(store, "model_calls") == 7


def test_one_broken_trial_does_not_affect_another(store, case, reviewer, begin, caplog) -> None:
    trial, client = begin(), RecordingClient()
    caplog.set_level(logging.INFO)

    async def launch_both() -> None:
        runner = TrialRunner(store)
        runner.launch(uuid4(), case, client)
        runner.launch(trial, case, client)
        await idle(runner)

    asyncio.run(launch_both())
    assert store.get_trial(trial, reviewer).status == "completed"
    assert "TrialNotFound" in caplog.text


def test_no_trial_starts_while_the_app_is_stopping(store, case, begin) -> None:
    trial, client = begin(), RecordingClient()

    async def stop_first() -> None:
        runner = TrialRunner(store)
        await runner.stop()
        runner.launch(trial, case, client)
        await asyncio.sleep(0.05)

    asyncio.run(stop_first())
    assert client.requests == []
