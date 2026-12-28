"""FR-10, NFR-03; AC-11, AC-17, AC-27: budget decisions are made one after another (R8A-05).

They read what earlier transactions committed. That works only if each statement sees the latest
state, as it does with READ COMMITTED. With the other levels a transaction keeps seeing the state
in which it began, so PostgreSQL refuses paid decisions made with them, whoever asks.
"""

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Connection, Engine, make_url, text
from sqlalchemy.exc import DBAPIError

from app.budget import set_budget
from app.database import connect
from app.journal import CallDetails
from app.store import BudgetRefused, TrialStore
from tests.clients import url
from tests.test_budget import D, attempt, committed, most, paid, refused  # noqa: F401
from tests.test_pipeline import ADVOCATES
from tests.test_store import count, execute, reply, simultaneously
from tests.test_store_recovery import PAID_SETUP

SAFE = "READ COMMITTED"
UNSAFE = ["REPEATABLE READ", "SERIALIZABLE"]
# ruff: noqa: F811

INSERT_ATTEMPT = text(
    "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model,"
    " estimated_cost_usd, reserved_cost_usd)"
    " SELECT :id, trial_id, role_id, 1, model, 0, :reserved FROM role_executions"
    " WHERE trial_id = :trial AND role_id = :role"
)
RUN_ROLE = text(
    "UPDATE role_executions SET status = 'running', started_at = now()"
    " WHERE trial_id = :trial AND role_id = :role"
)
COPY_TRIAL = text(
    "INSERT INTO trials (id, reviewer_id, snapshot_hash, mode, model_configuration, synthetic,"
    " recovery_allowed, estimated_cost_usd, reserved_cost_usd)"
    " SELECT :id, :reviewer, snapshot_hash, mode, model_configuration, synthetic,"
    " recovery_allowed, 0, reserved_cost_usd FROM trials WHERE id = :trial"
)


@contextmanager
def transactions(engine: Engine, level: str, number: int) -> Iterator[list[Connection]]:
    """Open transactions that have all looked at the database before anyone changes it."""
    opened = [engine.connect().execution_options(isolation_level=level) for _ in range(number)]
    try:
        for connection in opened:
            connection.execute(text("SELECT count(*) FROM model_calls, trials")).all()
        yield opened
    finally:
        for connection in opened:
            connection.close()


def one_after_another(connections: list[Connection], write: Any) -> list[str]:
    """Write and commit in each transaction, and say what happened."""
    results = []
    for number, connection in enumerate(connections):
        try:
            write(connection, number)
            connection.commit()
            results.append("accepted")
        except DBAPIError as error:
            connection.rollback()
            results.append(error.orig.diag.message_primary)
    return results


# The original finding: four attempts of two fifths each, with room for two


@pytest.fixture
def ask(store, paid, most) -> Any:
    """Record four attempts from transactions that all began before the first one was saved."""

    def ask_everyone(level: str, engine: Engine | None = None) -> tuple[list[str], UUID]:
        trial = paid()

        def write(connection: Connection, number: int) -> None:
            values = {"trial": trial, "role": ADVOCATES[number]}
            connection.execute(RUN_ROLE, values)
            connection.execute(INSERT_ATTEMPT, values | {"id": uuid4(), "reserved": most * 2 / 5})

        with transactions(engine or store.engine, level, 4) as opened:
            return one_after_another(opened, write), trial

    return ask_everyone


def reserved(store: TrialStore) -> Any:
    with store.engine.connect() as connection:
        return connection.execute(
            text("SELECT coalesce(sum(reserved_cost_usd), 0) FROM model_calls")
        ).scalar_one()


def test_attempts_in_older_transactions_see_the_ones_before_them(store, ask, most) -> None:
    results, _ = ask(SAFE)
    assert results == ["accepted"] * 2 + ["reservation_exceeded"] * 2
    assert reserved(store) <= most


@pytest.mark.parametrize("level", UNSAFE)
def test_attempts_with_an_old_view_are_refused(store, ask, most, level) -> None:
    results, _ = ask(level)
    assert reserved(store) <= most, f"${reserved(store):.3f} reserved, ${most:.3f} approved"
    assert results == ["unsafe_isolation"] * 4
    assert count(store, "model_calls") == 0


