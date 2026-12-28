"""FR-10, FR-19, NFR-03; AC-11, AC-17, AC-24: paid records from before the budget (R8A-07).

They must neither change nor be forgotten: known costs count, unknown ones stop all paid work until
the owner settles them. Plain SQL writes the older records, as the app of that time would have.
"""

from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import Engine

from app import manage_budget
from app.budget import read_budget, refusal_for, set_budget
from app.database import _alembic_config, upgrade
from app.store import BudgetRefused, InvalidTransition, TrialStore
from tests.clients import url
from tests.test_budget import D, attempt
from tests.test_schema import ALL, Records
from tests.test_store_recovery import PAID_SETUP

BEFORE_BUDGETS = ["0002", "0003", "0004"]
WITH_BUDGETS = ["0005", "0006"]
# Everything that existed before, with only the columns that it had then.
TABLES = ("reviewers", "snapshots", "trials", "role_executions", "model_calls")


class History:
    def __init__(self, engine: Engine, revision: str) -> None:
        self.engine, self.records = engine, Records(engine)
        self.budgeted = revision in WITH_BUDGETS
        self.config = _alembic_config()
        self.config.attributes["engine"] = engine
        command.upgrade(self.config, revision)
        if self.budgeted:
            self.records.run(
                "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note)"
                " VALUES (50, 50, 'Then')"
            )
        self.columns = {
            table: [
                row[0]
                for row in self.records.run(
                    "SELECT column_name::text FROM information_schema.columns"
                    " WHERE table_name = :t ORDER BY 1",
                    t=table,
                )
            ]
            for table in TABLES
        }

    def paid_trial(self, reviewer: UUID | None = None) -> UUID:
        reserved = {"reserved_cost_usd": 10} if self.budgeted else {}
        trial = self.records.trial_with_roles(reviewer=reviewer, synthetic=False, **reserved)
        self.records.advance(trial, "running_advocates")
        return trial

    def call(self, trial: UUID, role: str, cost: str | None, status: str = "failed") -> UUID:
        """A call that has ended, unless its status says otherwise."""
        records = self.records
        records.run(
            "UPDATE role_executions SET status = 'running' WHERE trial_id = :t AND role_id = :r",
            t=trial,
            r=role,
        )
        call = uuid4()
        records.run(
            "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model,"
            " reserved_cost_usd) VALUES (:i, :t, :r, 1, 'synthetic/model-1', :c)",
            i=call,
            t=trial,
            r=role,
            c="0.5" if self.budgeted else None,
        )
        if status != "pending":
            records.run(
                "UPDATE model_calls SET status = :s, finished_at = now(), actual_cost_usd = :c,"
                " error_category = 'timeout' WHERE id = :i",
                s=status,
                c=cost,
                i=call,
            )
            records.run(
                "UPDATE role_executions SET status = :s, finished_at = now(),"
                " error_category = CASE WHEN :s = 'failed' THEN 'timeout' END"
                " WHERE trial_id = :t AND role_id = :r",
                s=status,
                t=trial,
                r=role,
            )
        return call

    def content(self) -> dict[str, Any]:
        return {
            table: self.records.run(f"SELECT {', '.join(names)} FROM {table} ORDER BY 1, 2")
            for table, names in self.columns.items()
        }

    def bring_up_to_date(self) -> TrialStore:
        before = self.content()
        upgrade(self.engine)
        assert self.content() == before, "The migration changed an older record"
        return TrialStore(self.engine)


@pytest.fixture
def history(empty_database: Engine, request: Any) -> History:
    return History(empty_database, request.param)


every_revision = pytest.mark.parametrize("history", BEFORE_BUDGETS + WITH_BUDGETS, indirect=True)
before_budgets = pytest.mark.parametrize("history", BEFORE_BUDGETS, indirect=True)


@pytest.fixture
def start_paid(case) -> Any:
    def start(store: TrialStore) -> UUID:
        reviewer = store.add_reviewer("New")
        return store.start_trial(reviewer, case, "seven_models", **PAID_SETUP)

    return start


def manage(monkeypatch, store: TrialStore, *arguments: str) -> int:
    monkeypatch.setenv("TRIBUNAL_DATABASE_URL", url(store.engine))
    return manage_budget.main(list(arguments))


@every_revision
def test_known_costs_from_earlier_count(history, start_paid) -> None:
    trial = history.paid_trial()
    history.call(trial, "jon_snow", "0.25")
    history.call(trial, "grey_worm", "0.75")
    history.records.advance(trial, "failed")
    store = history.bring_up_to_date()

    set_budget(store.engine, D("1.05"), 5, "Almost used up")
    assert read_budget(store.engine).committed_usd == D(1)
    with pytest.raises(BudgetRefused, match="^budget_exceeded$"):
        start_paid(store)
    set_budget(store.engine, D("3"), 5, "Room again")
    start_paid(store)


