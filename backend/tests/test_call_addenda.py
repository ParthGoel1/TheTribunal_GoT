"""FR-09, FR-10, NFR-01, NFR-03; AC-11, AC-24: finished records stay as they were, and what is
learned later is added beside them."""

import asyncio
import json
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import Engine, text

from app.database import _alembic_config, upgrade
from app.execution import run_stored_trial
from app.journal import CallDetails, Reply
from app.pipeline import ModelRequest
from app.store import (
    InvalidTransition,
    RecordConflict,
    TrialEnded,
    TrialStore,
)
from tests.test_pipeline import ADVOCATES, JUDGES, QUICK, RecordingClient, valid_reply
from tests.test_schema import ALL, IMMUTABLE, INVALID_TRANSITION, MODEL, Records, rejected
from tests.test_store import count, reply
from tests.test_store_recovery import age, begin, complete, disconnect_everyone, role_of


def interrupted(store: TrialStore, trial: UUID) -> UUID:
    """End a trial while one call has no known outcome, and return that attempt."""
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    assert store.reconcile_trial(trial, calls_are_over=True) == "failed"
    return attempt


# The original record of a finished trial


@pytest.mark.parametrize(
    "change",
    [
        "status = 'received', response_text = 'late', error_category = NULL",
        "status = 'succeeded', response_text = 'late', error_category = NULL",
        "status = 'failed', error_category = 'x'",
        "actual_cost_usd = 1",
        "error_category = 'other'",
    ],
)
def test_an_attempt_never_changes_after_its_trial_ended(store, reviewer, start, change) -> None:
    trial = start(reviewer)
    interrupted(store, trial)
    before = store.get_trial(trial, reviewer)
    with pytest.raises(Exception, match="TB00|finished trial|rewritten"):
        with store.engine.begin() as connection:
            connection.execute(text(f"UPDATE model_calls SET {change}"))
    assert store.get_trial(trial, reviewer) == before