@pytest.fixture
def starts(store, reviewer, start, most) -> Any:
    """Start four paid trials with room for two and a half, all from older transactions."""

    def start_everyone(level: str, engine: Engine | None = None) -> list[str]:
        # Without the rule of one paid trial at a time, the budget has to hold by itself.
        execute(store, "DROP INDEX one_active_paid_trial")
        set_budget(store.engine, D(100), 50, "To make a trial to copy")
        source = start(reviewer, **PAID_SETUP)
        store.fail_trial(source, "cancelled")
        set_budget(store.engine, most * 5 / 2, 50, "Room for two and a half")
        reviewers = [store.add_reviewer(f"Reviewer {n}") for n in range(4)]

        def write(connection: Connection, number: int) -> None:
            values = {"id": uuid4(), "reviewer": reviewers[number], "trial": source}
            connection.execute(COPY_TRIAL, values)

        with transactions(engine or store.engine, level, 4) as opened:
            return one_after_another(opened, write)

    return start_everyone


def test_starts_in_older_transactions_see_the_ones_before_them(store, starts, most) -> None:
    assert starts(SAFE) == ["accepted"] * 2 + ["budget_exceeded"] * 2
    assert committed(store) == 2 * most


@pytest.mark.parametrize("level", UNSAFE)
def test_starts_with_an_old_view_are_refused(store, starts, most, level) -> None:
    results = starts(level)
    assert committed(store) <= most * 5 / 2
    assert results == ["unsafe_isolation"] * 4
    assert committed(store) == 0


# The application's own code


@pytest.mark.parametrize("level", UNSAFE)
def test_the_store_reports_an_unsafe_transaction_as_a_refusal(
    store, reviewer, start, paid, level
) -> None:
    trial = paid()
    unsafe = TrialStore(store.engine.execution_options(isolation_level=level))
    with refused("unsafe_isolation"):
        attempt(unsafe, trial, "jon_snow", "0.001")
    assert count(store, "model_calls") == 0
    store.fail_trial(trial, "cancelled")
    start(reviewer)  # Nothing paid.


@pytest.mark.parametrize("level", [SAFE, *UNSAFE])
def test_simultaneous_attempts_hold_at_every_level(store, paid, most, level) -> None:
    trial = paid()
    using = TrialStore(store.engine.execution_options(isolation_level=level))
    share = str(most * 2 / 5)
    results = simultaneously([lambda r=r: attempt(using, trial, r, share) for r in ADVOCATES])
    assert sum(isinstance(result, UUID) for result in results) == (2 if level == SAFE else 0)
    assert all(isinstance(result, UUID | BudgetRefused) for result in results)
    assert reserved(store) <= most


@pytest.mark.parametrize("default", ["repeatable read", "serializable"])
def test_the_app_does_not_depend_on_the_servers_default(store, reviewer, start, default) -> None:
    set_budget(store.engine, D(3), 5, "Test")
    name = make_url(url(store.engine)).database
    execute(store, f"ALTER DATABASE {name} SET default_transaction_isolation = '{default}'")
    engine = connect(url(store.engine))
    try:
        fresh = TrialStore(engine)
        trial = start(reviewer, **PAID_SETUP)
        fresh.advance_trial(trial, "running_advocates")
        attempt(fresh, trial, "jon_snow", "0.001")
    finally:
        engine.dispose()


# A database account like the one the app should use: it can change rows, and nothing else