@before_budgets
@pytest.mark.parametrize("status", ["failed", "uncertain"])
def test_an_unknown_cost_from_earlier_stops_paid_work_until_it_is_settled(
    history, start_paid, case, monkeypatch, capsys, status
) -> None:
    """The whole recovery procedure of docs/inference.md, with the owner's command."""
    trial = history.paid_trial()
    known = history.call(trial, "jon_snow", "0.25")
    unknown = history.call(trial, "grey_worm", None, status)
    history.records.advance(trial, "failed")
    store = history.bring_up_to_date()
    owner = store.add_reviewer("Owner")

    # Before a budget is set, the owner can already see what has to be settled.
    assert manage(monkeypatch, store, "show") == 0
    shown = capsys.readouterr().out
    assert "No budget is set" in shown
    assert str(unknown) in shown and str(known) not in shown

    assert manage(monkeypatch, store, "set", "3", "--note", "Now") == 0
    shown = capsys.readouterr().out
    assert "unknown, so nothing paid can start" in shown
    assert str(unknown) in shown
    assert refusal_for(store.engine, owner, D("0.01")) == "unbounded_spending"
    with pytest.raises(BudgetRefused, match="^unbounded_spending$"):
        start_paid(store)
    store.start_trial(owner, case, "seven_models", **_simulated())

    assert manage(monkeypatch, store, "settle", str(unknown), "0.04") == 0
    assert read_budget(store.engine).committed_usd == D("0.29")
    assert refusal_for(store.engine, owner, D("0.01")) is None
    start_paid(store)
    capsys.readouterr()
    assert manage(monkeypatch, store, "show") == 0
    assert str(unknown) not in capsys.readouterr().out
    # The original record still says that nobody knew.
    original = "SELECT actual_cost_usd FROM model_calls WHERE id = :i"
    assert history.records.value(original, i=unknown) is None


def _simulated() -> dict[str, Any]:
    from tests.conftest import DISTINCT, allowlist

    return {"assignments": DISTINCT, "allowlist": allowlist()}


@pytest.mark.parametrize("history", WITH_BUDGETS, indirect=True)
def test_an_unknown_cost_with_a_reservation_counts_as_that(history, start_paid) -> None:
    trial = history.paid_trial()
    history.call(trial, "jon_snow", None, "uncertain")
    history.records.advance(trial, "failed")
    store = history.bring_up_to_date()
    assert read_budget(store.engine).committed_usd == D("0.5")
    start_paid(store)


@before_budgets
def test_a_paid_trial_that_still_runs_keeps_its_place_and_can_ask_nobody_else(
    history, start_paid
) -> None:
    trial = history.paid_trial()
    history.call(trial, "jon_snow", None, "pending")
    store = history.bring_up_to_date()
    set_budget(store.engine, D("3"), 5, "Test")

    assert read_budget(store.engine).committed_usd is None
    with pytest.raises(BudgetRefused, match="^unbounded_spending$"):
        attempt(store, trial, "grey_worm", "0.01")
    with pytest.raises(Exception) as refusal:
        start_paid(store)
    assert type(refusal.value).__name__ in {"PaidTrialActive", "BudgetRefused"}
    assert history.records.value("SELECT status FROM trials WHERE id = :t", t=trial) == (
        "running_advocates"
    )


@before_budgets
def test_settling_an_interrupted_trial_does_not_make_its_call_free(history, start_paid) -> None:
    trial = history.paid_trial()
    call = history.call(trial, "jon_snow", None, "pending")
    store = history.bring_up_to_date()
    set_budget(store.engine, D("3"), 5, "Test")
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    with pytest.raises(BudgetRefused, match="^unbounded_spending$"):
        start_paid(store)
    with pytest.raises(InvalidTransition):
        store.record_not_sent(call)
    assert read_budget(store.engine).committed_usd is None


@every_revision
def test_an_interrupted_trial_without_any_call_owes_nothing(history, start_paid) -> None:
    trial = history.paid_trial()
    store = history.bring_up_to_date()
    set_budget(store.engine, D("3"), 5, "Test")
    store.fail_trial(trial, "interrupted")
    assert read_budget(store.engine).committed_usd == 0
    start_paid(store)


@every_revision
def test_simulated_trials_from_earlier_never_count(history, start_paid) -> None:
    trial = history.records.trial_with_roles()
    history.records.advance(trial, "running_advocates")
    history.records.start_attempt(trial, ALL[0])
    store = history.bring_up_to_date()
    set_budget(store.engine, D("3"), 5, "Test")
    assert read_budget(store.engine).committed_usd == 0
    start_paid(store)
