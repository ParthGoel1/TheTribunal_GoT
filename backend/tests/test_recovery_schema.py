"""FR-08, FR-10, FR-19, NFR-03; AC-17, AC-18, AC-23, AC-24 (part): rules added by migration 0002.

Plain SQL, like test_schema.py, so they hold even if application code has a bug.
"""

import json
import uuid
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Engine

from app.database import _alembic_config, upgrade
from tests.test_schema import (
    ADVOCATES,
    ALL,
    IMMUTABLE,
    INVALID_TRANSITION,
    JUDGES,
    Records,
    rejected,
)


@pytest.fixture
def records(database: Engine) -> Records:
    return Records(database)


def complete(records: Records, trial: uuid.UUID) -> None:
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES)
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES)
    records.advance(trial, "completed")


def accepted_attempt(records: Records, trial: uuid.UUID, role: str = "jon_snow") -> uuid.UUID:
    return records.value(
        "SELECT accepted_attempt_id FROM role_executions WHERE trial_id = :t AND role_id = :r",
        t=trial,
        r=role,
    )


def recover(records: Records, trial: uuid.UUID, source: uuid.UUID, output: str = '{"a": 1}'):
    records.run(
        "UPDATE role_executions SET status = 'recovered', output = CAST(:o AS jsonb),"
        " recovered_from_attempt_id = :s, error_category = NULL, finished_at = now()"
        " WHERE trial_id = :t AND role_id = 'jon_snow'",
        o=output,
        s=source,
        t=trial,
    )


def failed_role(records: Records, reviewer: uuid.UUID, **changes: Any) -> uuid.UUID:
    """A running trial, open to recovery, whose first advocate has failed."""
    trial = records.trial_with_roles(reviewer=reviewer, **({"recovery_allowed": True} | changes))
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    records.end_attempt(attempt, "failed")
    records.end_role(trial, "jon_snow", "failed", attempt)
    return trial


# Migration


def test_existing_records_survive_the_migration(empty_database: Engine) -> None:
    config = _alembic_config()
    config.attributes["engine"] = empty_database
    command.upgrade(config, "0001")
    records = Records(empty_database)
    trial = records.trial_with_roles()
    complete(records, trial)
    before = records.run("SELECT * FROM role_executions ORDER BY role_id")

    upgrade(empty_database)
    assert records.run("SELECT * FROM role_executions ORDER BY role_id") == before
    assert records.value("SELECT count(*) FROM model_calls WHERE response_text = '{}'") == 7
    assert records.value("SELECT version_num FROM alembic_version") == "0009"


# One active paid trial across all reviewers


def test_second_active_paid_trial_is_refused_for_any_reviewer(records: Records) -> None:
    records.run(
        "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note)"
        " VALUES (100, 5, 'Test')"
    )
    paid = {"synthetic": False, "reserved_cost_usd": 1}
    first = records.trial(**paid)
    with rejected("one_active_paid_trial"):
        records.trial(**paid)
    records.trial(synthetic=True)
    records.advance(first, "failed")
    records.trial(**paid)


# Attempts