@pytest.fixture
def ordinary(store) -> Iterator[Engine]:
    name = f"app_{uuid.uuid4().hex[:12]}"
    execute(store, f"CREATE ROLE {name} LOGIN PASSWORD 'test'")
    execute(store, f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {name}")
    address = make_url(url(store.engine)).set(username=name, password="test")
    engine = connect(address.render_as_string(hide_password=False))
    yield engine
    engine.dispose()
    execute(store, f"DROP OWNED BY {name}")
    execute(store, f"DROP ROLE {name}")


def test_an_ordinary_account_is_held_to_the_same_rules(store, ordinary, ask, most) -> None:
    assert ask(SAFE, ordinary)[0] == ["accepted"] * 2 + ["reservation_exceeded"] * 2
    assert reserved(store) <= most


@pytest.mark.parametrize("level", UNSAFE)
def test_an_ordinary_account_cannot_choose_an_old_view(store, ordinary, ask, starts, level) -> None:
    results, trial = ask(level, ordinary)
    assert results == ["unsafe_isolation"] * 4
    store.fail_trial(trial, "cancelled")
    assert starts(level, ordinary) == ["unsafe_isolation"] * 4


@pytest.mark.parametrize(
    "sql",
    [
        "ALTER TABLE model_calls DISABLE TRIGGER check_attempt_budget",
        "SET session_replication_role = replica",
        "DROP TRIGGER check_trial_budget ON trials",
        "TRUNCATE call_addenda",
    ],
)
def test_an_ordinary_account_cannot_switch_the_rules_off(ordinary, sql) -> None:
    with pytest.raises(DBAPIError) as refusal, ordinary.begin() as connection:
        connection.execute(text(sql))
    assert refusal.value.orig.sqlstate == "42501"  # Insufficient privilege.


# Corrections and new limits that arrive during a decision


@pytest.fixture
def in_the_background() -> Iterator[Any]:
    """Run something that is expected to wait, and tell whether it still does."""
    threads = []

    class Task(threading.Thread):
        outcome: Any = None

        def __init__(self, call: Any) -> None:
            super().__init__(daemon=True)
            self.call = call
            threads.append(self)
            self.start()

        def run(self) -> None:
            try:
                self.outcome = self.call()
            except Exception as error:
                self.outcome = error

        def waits(self) -> bool:
            self.join(0.5)
            return self.is_alive()

        def result(self) -> Any:
            self.join(10)
            assert not self.is_alive()
            return self.outcome

    yield Task
    for thread in threads:
        thread.join(10)


@pytest.fixture
def spent(store, paid, most) -> tuple[UUID, UUID]:
    """A running paid trial with one answered call, reported as cheap."""
    trial = paid()
    first = attempt(store, trial, "jon_snow", "0.001")
    store.record_success(first, reply("jon_snow", actual_cost_usd=D("0.0001")))
    return trial, first


CORRECTION = text(
    "INSERT INTO call_addenda (id, attempt_id, source, actual_cost_usd)"
    " VALUES (:id, :attempt, 'provider_record', :cost)"
)


def test_a_decision_waits_for_a_correction_that_is_being_saved(
    store, spent, most, in_the_background
) -> None:
    trial, first = spent
    with store.engine.connect() as correcting:
        correcting.execute(CORRECTION, {"id": uuid4(), "attempt": first, "cost": most})
        asking = in_the_background(lambda: attempt(store, trial, "grey_worm", "0.001"))
        assert asking.waits(), "It was decided without the higher cost"
        correcting.commit()
    assert str(asking.result()) == "reservation_exceeded"
    assert count(store, "model_calls") == 1


def test_a_correction_that_is_not_saved_after_all_changes_nothing(
    store, spent, most, in_the_background
) -> None:
    trial, first = spent
    with store.engine.connect() as correcting:
        correcting.execute(CORRECTION, {"id": uuid4(), "attempt": first, "cost": most})
        asking = in_the_background(lambda: attempt(store, trial, "grey_worm", "0.001"))
        assert asking.waits()
        correcting.rollback()
    assert isinstance(asking.result(), UUID)


def test_a_committed_correction_counts_for_the_very_next_attempt(store, spent, most) -> None:
    trial, first = spent
    store.record_correction(uuid4(), first, CallDetails(actual_cost_usd=most))
    with refused("reservation_exceeded"):
        attempt(store, trial, "grey_worm", "0.001")


def test_a_correction_after_a_call_was_allowed_stops_only_the_next_one(store, spent, most) -> None:
    """This exposure can't be avoided: a call that was sent can't be taken back."""
    trial, first = spent
    attempt(store, trial, "grey_worm", "0.001")
    store.record_correction(uuid4(), first, CallDetails(actual_cost_usd=most))
    assert committed(store) == most + D("0.001")
    with refused("reservation_exceeded"):
        attempt(store, trial, "tyrion_lannister", "0.001")


def test_a_decision_waits_for_a_lower_limit_that_is_being_saved(
    store, spent, in_the_background
) -> None:
    trial, _ = spent
    with store.engine.connect() as lowering:
        lowering.execute(
            text(
                "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note)"
                " VALUES (0, 0, 'Stop')"
            )
        )
        asking = in_the_background(lambda: attempt(store, trial, "grey_worm", "0.001"))
        assert asking.waits()
        lowering.commit()
    assert str(asking.result()) == "budget_exceeded"


def test_corrections_of_simulated_trials_do_not_wait_for_the_budget(
    store, reviewer, start, in_the_background
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    call = uuid4()
    store.begin_attempt(trial, "jon_snow", call)
    store.record_success(call, reply("jon_snow"))
    with store.engine.connect() as deciding:
        deciding.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('tribunal inference budget', 0))")
        )
        details = CallDetails(latency_ms=5, actual_cost_usd=D(0))
        saving = in_the_background(lambda: store.record_correction(uuid4(), call, details))
        assert not saving.waits()
    assert saving.result() is None
