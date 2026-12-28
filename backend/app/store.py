"""Durable trial records in PostgreSQL.

Each method is one transaction: it either saves everything or nothing. The database itself
enforces state changes, ownership and the single active trial (see migrations/versions), so
this module mainly translates between those rules and the application.

The order for a model call is: begin_attempt, make the call, then record its outcome. If saving
the outcome fails, call the same record method again with the same attempt; never call the model
again to get a result that may already have been paid for.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, Row, text
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

from app.case_assets import Case
from app.contracts import (
    AdvocateResult,
    JudgeResult,
    parse_advocate_result,
    parse_judge_result,
)
from app.issues import Issue
from app.model_config import Allowlist, Mode, configuration_issues
from app.pipeline import ConfigurationInvalid, Settings
from app.roles import ROLES
from app.snapshots import Snapshot, snapshot_trial

ACTIVE = "('queued', 'running_advocates', 'running_judges')"
PARSERS = {
    role.id: parse_advocate_result if role.kind == "advocate" else parse_judge_result
    for role in ROLES
}

TrialStatus = Literal[
    "queued",
    "running_advocates",
    "running_judges",
    "completed",
    "completed_recovered",
    "failed",
]
RoleStatus = Literal["pending", "running", "succeeded", "recovered", "failed", "uncertain"]
AttemptStatus = Literal["pending", "succeeded", "failed", "uncertain"]


class StoreError(Exception):
    """A record could not be read or saved."""


class StorageUnavailable(StoreError):
    """PostgreSQL could not be reached. A write in progress may or may not have been saved."""


class TrialNotFound(StoreError):
    """No such trial, or it belongs to someone else. Callers must not distinguish the two."""


class ReviewerNotAllowed(StoreError):
    """The reviewer is unknown or revoked."""


class ActiveTrialExists(StoreError):
    """The reviewer already has an unfinished trial."""

    def __init__(self, trial_id: UUID) -> None:
        super().__init__("The reviewer already has an active trial")
        self.trial_id = trial_id


class InvalidTransition(StoreError):
    """The trial, role or attempt is not in a state that allows this."""


class RecordConflict(StoreError):
    """This would contradict something already recorded."""


class UnresolvedAttempt(StoreError):
    """An earlier call for this role has no known outcome and may have been billed."""


@dataclass(frozen=True)
class Reply:
    """What a provider returned. Missing details stay None; they are never assumed to be zero."""

    text: str
    returned_model: str | None = None
    provider_request_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    actual_cost_usd: Decimal | None = None
    latency_ms: int | None = None


@dataclass(frozen=True)
class AttemptRecord:
    id: UUID
    attempt_number: int
    requested_model: str
    returned_model: str | None
    provider_request_id: str | None
    status: AttemptStatus
    response_text: str | None
    error_category: str | None
    validation_issues: tuple[Issue, ...]
    input_tokens: int | None
    output_tokens: int | None
    actual_cost_usd: Decimal | None
    estimated_cost_usd: Decimal | None
    reserved_cost_usd: Decimal | None
    latency_ms: int | None
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class RoleRecord:
    role_id: str
    model: str
    status: RoleStatus
    output: AdvocateResult | JudgeResult | None
    error_category: str | None
    accepted_attempt_id: UUID | None
    recovered_from_attempt_id: UUID | None
    started_at: datetime | None
    finished_at: datetime | None
    attempts: tuple[AttemptRecord, ...]


@dataclass(frozen=True)
class TrialRecord:
    id: UUID
    mode: Mode
    synthetic: bool
    allowlist_version: str
    snapshot_hash: str
    recovery_allowed: bool
    status: TrialStatus
    error_category: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    published_at: datetime | None
    roles: tuple[RoleRecord, ...]

    @property
    def duration(self) -> timedelta | None:
        """Wall-clock time, not the sum of calls that ran side by side."""
        if self.started_at is None or self.finished_at is None:
            return None
        return self.finished_at - self.started_at

    @property
    def known_cost_usd(self) -> Decimal:
        return sum((cost for cost in self._costs() if cost is not None), Decimal(0))

    @property
    def cost_is_complete(self) -> bool:
        """False if any attempt's cost is unknown, so the known cost is only a minimum."""
        return None not in self._costs()

    def _costs(self) -> list[Decimal | None]:
        return [attempt.actual_cost_usd for role in self.roles for attempt in role.attempts]


class TrialStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # Reviewers

    def add_reviewer(self, label: str, role: Literal["owner", "reviewer"] = "reviewer") -> UUID:
        reviewer_id = uuid4()
        with self._transaction() as connection:
            _run(
                connection,
                "INSERT INTO reviewers (id, label, role) VALUES (:id, :label, :role)",
                id=reviewer_id,
                label=label,
                role=role,
            )
        return reviewer_id

    # Trials

    def start_trial(
        self,
        reviewer_id: UUID,
        case: Case,
        mode: Mode,
        assignments: Mapping[str, str],
        allowlist: Allowlist,
        settings: Settings | None = None,
        recovery_allowed: bool = False,
    ) -> UUID:
        """Create a queued trial, or raise ActiveTrialExists. Nothing is sent to a model."""
        if issues := configuration_issues(mode, assignments, allowlist.ids):
            raise ConfigurationInvalid(issues)
        snapshot = snapshot_trial(case, settings or Settings())
        configuration = {
            "allowlist_version": allowlist.version,
            "assignments": dict(assignments),
            "labels": {
                model.id: model.label
                for model in allowlist.models
                if model.id in assignments.values()
            },
        }
        trial_id = uuid4()
        with self._transaction() as connection:
            allowed = _run(
                connection,
                "SELECT 1 FROM reviewers WHERE id = :id AND revoked_at IS NULL FOR SHARE",
                id=reviewer_id,
            ).first()
            if allowed is None:
                raise ReviewerNotAllowed("Unknown or revoked reviewer")
            _run(
                connection,
                "INSERT INTO snapshots (content_hash, content) VALUES (:hash, :content)"
                " ON CONFLICT DO NOTHING",
                hash=snapshot.content_hash,
                content=snapshot.content,
            )
            _run(
                connection,
                "INSERT INTO trials (id, reviewer_id, snapshot_hash, mode, model_configuration,"
                " synthetic, recovery_allowed) VALUES (:id, :reviewer, :snapshot, :mode,"
                " CAST(:configuration AS jsonb), :synthetic, :recovery)"
                f" ON CONFLICT (reviewer_id) WHERE status IN {ACTIVE} DO NOTHING",
                id=trial_id,
                reviewer=reviewer_id,
                snapshot=snapshot.content_hash,
                mode=mode,
                configuration=json.dumps(configuration),
                synthetic=allowlist.synthetic,
                recovery=recovery_allowed,
            )
            # PostgreSQL made any simultaneous start wait, so this finds the one winner.
            active = _active_trial(connection, reviewer_id)
            if active is None:
                raise InvalidTransition("The other active trial has just finished; try again")
            if active != trial_id:
                raise ActiveTrialExists(active)
            for role in ROLES:
                _run(
                    connection,
                    "INSERT INTO role_executions (trial_id, role_id, model)"
                    " VALUES (:trial, :role, :model)",
                    trial=trial_id,
                    role=role.id,
                    model=assignments[role.id],
                )
        return trial_id

    def active_trial(self, reviewer_id: UUID) -> UUID | None:
        with self._transaction() as connection:
            return _active_trial(connection, reviewer_id)

    def advance_trial(
        self,
        trial_id: UUID,
        status: Literal["running_advocates", "running_judges", "completed", "completed_recovered"],
    ) -> None:
        """Move to the next stage. PostgreSQL refuses it until the needed results are saved."""
        self._set_trial_status(trial_id, status, None)

    def fail_trial(self, trial_id: UUID, error_category: str) -> None:
        """End a trial as failed, keeping every result already saved."""
        self._set_trial_status(trial_id, "failed", error_category)

    def _set_trial_status(self, trial_id: UUID, status: str, error_category: str | None) -> None:
        with self._transaction() as connection:
            updated = _run(
                connection,
                "UPDATE trials SET status = :status, error_category = :error,"
                " started_at = CASE WHEN CAST(:status AS text) = 'running_advocates'"
                " THEN now() ELSE started_at END,"
                " finished_at = CASE WHEN CAST(:status AS text) IN"
                " ('completed', 'completed_recovered', 'failed') THEN now() END"
                " WHERE id = :id",
                status=status,
                error=error_category,
                id=trial_id,
            )
            if updated.rowcount == 0:
                raise TrialNotFound("Trial not found")

    def get_trial(self, trial_id: UUID, reviewer_id: UUID) -> TrialRecord:
        with self._transaction() as connection:
            # One view of the data, even if the trial changes while it is being read.
            _run(connection, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            trial = _run(
                connection,
                "SELECT * FROM trials WHERE id = :id AND reviewer_id = :reviewer",
                id=trial_id,
                reviewer=reviewer_id,
            ).first()
            if trial is None:
                raise TrialNotFound("Trial not found")
            roles = _run(
                connection, "SELECT * FROM role_executions WHERE trial_id = :id", id=trial_id
            ).all()
            attempts = _run(
                connection,
                "SELECT * FROM model_calls WHERE trial_id = :id ORDER BY attempt_number",
                id=trial_id,
            ).all()
        return _trial_record(trial, roles, attempts)

    def get_snapshot(self, content_hash: str) -> Snapshot:
        """Return a stored snapshot after checking that its content still matches its hash."""
        with self._transaction() as connection:
            content = _run(
                connection,
                "SELECT content FROM snapshots WHERE content_hash = :hash",
                hash=content_hash,
            ).scalar_one()
        return Snapshot.restore(content_hash, bytes(content))

    # Model call attempts

    def begin_attempt(
        self,
        trial_id: UUID,
        role_id: str,
        attempt_id: UUID,
        estimated_cost_usd: Decimal | None = None,
        reserved_cost_usd: Decimal | None = None,
    ) -> int:
        """Record an attempt before its call is made, and return the attempt number.

        The caller chooses the ID, so repeating this after an unclear commit is safe.
        """
        with self._transaction() as connection:
            role = _run(
                connection,
                "SELECT status, model FROM role_executions"
                " WHERE trial_id = :trial AND role_id = :role FOR UPDATE",
                trial=trial_id,
                role=role_id,
            ).first()
            if role is None:
                raise TrialNotFound("Trial or role not found")
            existing = _run(
                connection, "SELECT * FROM model_calls WHERE id = :id", id=attempt_id
            ).first()
            if existing is not None:
                if (existing.trial_id, existing.role_id) != (trial_id, role_id):
                    raise RecordConflict("This attempt belongs to another role")
                return existing.attempt_number
            if role.status in {"running", "uncertain"}:
                raise UnresolvedAttempt("An earlier attempt has no known outcome")
            if role.status in {"succeeded", "recovered"}:
                raise InvalidTransition("This role already has an accepted result")
            _run(
                connection,
                "UPDATE role_executions SET status = 'running', error_category = NULL,"
                " finished_at = NULL, started_at = coalesce(started_at, now())"
                " WHERE trial_id = :trial AND role_id = :role",
                trial=trial_id,
                role=role_id,
            )
            return _run(
                connection,
                "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model,"
                " estimated_cost_usd, reserved_cost_usd) SELECT :id, :trial, :role,"
                " coalesce(max(attempt_number), 0) + 1, :model, CAST(:estimated AS numeric),"
                " CAST(:reserved AS numeric)"
                " FROM model_calls WHERE trial_id = :trial AND role_id = :role"
                " RETURNING attempt_number",
                id=attempt_id,
                trial=trial_id,
                role=role_id,
                model=role.model,
                estimated=estimated_cost_usd,
                reserved=reserved_cost_usd,
            ).scalar_one()

    def record_success(self, attempt_id: UUID, reply: Reply) -> AdvocateResult | JudgeResult:
        """Save a valid reply as the role's result. Raises OutputInvalid and saves nothing if the
        reply breaks its contract; use record_failure for that."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            output = PARSERS[attempt.role_id](reply.text)
            if _already_recorded(attempt, "succeeded", None, reply):
                return output
            _finish_attempt(connection, attempt_id, "succeeded", reply)
            _finish_role(
                connection,
                attempt,
                "succeeded",
                output=json.dumps(output.model_dump(mode="json"), ensure_ascii=False),
                accepted=attempt_id,
            )
        return output

    def record_failure(
        self,
        attempt_id: UUID,
        error_category: str,
        issues: Sequence[Issue] = (),
        reply: Reply | None = None,
    ) -> None:
        """Save a failed attempt, with the original reply if there was one."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            if _already_recorded(attempt, "failed", error_category, reply):
                return
            _finish_attempt(connection, attempt_id, "failed", reply, error_category, issues)
            _finish_role(connection, attempt, "failed", error=error_category)

    def record_uncertain(self, attempt_id: UUID) -> None:
        """Mark a call whose outcome is unknown. The role stays blocked until it is resolved."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            if attempt.status == "uncertain":
                return
            if attempt.status != "pending":
                raise RecordConflict("This attempt already has an outcome")
            _finish_attempt(connection, attempt_id, "uncertain")
            _finish_role(connection, attempt, "uncertain")

    @contextmanager
    def _transaction(self) -> Iterator[Connection]:
        try:
            with self.engine.begin() as connection:
                yield connection
        except DBAPIError as error:
            raise _translate(error) from error


def _run(connection: Connection, sql: str, **values: Any) -> Any:
    return connection.execute(text(sql), values)


def _translate(error: DBAPIError) -> Exception:
    """Map PostgreSQL's refusals to application errors. Unknown errors stay as they are."""
    diagnostics = getattr(error.orig, "diag", None)
    state = getattr(diagnostics, "sqlstate", None)
    message = getattr(diagnostics, "message_primary", None) or "Refused by PostgreSQL"
    if state == "TB001":
        return InvalidTransition(message)
    if state == "TB002":
        return RecordConflict(message)
    lost = isinstance(error, (OperationalError, InterfaceError)) and state is None
    if lost or error.connection_invalidated:
        return StorageUnavailable("The database could not be reached")
    return error


def _active_trial(connection: Connection, reviewer_id: UUID) -> UUID | None:
    return _run(
        connection,
        f"SELECT id FROM trials WHERE reviewer_id = :reviewer AND status IN {ACTIVE}",
        reviewer=reviewer_id,
    ).scalar_one_or_none()


def _lock_attempt(connection: Connection, attempt_id: UUID) -> Row[Any]:
    attempt = _run(
        connection, "SELECT * FROM model_calls WHERE id = :id FOR UPDATE", id=attempt_id
    ).first()
    if attempt is None:
        raise RecordConflict("This attempt was never recorded")
    return attempt


def _already_recorded(
    attempt: Row[Any], status: str, error_category: str | None, reply: Reply | None
) -> bool:
    """Tell a harmless repeat of the same save from a contradictory one."""
    if attempt.status in {"pending", "uncertain"}:
        return False
    recorded = (attempt.status, attempt.error_category, attempt.response_text)
    if recorded != (status, error_category, _storable(reply)):
        raise RecordConflict("This attempt already has a different outcome")
    return True


def _storable(reply: Reply | None) -> str | None:
    # PostgreSQL text cannot hold a null character, and losing the whole reply would be worse.
    return reply.text.replace("\x00", "\ufffd") if reply else None


def _finish_attempt(
    connection: Connection,
    attempt_id: UUID,
    status: AttemptStatus,
    reply: Reply | None = None,
    error_category: str | None = None,
    issues: Sequence[Issue] = (),
) -> None:
    details = asdict(reply or Reply(text=""))
    del details["text"]
    _run(
        connection,
        "UPDATE model_calls SET status = :status, response_text = :response,"
        " error_category = :error, validation_issues = CAST(:issues AS jsonb),"
        " returned_model = :returned_model, provider_request_id = :provider_request_id,"
        " input_tokens = :input_tokens, output_tokens = :output_tokens,"
        " actual_cost_usd = :actual_cost_usd, latency_ms = :latency_ms, finished_at = now()"
        " WHERE id = :id",
        id=attempt_id,
        status=status,
        response=_storable(reply),
        error=error_category,
        issues=json.dumps([asdict(issue) for issue in issues]) if issues else None,
        **details,
    )


def _finish_role(
    connection: Connection,
    attempt: Row[Any],
    status: RoleStatus,
    output: str | None = None,
    accepted: UUID | None = None,
    error: str | None = None,
) -> None:
    _run(
        connection,
        "UPDATE role_executions SET status = :status, output = CAST(:output AS jsonb),"
        " accepted_attempt_id = :accepted, error_category = :error, finished_at = now()"
        " WHERE trial_id = :trial AND role_id = :role",
        status=status,
        output=output,
        accepted=accepted,
        error=error,
        trial=attempt.trial_id,
        role=attempt.role_id,
    )


def _trial_record(
    trial: Row[Any], roles: Sequence[Row[Any]], attempts: Sequence[Row[Any]]
) -> TrialRecord:
    by_id = {role.role_id: role for role in roles}
    configuration = trial.model_configuration
    return TrialRecord(
        id=trial.id,
        mode=trial.mode,
        synthetic=trial.synthetic,
        allowlist_version=configuration["allowlist_version"],
        snapshot_hash=trial.snapshot_hash,
        recovery_allowed=trial.recovery_allowed,
        status=trial.status,
        error_category=trial.error_category,
        created_at=trial.created_at,
        started_at=trial.started_at,
        finished_at=trial.finished_at,
        published_at=trial.published_at,
        roles=tuple(
            _role_record(
                by_id[role.id], [attempt for attempt in attempts if attempt.role_id == role.id]
            )
            for role in ROLES
        ),
    )


def _role_record(role: Row[Any], attempts: Sequence[Row[Any]]) -> RoleRecord:
    output = None if role.output is None else PARSERS[role.role_id](json.dumps(role.output))
    return RoleRecord(
        role_id=role.role_id,
        model=role.model,
        status=role.status,
        output=output,
        error_category=role.error_category,
        accepted_attempt_id=role.accepted_attempt_id,
        recovered_from_attempt_id=role.recovered_from_attempt_id,
        started_at=role.started_at,
        finished_at=role.finished_at,
        attempts=tuple(_attempt_record(attempt) for attempt in attempts),
    )


def _attempt_record(attempt: Row[Any]) -> AttemptRecord:
    values = {name: getattr(attempt, name) for name in AttemptRecord.__dataclass_fields__}
    issues = tuple(Issue(**issue) for issue in attempt.validation_issues or ())
    return AttemptRecord(**(values | {"validation_issues": issues}))