def test_an_uncertain_attempt_can_still_be_resolved_while_its_trial_runs(
    store, reviewer, start
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.record_uncertain(attempt, "timeout")
    store.record_reply(attempt, reply("jon_snow"))
    store.record_success(attempt, reply("jon_snow"))
    assert role_of(store, trial, reviewer).status == "succeeded"
    assert count(store, "call_addenda") == 0


# Late replies


def test_a_late_reply_is_kept_beside_the_original_outcome(store, reviewer, start) -> None:
    trial = start(reviewer)
    attempt = interrupted(store, trial)
    before = store.get_trial(trial, reviewer)
    late = Reply(text="late\x00 text", actual_cost_usd=Decimal("0.03"), output_tokens=9)
    for _ in range(2):  # The second is a repeat after an unclear commit.
        with pytest.raises(TrialEnded):
            store.record_reply(attempt, late)

    after = store.get_trial(trial, reviewer)
    assert (after.status, after.error_category) == (before.status, before.error_category)
    assert after.finished_at == before.finished_at
    [saved] = after.roles[0].attempts
    assert (saved.status, saved.original_text) == ("uncertain", None)
    assert saved.actual_cost_usd is None
    [addendum] = saved.addenda
    assert (addendum.source, addendum.original_text) == ("late_reply", late.text)
    assert (addendum.output_tokens, addendum.recorded_at > before.finished_at) == (9, True)
    assert after.roles[0].output is None

    with pytest.raises(RecordConflict):
        store.record_reply(attempt, Reply(text="something else"))
    assert count(store, "call_addenda") == 1


def test_a_cut_off_runner_saves_its_late_replies_and_sends_nothing_more(
    store, database, reviewer, start, case
) -> None:
    trial = start(reviewer, settings=QUICK)

    class Overtaken(RecordingClient):
        """The trial is settled by another process while all four calls are in progress."""

        async def complete(self, request: ModelRequest) -> Reply:
            answer = await super().complete(request)
            await asyncio.sleep(0.5)
            if request.role_id == "grey_worm":
                await asyncio.to_thread(disconnect_everyone, store)
                await asyncio.to_thread(age, store, 1000)
                settled = await asyncio.to_thread(TrialStore(database).reconcile_trial, trial)
                assert settled == "failed"
            else:
                await asyncio.sleep(1)
            return answer

    client = Overtaken()
    with pytest.raises(TrialEnded):
        asyncio.run(run_stored_trial(store, trial, case, client, save_delays=(0.05,) * 5))
    assert sorted(client.called()) == sorted(ADVOCATES)
    record = store.get_trial(trial, reviewer)
    assert (record.status, record.error_category) == ("failed", "interrupted")
    for role in record.roles[:4]:
        [attempt] = role.attempts
        assert (role.status, attempt.status) == ("uncertain", "uncertain")
        assert [a.original_text for a in attempt.addenda] == [valid_reply(role.role_id)]


# Cost corrections


def test_the_latest_correction_replaces_the_cost_and_never_adds_to_it(
    store, reviewer, start
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    known, unknown = begin(store, trial), begin(store, trial, "grey_worm")
    priced = reply("jon_snow", actual_cost_usd=Decimal("0.10"))
    store.record_reply(known, priced)
    store.record_success(known, priced)
    store.record_uncertain(unknown, "timeout")
    store.fail_trial(trial, "role_failed")
    record = store.get_trial(trial, reviewer)
    assert (record.known_cost_usd, record.cost_is_complete) == (Decimal("0.10"), False)
    assert (record.latest_known_cost_usd, record.latest_cost_is_complete) == (
        Decimal("0.10"),
        False,
    )

    first, second, other = uuid4(), uuid4(), uuid4()
    for _ in range(2):  # Repeating a correction changes nothing.
        store.record_correction(first, known, CallDetails(actual_cost_usd=Decimal("0.20")))
    store.record_correction(second, known, CallDetails(actual_cost_usd=Decimal("0.15")))
    store.record_correction(other, unknown, CallDetails(actual_cost_usd=0))
    store.record_correction(uuid4(), known, CallDetails(input_tokens=5))  # Says nothing of cost.

    record = store.get_trial(trial, reviewer)
    assert (record.known_cost_usd, record.cost_is_complete) == (Decimal("0.10"), False)
    assert (record.latest_known_cost_usd, record.latest_cost_is_complete) == (Decimal("0.15"), True)
    attempt = record.roles[0].attempts[0]
    assert (attempt.actual_cost_usd, attempt.latest_cost_usd) == (Decimal("0.10"), Decimal("0.15"))
    assert [a.actual_cost_usd for a in attempt.addenda] == [Decimal("0.20"), Decimal("0.15"), None]
    with store.engine.connect() as connection:
        total = connection.execute(text("SELECT sum(latest_cost_usd) FROM call_costs")).scalar_one()
    assert total == Decimal("0.15")


def test_corrections_must_say_something_and_may_not_contradict(store, reviewer, start) -> None:
    attempt = interrupted(store, start(reviewer))
    with pytest.raises(ValueError, match="Nothing"):
        store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=-1))
    correction = uuid4()
    store.record_correction(correction, attempt, CallDetails(actual_cost_usd=1))
    with pytest.raises(RecordConflict):
        store.record_correction(correction, attempt, CallDetails(actual_cost_usd=2))
    with pytest.raises(RecordConflict):
        store.record_correction(uuid4(), uuid4(), CallDetails(actual_cost_usd=2))
    assert count(store, "call_addenda") == 1


def test_a_call_in_progress_cannot_be_corrected(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    with pytest.raises(InvalidTransition):
        store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=1))


# Rules that PostgreSQL enforces by itself


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE call_addenda SET actual_cost_usd = 0",
        "DELETE FROM call_addenda",
        "TRUNCATE call_addenda",
    ],
)
def test_addenda_can_only_be_added(store, reviewer, start, sql) -> None:
    attempt = interrupted(store, start(reviewer))
    store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=1))
    with rejected(IMMUTABLE):
        Records(store.engine).run(sql)


