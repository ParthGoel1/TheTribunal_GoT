"""NFR-01; AC-18, AC-24: no database operation can wait without a limit."""

import asyncio
import threading
from collections.abc import Callable, Iterator
from time import monotonic
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.database import CLIENT_SECONDS, connect, storage_status, upgrade
from app.execution import run_stored_trial
from app.pipeline import ModelRequest, Reply
from app.store import StorageUnavailable, TrialStore, transaction
from tests.conftest import DISTINCT, IMAGE, _docker, _wait_until_ready, allowlist
from tests.test_crash import url
from tests.test_execution import statuses
from tests.test_pipeline import QUICK, RecordingClient
from tests.test_store import count


def took(call: Callable[[], Any]) -> float:
    started = monotonic()
    call()
    return monotonic() - started


@pytest.fixture
def freezable() -> Iterator[tuple[Engine, Callable[[], None], Callable[[], None]]]:
    """A database whose processes can be paused. Its connections stay open and never answer."""
    container = _docker(
        *("run", "--detach", "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data"),
        *("--env", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE, "-c", "fsync=off"),
    )
    frozen = threading.Event()

    def freeze() -> None:
        _docker("pause", container)
        frozen.set()

    def thaw() -> None:
        if frozen.is_set():
            frozen.clear()
            _docker("unpause", container)

    try:
        address = _docker("port", container, "5432/tcp").splitlines()[0]
        engine = connect(f"postgresql://postgres@{address}/postgres")
        _wait_until_ready(engine)
        upgrade(engine)
        yield engine, freeze, thaw
        engine.dispose()
    finally:
        thaw()
        _docker("rm", "--force", "--volumes", container)


# Limits that PostgreSQL applies


def test_every_connection_gets_the_limits(database: Engine) -> None:
    with database.connect() as connection:
        limits = {
            name: connection.exec_driver_sql(f"SHOW {name}").scalar_one()
            for name in (
                "statement_timeout",
                "lock_timeout",
                "idle_in_transaction_session_timeout",
                "tcp_keepalives_idle",
            )
        }
    assert limits == {
        "statement_timeout": "5s",
        "lock_timeout": "3s",
        "idle_in_transaction_session_timeout": "15s",
        "tcp_keepalives_idle": "30",
    }


def test_a_slow_statement_is_ended_and_may_be_repeated(database: Engine) -> None:
    def slow() -> None:
        with pytest.raises(StorageUnavailable), transaction(database) as connection:
            connection.execute(text("SELECT pg_sleep(60)"))

    assert took(slow) < CLIENT_SECONDS
    assert storage_status(database) == "ready"


def test_waiting_for_a_lock_is_limited(store, database, reviewer, start) -> None:
    trial = start(reviewer)
    with database.connect() as holder:
        holder.execute(text("SELECT 1 FROM trials WHERE id = :id FOR UPDATE"), {"id": trial})

        def blocked() -> None:
            with pytest.raises(StorageUnavailable):
                store.advance_trial(trial, "running_advocates")

        assert took(blocked) < 5
    store.advance_trial(trial, "running_advocates")


def test_migrations_may_take_longer_than_a_request(empty_database: Engine) -> None:
    """A long migration must not be cut off by the limits meant for requests."""
    upgrade(empty_database)
    with connect(url(empty_database), limited=False).connect() as connection:
        assert connection.exec_driver_sql("SHOW statement_timeout").scalar_one() == "0"
        assert connection.exec_driver_sql("SHOW lock_timeout").scalar_one() == "10s"


# A database that is connected but never answers


def test_a_frozen_database_is_reported_and_then_works_again(freezable) -> None:
    engine, freeze, thaw = freezable
    assert storage_status(engine) == "ready"
    freeze()
    assert took(lambda: storage_status(engine)) < 20
    assert storage_status(engine) == "unavailable"
    thaw()
    assert storage_status(engine) == "ready"


def test_a_frozen_database_stops_a_trial_and_frees_the_reviewer(freezable, case) -> None:
    engine, freeze, thaw = freezable
    store = TrialStore(engine)
    reviewer = store.add_reviewer("Reviewer")
    trial = store.start_trial(reviewer, case, "seven_models", DISTINCT, allowlist(), settings=QUICK)

    class Freezing(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id == "grey_worm":
                await asyncio.sleep(0.5)  # The other replies are saved first.
                await asyncio.to_thread(freeze)
            return reply

    client = Freezing()

    def run() -> None:
        with pytest.raises(StorageUnavailable):
            asyncio.run(run_stored_trial(store, trial, case, client, save_delays=(0.1,)))

    assert took(run) < 60
    thaw()
    # Its calls are over, so nothing has to be waited for.
    assert store.reconcile_trial(trial) == "failed"
    record = store.get_trial(trial, reviewer)
    assert statuses(record)["grey_worm"] == "uncertain"
    assert len(client.requests) == count(store, "model_calls") == 4
    store.start_trial(reviewer, case, "seven_models", DISTINCT, allowlist())


def test_a_short_freeze_loses_nothing_and_repeats_no_call(freezable, case) -> None:
    engine, freeze, thaw = freezable
    store = TrialStore(engine)
    reviewer = store.add_reviewer("Reviewer")
    trial = store.start_trial(reviewer, case, "seven_models", DISTINCT, allowlist(), settings=QUICK)

    class Freezing(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            reply = await super().complete(request)
            if request.role_id == "judge_b":
                await asyncio.to_thread(freeze)
                threading.Timer(12, thaw).start()  # Longer than one operation may take.
            return reply

    client = Freezing()
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "completed"
    assert len(client.requests) == count(store, "model_calls") == 7
