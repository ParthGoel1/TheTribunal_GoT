"""FR-10, NFR-03; AC-11, AC-17, AC-27: no paid trial or attempt beyond the budget.

Real PostgreSQL. The models are invented and nothing here can reach a provider.
"""

import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app import manage_budget
from app.budget import read_budget, refusal_for, set_budget
from app.costs import trial_cost
from app.execution import run_stored_trial
from app.journal import CallDetails
from app.pipeline import Reply, Settings
from app.store import BudgetRefused, PaidTrialActive, TrialEnded, TrialStore
from tests.clients import url
from tests.test_pipeline import ADVOCATES, QUICK, RecordingClient, malformed, valid_reply
from tests.test_schema import IMMUTABLE, Records, rejected
from tests.test_store import count, execute, reply, simultaneously
from tests.test_store_recovery import PAID_SETUP, age

REFUSED = "TB003"
D = Decimal


@pytest.fixture
def most(case) -> Decimal:
    """What one trial of PAID_SETUP reserves."""
    models = PAID_SETUP["allowlist"].models
    return trial_cost(case, PAID_SETUP["assignments"], models, Settings()).maximum


@pytest.fixture
def paid(store, reviewer, start):
    """Start a paid trial whose advocates may be asked, under a budget."""

    def begin_paid(limit: Decimal | str = "3", **changes) -> UUID:
        set_budget(store.engine, D(limit), 50, "Test")
        trial = start(reviewer, **(PAID_SETUP | changes))
        store.advance_trial(trial, "running_advocates")
        return trial

    return begin_paid


def attempt(store: TrialStore, trial: UUID, role: str, reserved: str | None) -> UUID:
    attempt_id = uuid4()
    amount = None if reserved is None else D(reserved)
    store.begin_attempt(trial, role, attempt_id, D("0.001"), amount)
    return attempt_id


def committed(store: TrialStore) -> Decimal:
    return read_budget(store.engine).committed_usd


def refused(code: str):
    return pytest.raises(BudgetRefused, match=f"^{code}$")


# Starting


def test_nothing_paid_starts_without_a_budget(store, reviewer, start) -> None:
    with refused("no_budget"):
        start(reviewer, **PAID_SETUP)
    assert count(store, "trials") == count(store, "snapshots") == 0
    start(reviewer)  # A simulated trial needs none.


def test_a_trial_must_fit_with_its_whole_reservation(store, reviewer, start, most) -> None:
    set_budget(store.engine, most - D("0.00000001"), 5, "One step too small")
    with refused("budget_exceeded"):
        start(reviewer, **PAID_SETUP)
    assert count(store, "trials") == 0
    set_budget(store.engine, most, 5, "Exactly enough")
    trial = start(reviewer, **PAID_SETUP)
    record = store.get_trial(trial, reviewer)
    assert record.reserved_cost_usd == committed(store) == most
    assert D(0) < record.estimated_cost_usd < most


def test_a_trial_keeps_the_prices_it_was_approved_with(store, reviewer, paid) -> None:
    plan = store.trial_plan(paid())
    assert plan.synthetic is False
    assert plan.models["paid/jon_snow"] == PAID_SETUP["allowlist"].models[0]


def test_a_simulated_trial_reserves_and_estimates_nothing(store, reviewer, start) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    record = store.get_trial(start(reviewer), reviewer)
    assert (record.estimated_cost_usd, record.reserved_cost_usd) == (None, None)
    assert committed(store) == 0


def test_repeating_a_start_is_not_a_second_reservation(store, reviewer, start, most) -> None:
    set_budget(store.engine, most, 1, "Room for one")
    setup = PAID_SETUP | {"request_id": uuid4()}
    assert start(reviewer, **setup) == start(reviewer, **setup)
    results = simultaneously([lambda: start(reviewer, **setup)] * 5)
    assert len(set(results)) == 1


def test_each_reviewer_has_a_daily_number_of_paid_trials(store, reviewer, start) -> None:
    set_budget(store.engine, D("3"), 2, "Two a day")
    for _ in range(2):
        store.fail_trial(start(reviewer, **PAID_SETUP), "cancelled")
    with refused("trial_limit_reached"):
        start(reviewer, **PAID_SETUP)
    other = start(store.add_reviewer("Another"), **PAID_SETUP)
    store.fail_trial(other, "cancelled")
    start(reviewer)  # Simulated trials don't count.
    age(store, 24 * 3600 + 1)
    store.fail_trial(store.active_trial(reviewer), "cancelled")
    start(reviewer, **PAID_SETUP)


