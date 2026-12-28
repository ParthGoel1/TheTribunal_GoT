"""FR-08, NFR-01, NFR-03; AC-09, AC-11, AC-18: the deadline applies when a call is really sent.

Recording an attempt can be slow. A call that no longer fits by then is not sent, and its record
says so (R8A-04). Anything that may have been sent still counts as possibly billed.
"""

import asyncio
from typing import Any

import pytest

from app.execution import run_stored_trial
from app.journal import CallDetails, MemoryJournal
from app.pipeline import Settings, conduct_trial
from app.store import RecordConflict, StorageUnavailable, TrialEnded, TrialStore
from tests.clients import browser, sign_in, url
from tests.test_budget import D, attempt, committed
from tests.test_execution import NO_DELAYS, FlakyStore
from tests.test_pipeline import DISTINCT, JUDGES, RecordingClient, malformed
from tests.test_retry_policy import Clock, clock  # noqa: F401
from tests.test_schema import Records, rejected
from tests.test_store_recovery import PAID_SETUP

pytestmark = pytest.mark.usefixtures("budget")
# A call takes 60 of 100 seconds, so 40 may pass before the last one is sent.
SETTINGS = Settings(deadline_seconds=100, timeout_seconds=60, concurrency=4)


class SlowJournal(MemoryJournal):
    """Recording an attempt of these roles takes some time."""

    def __init__(self, clock: Clock, seconds: float, roles: list[str], number: int = 1) -> None:  # noqa: F811
        super().__init__("seven_models", DISTINCT)
        self.clock, self.seconds, self.roles, self.number = clock, seconds, roles, number

    async def begin(self, request: Any) -> Any:
        started = await super().begin(request)
        if request.role_id in self.roles and started.number == self.number:
            self.clock.now += self.seconds
        return started


def conduct(case, client, journal) -> Any:
    asyncio.run(conduct_trial(case, DISTINCT, client, SETTINGS, journal))
    return journal.trial


def role_of(trial, role_id: str) -> Any:
    return next(role for role in trial.roles if role.role_id == role_id)


@pytest.mark.parametrize("role", ["jon_snow", "judge_a"])
def test_a_call_that_no_longer_fits_after_a_slow_save_is_not_sent(case, clock, role) -> None:  # noqa: F811
    client = RecordingClient()
    trial = conduct(case, client, SlowJournal(clock, 40.001, [role]))
    assert role not in client.called()
    ended = role_of(trial, role)
    assert (ended.status, ended.error.category) == ("failed", "not_sent")
    assert (trial.status, trial.error_category) == ("failed", "deadline_passed")


def test_a_call_that_still_just_fits_is_sent(case, clock) -> None:  # noqa: F811
    client = RecordingClient()
    assert conduct(case, client, SlowJournal(clock, 40, ["jon_snow"])).status == "completed"
    assert len(client.requests) == 7


def test_a_retry_that_no_longer_fits_is_not_sent(case, clock) -> None:  # noqa: F811
    client = RecordingClient(jon_snow=[malformed, None])
    trial = conduct(case, client, SlowJournal(clock, 41, ["jon_snow"], number=2))
    assert client.called().count("jon_snow") == 1
    assert [a.error.category for a in trial.roles[0].attempts] == ["invalid_output", "not_sent"]
    assert (trial.status, trial.error_category) == ("failed", "deadline_passed")
    assert not set(JUDGES) & set(client.called())


def test_calls_already_sent_still_finish(case, clock) -> None:  # noqa: F811
    client = RecordingClient()
    trial = conduct(case, client, SlowJournal(clock, 41, ["grey_worm"]))
    assert "grey_worm" not in client.called()
    assert {role_of(trial, role).status for role in client.called()} == {"succeeded"}


# Stored, paid trials


@pytest.fixture
def slow(store, clock) -> Any:  # noqa: F811
    """A store that records every attempt too late. Saving that it wasn't sent can fail."""

    def slow_store(times: int = 0, after_commit: bool = False) -> TrialStore:
        slow = FlakyStore(store.engine, "record_not_sent", times, after_commit)
        begin = slow.begin_attempt

        def begin_slowly(*arguments: Any) -> int:
            number = begin(*arguments)
            clock.now += 41
            return number

        slow.begin_attempt = begin_slowly
        return slow

    return slow_store


@pytest.fixture
def paid(reviewer, start) -> Any:
    return start(reviewer, **PAID_SETUP, settings=SETTINGS)


def execute_trial(store, trial, case, client) -> str:
    return asyncio.run(run_stored_trial(store, trial, case, client, NO_DELAYS))


def test_an_unsent_call_is_on_record_and_costs_nothing(slow, store, reviewer, case, paid) -> None:
    client = RecordingClient()
    assert execute_trial(slow(), paid, case, client) == "failed"
    assert client.requests == []
    record = store.get_trial(paid, reviewer)
    assert record.error_category == "deadline_passed"
    calls = [call for role in record.roles for call in role.attempts]
    assert calls
    for call in calls:
        assert (call.status, call.error_category) == ("failed", "not_sent")
        assert (call.latest_cost_usd, call.cost_status) == (0, "not_sent")
        assert call.reserved_cost_usd > 0, "what was planned stays on record"
        assert (call.http_status, call.returned_model) == (None, None)
    assert record.latest_cost_is_complete
    assert {role.status for role in record.roles} <= {"failed", "pending"}
    assert committed(store) == 0
    # Neither a restart nor reconciliation finds anything left to settle.
    assert store.interrupted_trials() == ()
    with browser(_app(store, case)) as client_page:
        sign_in(client_page, store, reviewer)
        shown = client_page.get(f"/api/trials/{paid}").json()
    [seen] = next(role for role in shown["roles"] if role["attempts"])["attempts"]
    assert seen["error"]["category"] == "not_sent"
    assert (D(seen["cost"]["usd"]), seen["cost"]["status"]) == (0, "not_sent")
    assert (D(shown["cost"]["known_usd"]), shown["cost"]["complete"]) == (0, True)