@pytest.mark.parametrize(
    ("columns", "values"),
    [
        ("source, actual_cost_usd", "'provider_record', 'NaN'"),
        ("source, actual_cost_usd", "'provider_record', -1"),
        ("source, input_tokens", "'provider_record', -1"),
        ("source", "'provider_record'"),
        ("source, input_tokens", "'late_reply', 1"),
        ("source, response_text", "'provider_record', 'text'"),
        ("source, input_tokens", "'guess', 1"),
    ],
)
def test_unusable_addenda_are_refused(store, reviewer, start, columns, values) -> None:
    attempt = interrupted(store, start(reviewer))
    with rejected("23514"):
        Records(store.engine).run(
            f"INSERT INTO call_addenda (id, attempt_id, {columns}) VALUES (:i, :a, {values})",
            i=uuid4(),
            a=attempt,
        )


def test_a_late_reply_needs_a_finished_trial_and_an_attempt_without_one(
    store, reviewer, start
) -> None:
    records = Records(store.engine)
    insert = (
        "INSERT INTO call_addenda (id, attempt_id, source, response_text)"
        " VALUES (:i, :a, 'late_reply', 'x')"
    )
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.record_uncertain(attempt)
    with rejected(INVALID_TRANSITION):
        records.run(insert, i=uuid4(), a=attempt)
    store.fail_trial(trial, "role_failed")
    records.run(insert, i=uuid4(), a=attempt)

    finished = start(reviewer)
    complete(store, finished)
    accepted = role_of(store, finished, reviewer).accepted_attempt_id
    with rejected(INVALID_TRANSITION):
        records.run(insert, i=uuid4(), a=accepted)


def test_an_unusable_cost_is_refused_for_an_attempt_too(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    with rejected("23514"):
        Records(store.engine).run(
            "UPDATE model_calls SET status = 'received', response_text = 'x',"
            " finished_at = now(), actual_cost_usd = 'NaN' WHERE id = :i",
            i=attempt,
        )


# Records from before this migration


def test_older_records_survive_even_with_a_change_or_cost_that_is_refused_now(
    empty_database: Engine,
) -> None:
    config = _alembic_config()
    config.attributes["engine"] = empty_database
    command.upgrade(config, "0003")
    # Plain SQL, because today's application writes columns that didn't exist then.
    records, store = Records(empty_database), TrialStore(empty_database)
    reviewer = records.reviewer()
    configuration = {"allowlist_version": "synthetic-1", "assignments": dict.fromkeys(ALL, MODEL)}
    trial = records.trial_with_roles(
        reviewer=reviewer, model_configuration=json.dumps(configuration)
    )
    records.advance(trial, "running_advocates")
    failed = records.start_attempt(trial, "tyrion_lannister")
    records.end_attempt(failed, "failed")
    records.end_role(trial, "tyrion_lannister", "failed", failed)
    attempt = records.start_attempt(trial, "jon_snow")
    records.end_attempt(attempt, "uncertain")
    records.end_role(trial, "jon_snow", "uncertain", attempt)
    records.advance(trial, "failed")
    records.run(
        "UPDATE model_calls SET status = 'received', response_text = 'late',"
        " error_category = NULL, actual_cost_usd = 'NaN' WHERE id = :i",
        i=attempt,
    )
    tables = ("trials", "role_executions", "model_calls", "snapshots")

    # Later migrations add columns, so compare the ones that existed.
    columns = {
        name: ", ".join(
            row[0]
            for row in records.run(
                "SELECT column_name FROM information_schema.columns WHERE table_name = :t", t=name
            )
        )
        for name in tables
    }

    def content() -> list[list[str]]:
        return [
            sorted(map(repr, records.run(f"SELECT {columns[name]} FROM {name}"))) for name in tables
        ]

    before = content()
    upgrade(empty_database)
    assert content() == before
    record = store.get_trial(trial, reviewer)
    assert record.roles[0].attempts[0].original_text == "late"
    assert [role.status for role in record.roles[4:]] == ["pending"] * len(JUDGES)
    assert record.roles[1].attempts[0].addenda == ()
    # An older attempt can still be corrected.
    store.record_correction(uuid4(), attempt, CallDetails(actual_cost_usd=0.5))
    assert store.get_trial(trial, reviewer).roles[0].attempts[0].latest_cost_usd == Decimal("0.5")
