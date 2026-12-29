"""FR-04, FR-08, FR-18, FR-19; AC-22, AC-24 (part): rules PostgreSQL enforces by itself.

These tests use plain SQL, so they hold even if application code has a bug.
"""

import hashlib
import json
import uuid
from typing import Any

import pytest
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app.database import upgrade
from app.roles import ROLES

ALL = [role.id for role in ROLES]
ADVOCATES, JUDGES = ALL[:4], ALL[4:]
MODEL = "synthetic/model-1"


class Records:
    """Writes records with SQL, one committed transaction per statement."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def run(self, sql: str, **values: Any) -> list[Any]:
        with self.engine.begin() as connection:
            result = connection.execute(text(sql), values)
            return list(result) if result.returns_rows else []

    def value(self, sql: str, **values: Any) -> Any:
        return self.run(sql, **values)[0][0]

    def reviewer(self) -> uuid.UUID:
        return self.value(
            "INSERT INTO reviewers (id, label, role) VALUES (:id, 'R', 'reviewer') RETURNING id",
            id=uuid.uuid4(),
        )

    def snapshot(self, content: bytes = b"content") -> str:
        digest = hashlib.sha256(content).hexdigest()
        self.run(
            "INSERT INTO snapshots (content_hash, content) VALUES (:h, :c) ON CONFLICT DO NOTHING",
            h=digest,
            c=content,
        )
        return digest

    def trial(self, reviewer: uuid.UUID | None = None, **changes: Any) -> uuid.UUID:
        values = {
            "id": uuid.uuid4(),
            "reviewer_id": reviewer or self.reviewer(),
            "snapshot_hash": self.snapshot(),
            "mode": "single_model",
            "model_configuration": json.dumps({"assignments": dict.fromkeys(ALL, MODEL)}),
            "synthetic": True,
        } | changes
        columns, names = ", ".join(values), ", ".join(f":{name}" for name in values)
        self.run(f"INSERT INTO trials ({columns}) VALUES ({names})", **values)
        return values["id"]

    def trial_with_roles(self, **changes: Any) -> uuid.UUID:
        trial = self.trial(**changes)
        for role in ALL:
            self.run(
                "INSERT INTO role_executions (trial_id, role_id, model) VALUES (:t, :r, :m)",
                t=trial,
                r=role,
                m=MODEL,
            )
        return trial

    def advance(self, trial: uuid.UUID, status: str) -> None:
        finished = status in {"completed", "completed_recovered", "failed"}
        self.run(
            "UPDATE trials SET status = :s, error_category = :e,"
            " finished_at = CASE WHEN :f THEN now() END WHERE id = :t",
            s=status,
            e="role_failed" if status == "failed" else None,
            f=finished,
            t=trial,
        )

    def start_attempt(self, trial: uuid.UUID, role: str, number: int = 1) -> uuid.UUID:
        self.run(
            "UPDATE role_executions SET status = 'running', error_category = NULL,"
            " finished_at = NULL WHERE trial_id = :t AND role_id = :r",
            t=trial,
            r=role,
        )
        return self.add_attempt(trial, role, number)

    def add_attempt(self, trial: uuid.UUID, role: str, number: int) -> uuid.UUID:
        return self.value(
            "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model)"
            " VALUES (:i, :t, :r, :n, :m) RETURNING id",
            i=uuid.uuid4(),
            t=trial,
            r=role,
            n=number,
            m=MODEL,
        )

    def end_attempt(self, attempt: uuid.UUID, status: str) -> None:
        self.run(
            "UPDATE model_calls SET status = :s, finished_at = now(),"
            " response_text = CASE WHEN :s = 'succeeded' THEN '{}' END,"
            " error_category = CASE WHEN :s = 'failed' THEN 'timeout' END WHERE id = :i",
            s=status,
            i=attempt,
        )

    def end_role(self, trial: uuid.UUID, role: str, status: str, attempt: uuid.UUID) -> None:
        self.run(
            "UPDATE role_executions SET status = :s, finished_at = now(),"
            " output = CASE WHEN :s = 'succeeded' THEN '{\"a\": 1}'::jsonb END,"
            " accepted_attempt_id = CASE WHEN :s = 'succeeded' THEN CAST(:a AS uuid) END,"
            " error_category = CASE WHEN :s = 'failed' THEN 'timeout' END"
            " WHERE trial_id = :t AND role_id = :r",
            s=status,
            a=attempt,
            t=trial,
            r=role,
        )

    def succeed(self, trial: uuid.UUID, *roles: str) -> None:
        for role in roles:
            attempt = self.start_attempt(trial, role)
            self.end_attempt(attempt, "succeeded")
            self.end_role(trial, role, "succeeded", attempt)


@pytest.fixture
def records(database: Engine) -> Records:
    return Records(database)


def rejected(code: str) -> Any:
    """Expect PostgreSQL to refuse with this SQLSTATE or constraint name."""

    class Rejected:
        def __enter__(self) -> None:
            pass

        def __exit__(self, _type: Any, error: BaseException | None, _trace: Any) -> bool:
            if error is None:
                pytest.fail(f"PostgreSQL accepted a change that should fail with {code}")
            if not isinstance(error, DBAPIError):
                return False
            diagnostics = error.orig.diag
            assert code in (diagnostics.sqlstate, diagnostics.constraint_name), str(error.orig)
            return True

    return Rejected()


INVALID_TRANSITION, IMMUTABLE = "TB001", "TB002"


# Migrations


def test_migrations_build_a_new_database_and_can_be_repeated(empty_database: Engine) -> None:
    upgrade(empty_database)
    upgrade(empty_database)
    with empty_database.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == "0009"
        tables = set(connection.execute(text(TABLE_NAMES)).scalars())
    assert tables == {
        "access_codes",
        "alembic_version",
        "call_addenda",
        "human_judgments",
        "inference_budgets",
        "model_calls",
        "reviewers",
        "role_executions",
        "sessions",
        "snapshots",
        "trials",
    }


TABLE_NAMES = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"


# Ownership and identity


def test_trial_needs_an_existing_reviewer_and_snapshot(records: Records) -> None:
    with rejected("23503"):
        records.trial(reviewer=uuid.uuid4())
    with rejected("23503"):
        records.trial(snapshot_hash="0" * 64)


def test_trial_identifier_is_unique(records: Records) -> None:
    trial = records.trial()
    with rejected("trials_pkey"):
        records.trial(id=trial)


def test_reviewer_with_trials_cannot_be_deleted(records: Records) -> None:
    reviewer = records.reviewer()
    records.trial(reviewer)
    with rejected("23503"):
        records.run("DELETE FROM reviewers WHERE id = :r", r=reviewer)


def test_human_judgment_must_belong_to_the_trial_owner(records: Records) -> None:
    owner, other = records.reviewer(), records.reviewer()
    trial = records.trial_with_roles(reviewer=owner)
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES)
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES)
    records.advance(trial, "completed")
    insert = "INSERT INTO human_judgments (trial_id, reviewer_id, verdict) VALUES (:t, :r, :v)"
    with rejected("23503"):
        records.run(insert, t=trial, r=other, v="UNDECIDED")
    with rejected("23514"):
        records.run(insert, t=trial, r=owner, v="MAYBE")
    records.run(insert, t=trial, r=owner, v="UNDECIDED")


# One active trial per reviewer


def test_second_active_trial_is_refused(records: Records) -> None:
    reviewer = records.reviewer()
    records.trial(reviewer)
    with rejected("one_active_trial_per_reviewer"):
        records.trial(reviewer)


def test_other_reviewers_and_finished_trials_do_not_block(records: Records) -> None:
    reviewer = records.reviewer()
    trial = records.trial(reviewer)
    records.trial(records.reviewer())
    records.advance(trial, "failed")
    records.trial(reviewer)


# Immutable records


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE snapshots SET content = 'other'",
        "UPDATE snapshots SET created_at = now() + interval '1 day'",
        "DELETE FROM snapshots",
        "TRUNCATE snapshots CASCADE",
    ],
)
def test_snapshots_cannot_be_changed(records: Records, sql: str) -> None:
    records.snapshot()
    with rejected(IMMUTABLE):
        records.run(sql)


def test_snapshot_hash_must_match_its_content(records: Records) -> None:
    with rejected("snapshot_hash_matches"):
        records.run("INSERT INTO snapshots (content_hash, content) VALUES (repeat('a', 64), 'x')")


@pytest.mark.parametrize(
    "change",
    [
        "reviewer_id = (SELECT id FROM reviewers WHERE label = 'Other')",
        "mode = 'seven_models'",
        "model_configuration = '{}'",
        "synthetic = false",
        "recovery_allowed = true",
        "created_at = now() + interval '1 day'",
    ],
)
def test_trial_setup_cannot_be_changed(records: Records, change: str) -> None:
    records.trial()
    records.run(
        "INSERT INTO reviewers (id, label, role) VALUES (:i, 'Other', 'reviewer')", i=uuid.uuid4()
    )
    with rejected(IMMUTABLE):
        records.run(f"UPDATE trials SET {change}")


@pytest.mark.parametrize("table", ["trials", "role_executions", "model_calls"])
def test_history_cannot_be_deleted(records: Records, table: str) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    with rejected(IMMUTABLE):
        records.run(f"DELETE FROM {table}")
    with rejected(IMMUTABLE):
        records.run(f"TRUNCATE {table} CASCADE")


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE role_executions SET output = '{\"a\": 2}' WHERE role_id = 'jon_snow'",
        "UPDATE role_executions SET status = 'running', output = NULL,"
        " accepted_attempt_id = NULL WHERE role_id = 'jon_snow'",
        "UPDATE model_calls SET response_text = 'changed'",
        "UPDATE model_calls SET actual_cost_usd = 0",
        "UPDATE model_calls SET status = 'failed', error_category = 'x'",
    ],
)
def test_completed_output_cannot_be_changed(records: Records, sql: str) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.succeed(trial, "jon_snow")
    with rejected(IMMUTABLE):
        records.run(sql)


# Trial lifecycle


@pytest.mark.parametrize(
    "status", ["running_judges", "completed", "completed_recovered", "unknown"]
)
def test_queued_trial_cannot_skip_stages(records: Records, status: str) -> None:
    trial = records.trial_with_roles()
    with rejected(INVALID_TRANSITION):
        records.advance(trial, status)


def test_trial_must_begin_queued(records: Records) -> None:
    with rejected(INVALID_TRANSITION):
        records.trial(status="running_advocates")


def test_full_lifecycle_requires_every_result(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES[:3])
    with rejected(INVALID_TRANSITION):
        records.advance(trial, "running_judges")
    records.succeed(trial, ADVOCATES[3])
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES[:2])
    with rejected(INVALID_TRANSITION):
        records.advance(trial, "completed")
    records.succeed(trial, JUDGES[2])
    with rejected(INVALID_TRANSITION):
        records.advance(trial, "completed_recovered")
    records.advance(trial, "completed")


@pytest.mark.parametrize("status", ["queued", "running_advocates", "completed"])
def test_finished_trial_cannot_restart(records: Records, status: str) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "failed")
    with rejected(INVALID_TRANSITION):
        records.advance(trial, status)


def test_failed_trial_needs_a_reason_and_an_end_time(records: Records) -> None:
    trial = records.trial_with_roles()
    with rejected("23514"):
        records.run("UPDATE trials SET status = 'failed' WHERE id = :t", t=trial)


def test_trial_cannot_fail_while_a_role_is_still_running(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.start_attempt(trial, "jon_snow")
    with rejected(INVALID_TRANSITION):
        records.advance(trial, "failed")


def test_only_completed_trials_can_be_published(records: Records) -> None:
    trial = records.trial_with_roles()
    with rejected("only_completed_trials_are_published"):
        records.run("UPDATE trials SET published_at = now() WHERE id = :t", t=trial)
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES)
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES)
    records.advance(trial, "completed")
    records.run("UPDATE trials SET published_at = now() WHERE id = :t", t=trial)
    records.run("UPDATE trials SET published_at = NULL WHERE id = :t", t=trial)


# Role executions and attempts


def test_judge_cannot_run_during_the_advocate_stage(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    with rejected(INVALID_TRANSITION):
        records.start_attempt(trial, "judge_a")


def test_role_and_attempt_must_use_the_assigned_model(records: Records) -> None:
    trial = records.trial()
    with rejected(IMMUTABLE):
        records.run(
            "INSERT INTO role_executions (trial_id, role_id, model)"
            " VALUES (:t, 'jon_snow', 'substitute')",
            t=trial,
        )


def test_attempt_cannot_substitute_another_model(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.run("UPDATE role_executions SET status = 'running' WHERE role_id = 'jon_snow'")
    with rejected(IMMUTABLE):
        records.run(
            "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model)"
            " VALUES (:i, :t, 'jon_snow', 1, 'substitute')",
            i=uuid.uuid4(),
            t=trial,
        )


def test_duplicate_role_execution_is_refused(records: Records) -> None:
    trial = records.trial_with_roles()
    with rejected("role_executions_pkey"):
        records.run(
            "INSERT INTO role_executions (trial_id, role_id, model) VALUES (:t, 'judge_a', :m)",
            t=trial,
            m=MODEL,
        )


def test_failed_role_can_be_tried_again_while_others_keep_their_output(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.succeed(trial, "grey_worm")
    first = records.start_attempt(trial, "jon_snow")
    records.end_attempt(first, "failed")
    records.end_role(trial, "jon_snow", "failed", first)
    second = records.start_attempt(trial, "jon_snow", number=2)
    records.end_attempt(second, "succeeded")
    records.end_role(trial, "jon_snow", "succeeded", second)
    rows = records.run("SELECT role_id, output FROM role_executions WHERE output IS NOT NULL")
    assert dict(map(tuple, rows)) == {"grey_worm": {"a": 1}, "jon_snow": {"a": 1}}
    statuses = records.run(
        "SELECT status FROM model_calls WHERE role_id = 'jon_snow' ORDER BY attempt_number"
    )
    assert [row[0] for row in statuses] == ["failed", "succeeded"]


@pytest.mark.parametrize("state", ["pending", "uncertain"])
def test_unresolved_attempt_blocks_another_one(records: Records, state: str) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    if state == "uncertain":
        records.end_attempt(attempt, "uncertain")
    with rejected("one_unresolved_attempt_per_role"):
        records.add_attempt(trial, "jon_snow", 2)


def test_attempt_number_cannot_repeat(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    records.end_attempt(records.start_attempt(trial, "jon_snow"), "failed")
    with rejected("one_row_per_attempt_number"):
        records.add_attempt(trial, "jon_snow", 1)


def test_role_cannot_succeed_with_an_attempt_that_did_not(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    records.end_attempt(attempt, "failed")
    with rejected(INVALID_TRANSITION):
        records.end_role(trial, "jon_snow", "succeeded", attempt)


def test_role_cannot_accept_an_attempt_from_another_role(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    other = records.start_attempt(trial, "grey_worm")
    records.end_attempt(other, "succeeded")
    mine = records.start_attempt(trial, "jon_snow")
    records.end_attempt(mine, "failed")
    with rejected("accepted_attempt_belongs_to_role"):
        records.end_role(trial, "jon_snow", "succeeded", other)


def test_role_cannot_fail_while_its_attempt_is_unresolved(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    with rejected(INVALID_TRANSITION):
        records.end_role(trial, "jon_snow", "failed", attempt)


def test_costs_and_usage_cannot_be_negative(records: Records) -> None:
    trial = records.trial_with_roles()
    records.advance(trial, "running_advocates")
    attempt = records.start_attempt(trial, "jon_snow")
    for column in ("actual_cost_usd", "input_tokens", "output_tokens", "latency_ms"):
        with rejected("23514"):
            records.run(
                f"UPDATE model_calls SET status = 'uncertain', finished_at = now(), {column} = -1"
                " WHERE id = :i",
                i=attempt,
            )


def test_failed_statement_rolls_back_the_whole_transaction(database: Engine) -> None:
    records = Records(database)
    reviewer = records.reviewer()

    def start_with_a_bad_role(connection: Connection) -> None:
        connection.execute(
            text(
                "INSERT INTO trials (id, reviewer_id, snapshot_hash, mode, model_configuration,"
                " synthetic) VALUES (:i, :r, :s, 'single_model', '{}', true)"
            ),
            {"i": (trial := uuid.uuid4()), "r": reviewer, "s": snapshot},
        )
        connection.execute(
            text("INSERT INTO role_executions (trial_id, role_id, model) VALUES (:t, 'x', 'm')"),
            {"t": trial},
        )

    snapshot = records.snapshot()
    with rejected(IMMUTABLE), database.begin() as connection:
        start_with_a_bad_role(connection)
    assert records.value("SELECT count(*) FROM trials") == 0