def _app(store, case) -> Any:
    from app.main import create_app

    return create_app(database_url=url(store.engine))


def test_repeating_the_record_after_a_lost_answer_changes_nothing(
    slow, store, reviewer, case, paid
) -> None:
    client = RecordingClient()
    assert execute_trial(slow(1, after_commit=True), paid, case, client) == "failed"
    assert client.requests == []
    assert committed(store) == 0


def test_an_unsent_call_whose_record_is_lost_counts_as_possibly_billed(
    slow, store, reviewer, case, paid
) -> None:
    """Nobody can tell it from a call that was sent just before a crash."""
    client = RecordingClient()
    with pytest.raises(StorageUnavailable):
        execute_trial(slow(99), paid, case, client)
    assert client.requests == []
    assert store.reconcile_trial(paid, calls_are_over=True) == "failed"
    calls = [c for role in store.get_trial(paid, reviewer).roles for c in role.attempts]
    assert calls and {call.status for call in calls} == {"uncertain"}
    assert committed(store) == sum(call.reserved_cost_usd for call in calls) > 0


def test_cancelling_while_an_attempt_is_recorded_sends_nothing(store, reviewer, case, paid) -> None:
    client = RecordingClient()

    async def run_and_cancel() -> None:
        recorded = asyncio.Event()
        loop = asyncio.get_running_loop()
        watched = TrialStore(store.engine)
        begin = watched.begin_attempt

        def begin_and_tell(*arguments: Any) -> int:
            number = begin(*arguments)
            loop.call_soon_threadsafe(task.cancel)
            loop.call_soon_threadsafe(recorded.set)
            return number

        watched.begin_attempt = begin_and_tell
        task = asyncio.create_task(run_stored_trial(watched, paid, case, client, NO_DELAYS))
        await recorded.wait()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run_and_cancel())
    sent = set(client.called())
    assert store.reconcile_trial(paid, calls_are_over=True) == "failed"
    record = store.get_trial(paid, reviewer)
    calls = [c for role in record.roles for c in role.attempts]
    assert calls and "not_sent" not in {call.error_category for call in calls}
    assert sent <= {role.role_id for role in record.roles if role.attempts}
    assert committed(store) == sum(call.reserved_cost_usd for call in calls)


# What the record may say


def test_only_a_call_that_is_still_waiting_can_be_recorded_as_unsent(store, paid) -> None:
    store.advance_trial(paid, "running_advocates")
    first = attempt(store, paid, "jon_snow", "0.002")
    store.record_not_sent(first)
    store.record_not_sent(first)
    doubtful = attempt(store, paid, "grey_worm", "0.002")
    store.record_uncertain(doubtful, "timeout")
    with pytest.raises(RecordConflict):
        store.record_not_sent(doubtful)
    failed = attempt(store, paid, "tyrion_lannister", "0.002")
    store.record_failure(failed, "rate_limited")
    with pytest.raises(RecordConflict):
        store.record_not_sent(failed)


def test_a_call_settled_elsewhere_stays_possibly_billed(store, paid) -> None:
    store.advance_trial(paid, "running_advocates")
    late = attempt(store, paid, "jon_snow", "0.002")
    assert store.reconcile_trial(paid, calls_are_over=True) == "failed"
    with pytest.raises(TrialEnded):
        store.record_not_sent(late)
    assert committed(store) == D("0.002")


def test_a_charge_that_appears_all_the_same_is_counted(store, paid) -> None:
    from uuid import uuid4

    store.advance_trial(paid, "running_advocates")
    unsent = attempt(store, paid, "jon_snow", "0.002")
    store.record_not_sent(unsent)
    store.fail_trial(paid, "deadline_passed")
    assert committed(store) == 0
    store.record_correction(uuid4(), unsent, CallDetails(actual_cost_usd=D("0.004")))
    assert committed(store) == D("0.004")


UNSENT = (
    "UPDATE model_calls SET status = 'failed', error_category = 'not_sent', finished_at = now()"
)


@pytest.mark.parametrize(
    "claim",
    [
        "",
        ", actual_cost_usd = 0.001",
        ", actual_cost_usd = 0, http_status = 200",
        ", actual_cost_usd = 0, response_text = 'text'",
        ", actual_cost_usd = 0, output_tokens = 1",
        ", actual_cost_usd = 0, provider_request_id = 'gen-1'",
    ],
)
def test_plain_sql_cannot_call_an_answered_call_unsent(database, claim) -> None:
    records = Records(database)
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    with rejected("unsent_calls_have_nothing_to_report"):
        records.run(UNSENT + claim)


def test_plain_sql_cannot_make_a_doubtful_call_free(database) -> None:
    records = Records(database)
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    records.run(
        "UPDATE model_calls SET status = 'uncertain', error_category = 'timeout',"
        " finished_at = now()"
    )
    with rejected("TB001"):
        records.run(UNSENT + ", actual_cost_usd = 0")