def test_simultaneous_starts_never_reserve_more_than_the_budget(store, start, most) -> None:
    """Without the rule of one paid trial at a time, the budget has to hold by itself."""
    execute(store, "DROP INDEX one_active_paid_trial")
    set_budget(store.engine, most * 5 / 2, 5, "Room for two and a half")
    reviewers = [store.add_reviewer(f"Reviewer {n}") for n in range(8)]
    results = simultaneously([lambda r=r: start(r, **PAID_SETUP) for r in reviewers])
    assert sum(isinstance(result, UUID) for result in results) == 2
    assert sum(isinstance(result, BudgetRefused) for result in results) == 6
    assert committed(store) == 2 * most


def test_the_one_paid_trial_rule_still_comes_first(store, reviewer, start) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    start(reviewer, **PAID_SETUP)
    with pytest.raises(PaidTrialActive):
        start(store.add_reviewer("Another"), **PAID_SETUP)


# Attempts


def test_an_attempt_needs_a_known_maximum(store, reviewer, paid) -> None:
    trial = paid()
    with refused("unbounded_spending"):
        attempt(store, trial, "jon_snow", None)
    assert count(store, "model_calls") == 0
    assert store.get_trial(trial, reviewer).roles[0].status == "pending"


def test_attempts_cannot_outgrow_their_trial(store, paid, most) -> None:
    trial = paid()
    first = attempt(store, trial, "jon_snow", str(most * 2 / 3))
    with refused("reservation_exceeded"):
        attempt(store, trial, "grey_worm", str(most / 2))
    # Once the real cost is known, the rest of its reservation can be used.
    store.record_success(first, reply("jon_snow", actual_cost_usd=D("0.001")))
    attempt(store, trial, "grey_worm", str(most / 2))


def test_simultaneous_attempts_cannot_outgrow_their_trial(store, paid, most) -> None:
    trial = paid()
    share = str(most * 2 / 5)
    results = simultaneously([lambda r=r: attempt(store, trial, r, share) for r in ADVOCATES])
    assert sum(isinstance(result, UUID) for result in results) == 2
    assert sum(isinstance(result, BudgetRefused) for result in results) == 2
    assert count(store, "model_calls") == 2


def test_a_charge_above_its_maximum_stops_further_calls(store, paid, most) -> None:
    """The limits were wrong then, so nothing more can be promised about the cost."""
    trial = paid()
    first = attempt(store, trial, "jon_snow", "0.001")
    store.record_success(first, reply("jon_snow", actual_cost_usd=most + 1))
    with refused("reservation_exceeded"):
        attempt(store, trial, "grey_worm", "0.001")
    assert committed(store) == most + 1


def test_lowering_the_budget_stops_the_next_attempt(store, paid) -> None:
    trial = paid()
    attempt(store, trial, "jon_snow", "0.001")
    set_budget(store.engine, D(0), 0, "Emergency stop")
    with refused("budget_exceeded"):
        attempt(store, trial, "grey_worm", "0.001")


def test_repeating_the_same_attempt_reserves_once(store, paid) -> None:
    trial = paid()
    same = uuid4()
    for _ in range(2):
        store.begin_attempt(trial, "jon_snow", same, D("0.001"), D("0.002"))
    assert count(store, "model_calls") == 1


# What a finished trial still counts for


def test_a_finished_trial_counts_what_it_cost_and_what_is_unknown(store, reviewer, paid) -> None:
    trial = paid()
    known = attempt(store, trial, "jon_snow", "0.01")
    unknown = attempt(store, trial, "grey_worm", "0.02")
    refusal = attempt(store, trial, "tyrion_lannister", "0.04")
    store.record_success(known, reply("jon_snow", actual_cost_usd=D("0.003")))
    store.record_uncertain(unknown, "timeout")
    store.record_failure(refusal, "rate_limited")  # Nobody said that it was free.
    store.fail_trial(trial, "role_failed")
    assert committed(store) == D("0.063")
    record = store.get_trial(trial, reviewer)
    assert (record.known_cost_usd, record.cost_is_complete) == (D("0.003"), False)