def test_a_role_gets_at_most_two_attempts(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    for number in (1, 2):
        attempt = records.start_attempt(trial, "jon_snow", number)
        records.end_attempt(attempt, "failed")
        records.end_role(trial, "jon_snow", "failed", attempt)
    with rejected("one_retry_per_role"):
        records.start_attempt(trial, "jon_snow", 3)


def receive(records: Records, attempt: uuid.UUID) -> None:
    records.run(
        "UPDATE model_calls SET status = 'received', response_text = 'reply',"
        " actual_cost_usd = 0.5, finished_at = now() WHERE id = :i",
        i=attempt,
    )


def test_a_reply_is_saved_before_its_validation_and_then_never_changes(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    receive(records, attempt)
    for change in ("response_text = 'other'", "actual_cost_usd = 0", "finished_at = now()"):
        with rejected(IMMUTABLE):
            records.run(f"UPDATE model_calls SET status = 'failed', error_category = 'x', {change}")
    for status in ("pending", "uncertain"):
        with rejected(INVALID_TRANSITION):
            records.run("UPDATE model_calls SET status = :s", s=status)
    records.run("UPDATE model_calls SET status = 'failed', error_category = 'invalid_output'")


def test_a_received_reply_still_blocks_another_call(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    receive(records, attempt)
    with rejected("one_unresolved_attempt_per_role"):
        records.add_attempt(trial, "jon_snow", 2)
    with rejected(INVALID_TRANSITION):
        records.end_role(trial, "jon_snow", "failed", attempt)


def test_a_received_attempt_needs_a_reply(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    with rejected("23514"):
        records.run("UPDATE model_calls SET status = 'received', finished_at = now()")


def test_an_uncertain_attempt_can_say_why(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    records.run(
        "UPDATE model_calls SET status = 'uncertain', error_category = 'timeout',"
        " finished_at = now()"
    )


# Reused arguments


@pytest.mark.parametrize("state", ["failed", "uncertain"])
def test_argument_can_be_reused_from_the_same_reviewers_earlier_trial(
    records: Records, state: str
) -> None:
    reviewer = records.reviewer()
    source = records.trial_with_roles(reviewer=reviewer)
    complete(records, source)
    if state == "failed":
        trial = failed_role(records, reviewer)
    else:
        trial = records.trial_with_roles(reviewer=reviewer, recovery_allowed=True)
        records.advance(trial, "running_advocates")
        attempt = records.start_attempt(trial, "jon_snow")
        records.end_attempt(attempt, "uncertain")
        records.end_role(trial, "jon_snow", "uncertain", attempt)
    recover(records, trial, accepted_attempt(records, source))
    records.succeed(trial, *ADVOCATES[1:])
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES)
    with rejected(INVALID_TRANSITION):
        records.advance(trial, "completed")
    records.advance(trial, "completed_recovered")


def test_reuse_needs_the_reviewers_choice(records: Records) -> None:
    reviewer = records.reviewer()
    source = records.trial_with_roles(reviewer=reviewer)
    complete(records, source)
    trial = failed_role(records, reviewer, recovery_allowed=False)
    with rejected(INVALID_TRANSITION):
        recover(records, trial, accepted_attempt(records, source))


def test_reused_argument_must_be_an_exact_copy(records: Records) -> None:
    reviewer = records.reviewer()
    source = records.trial_with_roles(reviewer=reviewer)
    complete(records, source)
    trial = failed_role(records, reviewer)
    with rejected(IMMUTABLE):
        recover(records, trial, accepted_attempt(records, source), output='{"a": 2}')


@pytest.mark.parametrize(
    "difference", ["reviewer", "snapshot", "model", "role", "unfinished", "recovered"]
)
def test_incompatible_sources_are_refused(records: Records, difference: str) -> None:
    reviewer = records.reviewer()
    owner = records.reviewer() if difference == "reviewer" else reviewer
    source = records.trial_with_roles(reviewer=owner)
    complete(records, source)
    attempt = accepted_attempt(records, source, "grey_worm" if difference == "role" else "jon_snow")
    changes: dict[str, Any] = {}
    if difference == "snapshot":
        changes["snapshot_hash"] = records.snapshot(b"another case")
    if difference == "model":
        attempt = other_model_source(records, reviewer)
    if difference == "unfinished":
        unfinished = records.trial_with_roles(reviewer=reviewer)
        records.advance(unfinished, "running_advocates")
        records.succeed(unfinished, "jon_snow")
        records.advance(unfinished, "failed")
        attempt = accepted_attempt(records, unfinished)
    if difference == "recovered":
        # A trial that reused an argument is not itself a source, even for its fresh roles.
        middle = failed_role(records, reviewer)
        recover(records, middle, attempt)
        records.succeed(middle, *ADVOCATES[1:])
        records.advance(middle, "running_judges")
        records.succeed(middle, *JUDGES)
        records.advance(middle, "completed_recovered")
        trial = records.trial_with_roles(reviewer=reviewer, recovery_allowed=True)
        records.advance(trial, "running_advocates")
        failed = records.start_attempt(trial, "grey_worm")
        records.end_attempt(failed, "failed")
        records.end_role(trial, "grey_worm", "failed", failed)
        with rejected(IMMUTABLE):
            records.run(
                "UPDATE role_executions SET status = 'recovered', output = '{\"a\": 1}',"
                " recovered_from_attempt_id = :s, error_category = NULL"
                " WHERE trial_id = :t AND role_id = 'grey_worm'",
                s=accepted_attempt(records, middle, "grey_worm"),
                t=trial,
            )
        return
    trial = failed_role(records, reviewer, **changes)
    with rejected(IMMUTABLE):
        recover(records, trial, attempt)


def other_model_source(records: Records, reviewer: uuid.UUID) -> uuid.UUID:
    """An accepted argument from a finished trial that used a different model."""
    model = "synthetic/model-2"
    configuration = json.dumps({"assignments": dict.fromkeys(ALL, model)})
    trial = records.trial(reviewer, model_configuration=configuration)
    for role in ALL:
        records.run(
            "INSERT INTO role_executions (trial_id, role_id, model) VALUES (:t, :r, :m)",
            t=trial,
            r=role,
            m=model,
        )
    for stage, roles in (("running_advocates", ADVOCATES), ("running_judges", JUDGES)):
        records.advance(trial, stage)
        for role in roles:
            records.run(
                "UPDATE role_executions SET status = 'running'"
                " WHERE trial_id = :t AND role_id = :r",
                t=trial,
                r=role,
            )
            attempt = records.value(
                "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model)"
                " VALUES (:i, :t, :r, 1, :m) RETURNING id",
                i=uuid.uuid4(),
                t=trial,
                r=role,
                m=model,
            )
            records.end_attempt(attempt, "succeeded")
            records.end_role(trial, role, "succeeded", attempt)
    records.advance(trial, "completed")
    return accepted_attempt(records, trial)


def test_a_judgment_is_never_reused(records: Records) -> None:
    reviewer = records.reviewer()
    source = records.trial_with_roles(reviewer=reviewer)
    complete(records, source)
    trial = records.trial_with_roles(reviewer=reviewer, recovery_allowed=True)
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES)
    records.advance(trial, "running_judges")
    attempt = records.start_attempt(trial, "judge_a")
    records.end_attempt(attempt, "failed")
    records.end_role(trial, "judge_a", "failed", attempt)
    with rejected("23514"):
        records.run(
            "UPDATE role_executions SET status = 'recovered', output = '{\"a\": 1}',"
            " recovered_from_attempt_id = :s, error_category = NULL"
            " WHERE trial_id = :t AND role_id = 'judge_a'",
            s=accepted_attempt(records, source, "judge_a"),
            t=trial,
        )
