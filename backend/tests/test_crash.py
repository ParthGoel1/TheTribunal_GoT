"""NFR-01; AC-18, AC-24: a killed application, a killed database, and a restart."""

import asyncio
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.database import connect, upgrade
from app.execution import run_stored_trial
from app.main import create_app
from app.pipeline import ModelRequest, Reply
from app.store import TrialStore
from tests.conftest import DISTINCT, IMAGE, _docker, _wait_until_ready, allowlist
from tests.synthetic_case import write_case
from tests.test_execution import statuses
from tests.test_pipeline import ADVOCATES, JUDGES, QUICK, RecordingClient
from tests.test_store import count
from tests.test_store_recovery import age


def url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def wait_until(condition: Callable[[], bool], seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "Timed out"
        time.sleep(0.05)


@pytest.fixture
def running_worker(
    store: TrialStore, reviewer: UUID, start: Callable[..., UUID], tmp_path: Path
) -> Iterator[tuple[subprocess.Popen[str], UUID]]:
    """A separate process that has one saved argument and three calls in progress."""
    trial = start(reviewer)
    manifest = write_case(tmp_path / "case")
    worker = subprocess.Popen(
        [
            *(sys.executable, "-m", "tests.crashing_worker"),
            *(url(store.engine), str(trial), str(tmp_path / "case"), str(manifest)),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert worker.stdout is not None
        assert sorted(worker.stdout.readline().strip() for _ in range(4)) == sorted(ADVOCATES)
        wait_until(lambda: store.get_trial(trial, reviewer).roles[0].status == "succeeded")
        yield worker, trial
    finally:
        worker.kill()
        worker.wait()


def test_restarted_app_settles_a_killed_trial(store, reviewer, start, running_worker) -> None:
    worker, trial = running_worker
    saved = store.get_trial(trial, reviewer).roles[0]
    worker.kill()
    worker.wait()

    app = create_app(database_url=url(store.engine), reconcile_seconds=0.2)
    with TestClient(app) as client:
        time.sleep(1)
        assert store.active_trial(reviewer) == trial, "its calls may still be answered"
        age(store, 1000)
        wait_until(lambda: store.active_trial(reviewer) is None)
        assert client.get("/api/health").status_code == 200
    record = store.get_trial(trial, reviewer)
    assert (record.status, record.error_category) == ("failed", "interrupted")
    assert record.roles[0].output == saved.output
    assert record.roles[0].accepted_attempt_id == saved.accepted_attempt_id
    assert statuses(record) == {
        "jon_snow": "succeeded",
        **dict.fromkeys(ADVOCATES[1:], "uncertain"),
        **dict.fromkeys(JUDGES, "pending"),
    }
    assert count(store, "model_calls") == 4
    start(reviewer)


def test_starting_app_leaves_a_running_trial_alone(store, reviewer, running_worker) -> None:
    """During a deployment, the new process starts while the old one still works."""
    _, trial = running_worker
    before = store.get_trial(trial, reviewer)
    app = create_app(database_url=url(store.engine))
    with TestClient(app):
        time.sleep(0.5)
        assert app.state.store.reconcile_trial(trial) is None
    assert store.get_trial(trial, reviewer) == before


def test_app_starts_without_a_usable_database(empty_database: Engine) -> None:
    for database_url in (None, "postgresql://u:p@127.0.0.1:1/none", url(empty_database)):
        with TestClient(create_app(database_url=database_url)) as client:
            assert client.get("/api/health").status_code == 200


@pytest.fixture
def crashable_database() -> Iterator[tuple[str, Engine]]:
    """A database with ordinary durability, on a fixed port so that it can be restarted."""
    if os.environ.get("TRIBUNAL_TEST_DATABASE_URL"):
        pytest.skip("Killing the database needs a container of our own")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    container = _docker(
        *("run", "--detach", "--publish", f"127.0.0.1:{port}:5432"),
        *("--env", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE),
    )
    try:
        engine = connect(f"postgresql://postgres@127.0.0.1:{port}/postgres")
        _wait_until_ready(engine)
        upgrade(engine)
        yield container, engine
        engine.dispose()
    finally:
        _docker("rm", "--force", "--volumes", container)


def test_killed_database_loses_no_result_and_repeats_no_call(crashable_database, case) -> None:
    container, engine = crashable_database
    store = TrialStore(engine)
    reviewer = store.add_reviewer("Reviewer")

    def begin() -> UUID:
        return store.start_trial(
            reviewer, case, "seven_models", DISTINCT, allowlist(), settings=QUICK
        )

    class Crashing(RecordingClient):
        """The database dies after the call was sent and before its reply is saved."""

        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id == "judge_b":
                await asyncio.to_thread(_docker, "kill", container)
                await asyncio.to_thread(_docker, "start", container)
            return reply

    trial, client = begin(), Crashing()
    delays = (0.25,) * 60
    status = asyncio.run(run_stored_trial(store, trial, case, client, save_delays=delays))
    record = store.get_trial(trial, reviewer)
    assert status == record.status == "completed"
    assert len(client.requests) == count(store, "model_calls") == 7

    # The database dies for longer than the runner keeps trying, and the app outlives it.
    class Outage(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id == "grey_worm":
                await asyncio.sleep(0.5)  # The other replies are saved first.
                await asyncio.to_thread(_docker, "kill", container)
            return reply

    trial, client = begin(), Outage()
    with pytest.raises(Exception, match="could not be reached"):
        asyncio.run(run_stored_trial(store, trial, case, client, save_delays=(0,)))
    app = create_app(
        database_url=engine.url.render_as_string(hide_password=False), reconcile_seconds=0.2
    )
    with TestClient(app):
        _docker("start", container)
        _wait_until_ready(engine)
        age(store, 1000)  # Another process can't know that the calls have ended.
        wait_until(lambda: store.active_trial(reviewer) is None)
    record = store.get_trial(trial, reviewer)
    assert record.error_category == "interrupted"
    assert statuses(record)["grey_worm"] == "uncertain"
    assert list(statuses(record).values())[:3] == ["succeeded"] * 3
    assert len(client.requests) == 4
    begin()