def test_corrections_replace_a_reservation_or_cost_and_count_once(store, paid) -> None:
    trial = paid()
    unknown = attempt(store, trial, "jon_snow", "0.02")
    store.record_uncertain(unknown, "timeout")
    store.fail_trial(trial, "role_failed")
    assert committed(store) == D("0.02")
    correction = uuid4()
    for _ in range(3):
        store.record_correction(correction, unknown, CallDetails(actual_cost_usd=D("0.005")))
    assert committed(store) == D("0.005")
    store.record_correction(uuid4(), unknown, CallDetails(actual_cost_usd=D("0.007")))
    assert committed(store) == D("0.007")
    store.record_correction(uuid4(), unknown, CallDetails(actual_cost_usd=0))
    assert committed(store) == 0


def test_a_charged_failure_and_a_late_reply_count_their_real_cost(store, paid) -> None:
    trial = paid()
    charged = attempt(store, trial, "jon_snow", "0.02")
    late = attempt(store, trial, "grey_worm", "0.02")
    details = CallDetails(actual_cost_usd=D("0.004"), http_status=200)
    store.record_failure(charged, "provider_unavailable", (), details)
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    assert committed(store) == D("0.024")
    with pytest.raises(TrialEnded):
        store.record_reply(late, Reply(text="late", actual_cost_usd=D("0.001")))
    assert committed(store) == D("0.005")


# A whole run


def test_a_run_reserves_every_attempt_and_records_its_cost(store, reviewer, start, case) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = start(reviewer, **PAID_SETUP, settings=QUICK)

    class Priced(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            return replace(answer, actual_cost_usd=D("0.002"))

    client = Priced(jon_snow=[malformed, None])
    asyncio.run(run_stored_trial(store, trial, case, client))
    record = store.get_trial(trial, reviewer)
    assert record.status == "completed"
    attempts = [a for role in record.roles for a in role.attempts]
    assert len(attempts) == 8
    assert all(D(0) < a.estimated_cost_usd < a.reserved_cost_usd for a in attempts)
    assert sum(a.reserved_cost_usd for a in attempts) < record.reserved_cost_usd
    assert attempts[0].requested_settings == {
        "max_output_tokens": 2000,
        "temperature": 0.7,
        "timeout_seconds": 90,
        "reasoning": None,
        "provider": "test-provider",
    }
    assert committed(store) == record.latest_known_cost_usd == D("0.016")


def test_a_refused_attempt_sends_nothing_and_ends_the_trial(store, reviewer, start, case) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = start(reviewer, **PAID_SETUP, settings=QUICK)
    set_budget(store.engine, D(0), 0, "Emergency stop")
    client = RecordingClient()
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "failed"
    assert client.requests == []
    record = store.get_trial(trial, reviewer)
    assert record.error_category == "budget_refused"
    assert {role.status for role in record.roles} == {"pending"}
    assert committed(store) == 0


def test_a_budget_that_runs_out_midway_keeps_the_answers(store, reviewer, start, case) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = start(reviewer, **PAID_SETUP, settings=QUICK)

    class Stopping(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            while len(self.requests) < 4:
                await asyncio.sleep(0.01)
            await asyncio.to_thread(set_budget, store.engine, D(0), 0, "Emergency stop")
            return answer

    client = Stopping(jon_snow=malformed)
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "failed"
    assert sorted(client.called()) == sorted(ADVOCATES)
    record = store.get_trial(trial, reviewer)
    assert record.error_category == "budget_refused"
    assert [role.status for role in record.roles[:4]] == ["failed", *["succeeded"] * 3]


def test_a_judges_prompt_that_outgrows_the_calculation_is_refused_before_it_is_sent(
    store, reviewer, start, case, most
) -> None:
    """R8A-06: the reservation is a calculation. Text that is escaped for the judges can outgrow it,
    so every attempt is calculated again with its real prompt."""
    set_budget(store.engine, D("3"), 5, "Test")
    trial = start(reviewer, **PAID_SETUP, settings=QUICK)

    async def symbols() -> str:
        argument = json.loads(valid_reply("jon_snow"))
        argument["doubt"] = "x" + "<" * 8000  # What fits in 2,000 tokens of four bytes.
        return json.dumps(argument)

    client = RecordingClient(**{role: symbols for role in ADVOCATES})  # Nobody reports a cost.
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "failed"
    record = store.get_trial(trial, reviewer)
    assert record.error_category == "budget_refused"
    attempts = [a for role in record.roles for a in role.attempts]
    assert len(attempts) == len(client.requests) < 7
    assert sum(a.reserved_cost_usd for a in attempts) <= record.reserved_cost_usd == most


# Asking beforehand


def test_a_refusal_can_be_foreseen(store, reviewer, start, most) -> None:
    assert refusal_for(store.engine, reviewer, most) == "no_budget"
    set_budget(store.engine, most, 1, "Room for one")
    assert refusal_for(store.engine, reviewer, most) is None
    assert refusal_for(store.engine, reviewer, most * 2) == "budget_exceeded"
    store.fail_trial(start(reviewer, **PAID_SETUP), "cancelled")
    assert refusal_for(store.engine, reviewer, most) == "trial_limit_reached"


# Rules that PostgreSQL enforces by itself


@pytest.fixture
def records(database) -> Records:
    return Records(database)


BUDGET = (
    "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note) VALUES (:l, 5, 'x')"
)


def test_plain_sql_cannot_start_an_uncovered_paid_trial(records) -> None:
    with rejected(REFUSED):
        records.trial(synthetic=False, reserved_cost_usd=1)
    records.run(BUDGET, l=1)
    with rejected(REFUSED):
        records.trial(synthetic=False)
    with rejected(REFUSED):
        records.trial(synthetic=False, reserved_cost_usd="1.00000001")
    records.trial(synthetic=False, reserved_cost_usd=1)
    with rejected("simulated_trials_cost_nothing"):
        records.trial(synthetic=True, reserved_cost_usd=1)


def test_plain_sql_cannot_add_an_uncovered_attempt(records) -> None:
    records.run(BUDGET, l=1)
    trial = records.trial_with_roles(synthetic=False, reserved_cost_usd=1)
    records.advance(trial, "running_advocates")
    with rejected(REFUSED):
        records.start_attempt(trial, "jon_snow")


@pytest.mark.parametrize("limit", ["-1", "NaN"])
def test_a_budget_is_a_real_amount(records, limit) -> None:
    with rejected("23514"):
        records.run(BUDGET, l=limit)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE inference_budgets SET limit_usd = 100",
        "DELETE FROM inference_budgets",
        "TRUNCATE inference_budgets",
    ],
)
def test_budget_changes_stay_on_record(records, sql) -> None:
    records.run(BUDGET, l=1)
    with rejected(IMMUTABLE):
        records.run(sql)


def test_reservations_cannot_be_changed_later(records) -> None:
    records.run(BUDGET, l=3)
    records.trial(synthetic=False, reserved_cost_usd=1)
    with rejected(IMMUTABLE):
        records.run("UPDATE trials SET reserved_cost_usd = 0")


# The command for the owner


def manage(monkeypatch, store, *arguments: str) -> int:
    monkeypatch.setenv("TRIBUNAL_DATABASE_URL", url(store.engine))
    return manage_budget.main(list(arguments))


def test_the_owner_sets_and_reads_the_budget(monkeypatch, capsys, store) -> None:
    assert manage(monkeypatch, store, "show") == 0
    assert "No budget is set" in capsys.readouterr().out
    assert manage(monkeypatch, store, "set", "1.00", "--daily-trials", "4", "--note", "Dev") == 0
    budget = read_budget(store.engine)
    assert (budget.limit_usd, budget.daily_trials_per_reviewer) == (D("1.00"), 4)
    capsys.readouterr()
    assert manage(monkeypatch, store, "show") == 0
    assert "$1.00" in capsys.readouterr().out


@pytest.mark.parametrize("amount", ["-1", "NaN", "lots", "Infinity"])
def test_a_strange_budget_is_refused(monkeypatch, store, amount) -> None:
    with pytest.raises(SystemExit):
        manage(monkeypatch, store, "set", "--note", "x", "--", amount)
    assert count(store, "inference_budgets") == 0


def test_the_owner_settles_an_unknown_cost(monkeypatch, capsys, store, paid) -> None:
    trial = paid()
    unknown = attempt(store, trial, "jon_snow", "0.02")
    store.record_uncertain(unknown, "timeout")
    store.fail_trial(trial, "role_failed")
    assert manage(monkeypatch, store, "show") == 0
    assert str(unknown) in capsys.readouterr().out
    assert manage(monkeypatch, store, "settle", str(unknown), "0.0051") == 0
    assert committed(store) == D("0.0051")
    capsys.readouterr()
    assert manage(monkeypatch, store, "show") == 0
    assert str(unknown) not in capsys.readouterr().out
