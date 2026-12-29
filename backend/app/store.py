"""Durable trial records in PostgreSQL.

Each method is one transaction: it either saves everything or nothing. The database itself
enforces state changes, ownership and the single active trial (see migrations/versions), so
this module mainly translates between those rules and the application.

The order for a model call is: begin_attempt, make the call, record_reply, check the reply, then
record its outcome. If saving fails, call the same method again with the same attempt; never call
the model again to get a result that may already have been paid for.
"""

import json
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import Connection, Engine, Row, text
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.case_assets import Case
from app.contracts import (
    TRUNCATED,
    AdvocateResult,
    JudgeResult,
    OutputInvalid,
    check_response,
    parse_advocate_result,
    parse_judge_result,
)
from app.costs import asked_alike, trial_cost
from app.issues import Issue
from app.journal import (
    NAMES,
    CallDetails,
    RateLimitReason,
    RecoverySource,
    Reply,
    RoleStatus,
    TrialStatus,
)
from app.model_config import (
    Allowlist,
    Identity,
    Mode,
    RegisteredModel,
    check_identity,
    configuration_issues,
)
from app.pipeline import ConfigurationInvalid, Settings
from app.prompts import MAX_ATTEMPTS
from app.roles import ROLES
from app.snapshots import Snapshot, snapshot_trial

ACTIVE = "('queued', 'running_advocates', 'running_judges')"
INTERRUPTED = "interrupted"
# The runner had to give up because it couldn't save. Its calls had all returned.
STORAGE_FAILED = "storage_failed"
KEPT_APART = "The trial had already ended. What came late was kept apart"
# A new trial waits briefly before its runner claims it, so don't mistake that for an interruption.
QUEUE_GRACE = timedelta(minutes=1)
# How long a healthy runner may take to save a step, with repeats (execution.SAVE_SECONDS). A trial
# without a claim is left alone for this long after its last step, plus the longest wait for a retry
# or, while a call has no result, plus its call timeout.
SETTLE_MARGIN = timedelta(minutes=1)
# PostgreSQL text cannot hold these characters.
UNSTORABLE = re.compile("[\x00\ud800-\udfff]")
# Nothing was saved, or it is unclear: lost connection, deadlock, no resources, a lock or statement
# that took too long, an idle transaction that was ended, shutdown, or a system error.
REPEATABLE_STATES = ("08", "25P03", "40", "53", "55P03", "57014", "57P", "58")
# A table or column is missing, so the migrations have not been applied.
UNMIGRATED_STATES = {"42P01", "42703"}
PARSERS = {
    role.id: parse_advocate_result if role.kind == "advocate" else parse_judge_result
    for role in ROLES
}
ADVOCATE_IDS = {role.id for role in ROLES if role.kind == "advocate"}
CLAIM_KEY = "hashtextextended(:id, 0)"

HumanVerdict = Literal["JUSTIFIED", "NOT JUSTIFIED", "UNDECIDED"]
AttemptStatus = Literal["pending", "received", "succeeded", "failed", "uncertain"]


class StoreError(Exception):
    """A record could not be read or saved."""


class StorageUnavailable(StoreError):
    """PostgreSQL could not be reached. A write in progress may or may not have been saved."""


class StorageNotMigrated(StorageUnavailable):
    """A table or column is missing. Repeating the same operation won't help."""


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


class TrialEnded(InvalidTransition):
    """The trial was settled elsewhere, so its runner must stop. A late reply is kept apart."""


class RecordConflict(StoreError):
    """This would contradict something already recorded."""


class UnresolvedAttempt(StoreError):
    """An earlier call for this role has no known outcome and may have been billed."""


class PaidTrialActive(StoreError):
    """Another paid trial is running. Callers must not reveal whose it is."""


class BudgetRefused(StoreError):
    """The budget doesn't cover this trial or attempt, so nothing may be sent.

    The message is a code from migrations 0005 and 0007. Don't show it to reviewers.
    """


class TrialAlreadyRunning(StoreError):
    """Another worker is running this trial."""


@dataclass(frozen=True)
class TrialPlan:
    """What a runner needs. It is not limited to one owner, so never return it to a browser."""

    mode: Mode
    assignments: Mapping[str, str]
    snapshot_hash: str
    status: TrialStatus
    synthetic: bool
    # The registry entries as they were at the start, by model ID.
    models: Mapping[str, RegisteredModel]
    # How many roles may ask a model at the same time, for models with a limit.
    limits: Mapping[str, int]


@dataclass(frozen=True)
class Addendum:
    """Something learned about a call after its outcome was recorded. It never changes either."""

    id: UUID
    source: Literal["late_reply", "provider_record"]
    response_text: str | None
    response_original: bytes | None
    returned_model: str | None
    provider_name: str | None
    provider_request_id: str | None
    finish_reason: str | None
    http_status: int | None
    retry_after_ms: int | None
    rate_limit_reason: RateLimitReason | None
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    actual_cost_usd: Decimal | None
    latency_ms: int | None
    recorded_at: datetime

    @property
    def original_text(self) -> str | None:
        return _original_text(self)


@dataclass(frozen=True)
class AttemptRecord:
    id: UUID
    attempt_number: int
    requested_model: str
    requested_settings: Mapping[str, Any] | None
    returned_model: str | None
    provider_name: str | None
    provider_request_id: str | None
    finish_reason: str | None
    http_status: int | None
    retry_after_ms: int | None
    rate_limit_reason: RateLimitReason | None
    status: AttemptStatus
    response_text: str | None
    response_original: bytes | None
    error_category: str | None
    validation_issues: tuple[Issue, ...]
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    actual_cost_usd: Decimal | None
    estimated_cost_usd: Decimal | None
    reserved_cost_usd: Decimal | None
    latency_ms: int | None
    created_at: datetime
    finished_at: datetime | None
    # Learned later. actual_cost_usd above stays as first recorded; latest_cost_usd is the cost to
    # count, once, for this call.
    latest_cost_usd: Decimal | None
    cost_status: Literal["reported", "corrected", "not_sent", "unknown"]
    addenda: tuple[Addendum, ...]

    @property
    def original_text(self) -> str | None:
        """The exact reply, including characters that response_text had to replace."""
        return _original_text(self)


@dataclass(frozen=True)
class RoleRecord:
    role_id: str
    model: str
    status: RoleStatus
    output: AdvocateResult | JudgeResult | None
    error_category: str | None
    accepted_attempt_id: UUID | None
    recovered_from: RecoverySource | None
    # Who gave the accepted or reused answer. None without one.
    identity: Identity | Literal["simulated"] | None
    started_at: datetime | None
    finished_at: datetime | None
    attempts: tuple[AttemptRecord, ...]


@dataclass(frozen=True)
class HumanJudgment:
    """The reviewer's own decision about a trial. It is never sent to a model or published."""

    verdict: HumanVerdict
    reasoning: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class TrialRecord:
    id: UUID
    mode: Mode
    synthetic: bool
    allowlist_version: str
    # How many roles could ask a model at the same time, for models with a limit.
    model_limits: Mapping[str, int]
    snapshot_hash: str
    recovery_allowed: bool
    status: TrialStatus
    error_category: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    published_at: datetime | None
    # None for a simulated trial. The reservation is a cautious calculation, not a guarantee.
    estimated_cost_usd: Decimal | None
    reserved_cost_usd: Decimal | None
    roles: tuple[RoleRecord, ...]
    human_judgment: HumanJudgment | None

    @property
    def duration(self) -> timedelta | None:
        return _duration(self)

    @property
    def identity(self) -> Literal["simulated", "verified", "unverified"] | None:
        """Whether all seven results are known to come from the approved models and providers.

        None until there are seven. Failed attempts don't matter: they gave no result."""
        found = {role.identity for role in self.roles}
        if None in found:
            return None
        if self.synthetic:
            return "simulated"
        return "verified" if found == {"verified"} else "unverified"

    @property
    def known_cost_usd(self) -> Decimal:
        """As recorded during the trial."""
        return _total(attempt.actual_cost_usd for attempt in self._attempts())

    @property
    def cost_is_complete(self) -> bool:
        """False if any attempt's cost is unknown, so the known cost is only a minimum."""
        return all(attempt.actual_cost_usd is not None for attempt in self._attempts())

    @property
    def latest_known_cost_usd(self) -> Decimal:
        """With later corrections, each replacing the cost it corrects."""
        return _total(attempt.latest_cost_usd for attempt in self._attempts())

    @property
    def latest_cost_is_complete(self) -> bool:
        return all(attempt.latest_cost_usd is not None for attempt in self._attempts())

    def _attempts(self) -> list[AttemptRecord]:
        return [attempt for role in self.roles for attempt in role.attempts]


@dataclass(frozen=True)
class TrialSummary:
    """One line of a reviewer's history, without any results."""

    id: UUID
    mode: Mode
    synthetic: bool
    status: TrialStatus
    error_category: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    snapshot_hash: str
    # Without repeats, so Version 1 has one and Version 2 seven.
    models: Sequence[str]
    judged: bool
    reused_arguments: int
    estimated_cost_usd: Decimal | None
    reserved_cost_usd: Decimal | None
    latest_known_cost_usd: Decimal
    latest_cost_is_complete: bool

    @property
    def duration(self) -> timedelta | None:
        return _duration(self)


class TrialStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._claimed: set[UUID] = set()
        self._calls_over: set[UUID] = set()

    # Reviewers

    def add_reviewer(self, label: str, role: Literal["owner", "reviewer"] = "reviewer") -> UUID:
        reviewer_id = uuid4()
        with self._transaction() as connection:
            run(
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
        request_id: UUID | None = None,
    ) -> UUID:
        """Create a queued trial. Nothing is sent to a model.

        A repeat with the same request_id returns the first trial, whatever else it asks for.

        Raises ActiveTrialExists, PaidTrialActive if another reviewer's paid trial is running, or
        BudgetRefused if the budget doesn't cover the whole reservation of a paid trial.
        """
        if issues := configuration_issues(mode, assignments, allowlist.approved):
            raise ConfigurationInvalid(issues)
        settings = settings or Settings()
        cost = None
        if not allowlist.synthetic:
            cost = trial_cost(case, assignments, allowlist.models, settings)
        snapshot = snapshot_trial(case, settings)
        configuration = {
            "allowlist_version": allowlist.version,
            "assignments": dict(assignments),
            "models": {
                model.id: model.model_dump(mode="json", exclude={"max_concurrent_calls"})
                for model in allowlist.models
                if model.id in assignments.values()
            },
            # Beside the entries and not in them: the app of Turn 11 refuses fields that it doesn't
            # know, so it couldn't show these trials if it had to be deployed again.
            "limits": {
                model.id: model.max_concurrent_calls
                for model in allowlist.models
                if model.id in assignments.values() and model.max_concurrent_calls is not None
            },
        }
        trial_id = uuid4()
        with self._transaction() as connection:
            allowed = run(
                connection,
                "SELECT 1 FROM reviewers WHERE id = :id AND revoked_at IS NULL FOR SHARE",
                id=reviewer_id,
            ).first()
            if allowed is None:
                raise ReviewerNotAllowed("Unknown or revoked reviewer")
            run(
                connection,
                "INSERT INTO snapshots (content_hash, content) VALUES (:hash, :content)"
                " ON CONFLICT DO NOTHING",
                hash=snapshot.content_hash,
                content=snapshot.content,
            )
            run(
                connection,
                "INSERT INTO trials (id, reviewer_id, snapshot_hash, mode, model_configuration,"
                " synthetic, recovery_allowed, request_id, estimated_cost_usd, reserved_cost_usd)"
                " VALUES (:id, :reviewer, :snapshot, :mode, CAST(:configuration AS jsonb),"
                " :synthetic, :recovery, :request, :estimated, :reserved)"
                " ON CONFLICT DO NOTHING",
                id=trial_id,
                reviewer=reviewer_id,
                snapshot=snapshot.content_hash,
                mode=mode,
                configuration=json.dumps(configuration),
                synthetic=allowlist.synthetic,
                recovery=recovery_allowed,
                request=request_id,
                estimated=cost and cost.estimated,
                reserved=cost and cost.maximum,
            )
            # PostgreSQL made any simultaneous start wait, so these find the one winner.
            earlier = run(
                connection,
                "SELECT id FROM trials WHERE reviewer_id = :reviewer AND request_id = :request",
                reviewer=reviewer_id,
                request=request_id,
            ).scalar_one_or_none()
            if earlier not in {None, trial_id}:
                return earlier
            active = _active_trial(connection, reviewer_id)
            if active is None and not allowlist.synthetic and _paid_trial_active(connection):
                raise PaidTrialActive("Another paid trial is running")
            if active is None:
                raise InvalidTransition("The other active trial has just finished; try again")
            if active != trial_id:
                raise ActiveTrialExists(active)
            for role in ROLES:
                run(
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
            trial = run(
                connection,
                "SELECT status, error_category FROM trials WHERE id = :id FOR UPDATE",
                id=trial_id,
            ).first()
            if trial is None:
                raise TrialNotFound("Trial not found")
            if trial.status == status:
                # A repeat after an unclear commit.
                if trial.error_category != error_category:
                    raise RecordConflict("This trial already failed for another reason")
                return
            run(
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

    def trial_plan(self, trial_id: UUID) -> TrialPlan:
        with self._transaction() as connection:
            trial = run(connection, "SELECT * FROM trials WHERE id = :id", id=trial_id).first()
        if trial is None:
            raise TrialNotFound("Trial not found")
        return TrialPlan(
            mode=trial.mode,
            assignments=trial.model_configuration["assignments"],
            snapshot_hash=trial.snapshot_hash,
            status=trial.status,
            synthetic=trial.synthetic,
            models=_models(trial.model_configuration),
            limits=trial.model_configuration.get("limits", {}),
        )

    def comparable_trials(
        self, reviewer_id: UUID, include_recovered: bool = False, simulated: bool = False
    ) -> tuple[UUID, ...]:
        """Completed trials that can be compared as clean experiments, newest first.

        Every one of the seven answers must be complete and known to come from its approved model
        and provider. Trials with reused arguments aren't fresh, so they are left out unless asked
        for. Simulated trials are listed only by themselves, never among real ones.
        """
        statuses = ["completed", "completed_recovered"] if include_recovered else ["completed"]
        clean = "simulated" if simulated else "verified"
        with self._transaction() as connection:
            trials = run(
                connection,
                "SELECT id FROM trials WHERE reviewer_id = :reviewer AND synthetic = :simulated"
                " AND status = ANY(:statuses) ORDER BY created_at DESC",
                reviewer=reviewer_id,
                simulated=simulated,
                statuses=statuses,
            ).scalars()
            return _clean(connection, list(trials), clean)

    def clean_experiments(self, trials: Sequence[UUID]) -> set[UUID]:
        """Which of these trials are complete, fresh, and either verified or wholly simulated.

        The trials must already belong to the reviewer who asks."""
        with self._transaction() as connection:
            completed = run(
                connection,
                "SELECT id FROM trials WHERE id = ANY(:trials) AND status = 'completed'",
                trials=list(trials),
            ).scalars()
            completed = list(completed)
            return {
                *_clean(connection, completed, "verified"),
                *_clean(connection, completed, "simulated"),
            }

    def list_trials(
        self, reviewer_id: UUID, limit: int = 20, before: UUID | None = None
    ) -> tuple[TrialSummary, ...]:
        """The reviewer's trials, newest first, optionally only those older than `before`."""
        with self._transaction() as connection:
            found = run(
                connection,
                "SELECT id, mode, synthetic, status, error_category, created_at, started_at,"
                " finished_at, snapshot_hash,"
                " ARRAY(SELECT DISTINCT model FROM role_executions"
                "  WHERE trial_id = trials.id ORDER BY model) AS models,"
                " EXISTS (SELECT FROM human_judgments WHERE trial_id = trials.id) AS judged,"
                " (SELECT count(*) FROM role_executions"
                "  WHERE trial_id = trials.id AND status = 'recovered') AS reused_arguments,"
                " estimated_cost_usd, reserved_cost_usd,"
                " calls.latest_known_cost_usd, calls.latest_cost_is_complete"
                " FROM trials CROSS JOIN LATERAL (SELECT"
                "  coalesce(sum(latest_cost_usd), 0) AS latest_known_cost_usd,"
                "  count(*) = count(latest_cost_usd) AS latest_cost_is_complete"
                "  FROM call_costs WHERE trial_id = trials.id) calls"
                " WHERE reviewer_id = :reviewer AND (CAST(:before AS uuid) IS NULL"
                "  OR (created_at, id) < (SELECT created_at, id FROM trials"
                "   WHERE id = :before AND reviewer_id = :reviewer))"
                " ORDER BY created_at DESC, id DESC LIMIT :limit",
                reviewer=reviewer_id,
                before=before,
                limit=limit,
            ).all()
        return tuple(TrialSummary(**trial._mapping) for trial in found)

    def get_trial(self, trial_id: UUID, reviewer_id: UUID) -> TrialRecord:
        with self._transaction() as connection:
            # One view of the data, even if the trial changes while it is being read.
            run(connection, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            trial = run(
                connection,
                "SELECT * FROM trials WHERE id = :id AND reviewer_id = :reviewer",
                id=trial_id,
                reviewer=reviewer_id,
            ).first()
            if trial is None:
                raise TrialNotFound("Trial not found")
            roles = run(
                connection,
                "SELECT role_executions.*, source.trial_id AS source_trial_id,"
                " source.attempt_number AS source_attempt_number,"
                " source.requested_model AS source_model,"
                " source.returned_model AS source_returned_model,"
                " source.finished_at AS source_completed_at"
                " FROM role_executions LEFT JOIN model_calls source"
                " ON source.id = recovered_from_attempt_id"
                " WHERE role_executions.trial_id = :id",
                id=trial_id,
            ).all()
            attempts = run(
                connection,
                "SELECT model_calls.*, latest_cost_usd, cost_status FROM model_calls"
                " JOIN call_costs ON attempt_id = id"
                " WHERE model_calls.trial_id = :id ORDER BY attempt_number",
                id=trial_id,
            ).all()
            addenda = run(
                connection,
                "SELECT call_addenda.* FROM call_addenda"
                " JOIN model_calls ON model_calls.id = attempt_id"
                " WHERE trial_id = :id ORDER BY position",
                id=trial_id,
            ).all()
            answers = _accepted_answers(connection, [trial_id])
            judgment = _judgment(connection, trial_id)
        identities = {answer.role_id: _identity(answer) for answer in answers}
        return _trial_record(trial, roles, attempts, addenda, identities, judgment)

    def save_judgment(
        self, trial_id: UUID, reviewer_id: UUID, verdict: HumanVerdict, reasoning: str | None
    ) -> HumanJudgment:
        """Save the owner's judgment of a completed trial, or replace the one saved earlier.

        Repeating the same judgment changes nothing, so a save whose answer was lost can be sent
        again. Raises InvalidTransition if the trial isn't completed.
        """
        with self._transaction() as connection:
            status = run(
                connection,
                "SELECT status FROM trials WHERE id = :id AND reviewer_id = :reviewer",
                id=trial_id,
                reviewer=reviewer_id,
            ).scalar_one_or_none()
            if status is None:
                raise TrialNotFound("Trial not found")
            if status not in {"completed", "completed_recovered"}:
                raise InvalidTransition("Only a completed trial can be judged")
            run(
                connection,
                "INSERT INTO human_judgments AS saved (trial_id, reviewer_id, verdict, reasoning)"
                " VALUES (:trial, :reviewer, :verdict, :reasoning)"
                " ON CONFLICT (trial_id) DO UPDATE"
                " SET verdict = :verdict, reasoning = :reasoning, updated_at = now()"
                " WHERE (saved.verdict, saved.reasoning) IS DISTINCT FROM"
                "  (CAST(:verdict AS text), CAST(:reasoning AS text))",
                trial=trial_id,
                reviewer=reviewer_id,
                verdict=verdict,
                reasoning=reasoning,
            )
            judgment = _judgment(connection, trial_id)
        assert judgment is not None  # It has just been saved.
        return judgment

    def get_snapshot(self, content_hash: str) -> Snapshot:
        """Return a stored snapshot after checking that its content still matches its hash."""
        with self._transaction() as connection:
            content = run(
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
        requested_settings: Mapping[str, Any] | None = None,
    ) -> int:
        """Record an attempt before its call is made, and return the attempt number.

        Raises BudgetRefused, and records nothing, if a paid attempt isn't covered.

        The caller chooses the ID, so repeating this after an unclear commit is safe.
        """
        with self._transaction() as connection:
            role = run(
                connection,
                "SELECT status, model FROM role_executions"
                " WHERE trial_id = :trial AND role_id = :role FOR UPDATE",
                trial=trial_id,
                role=role_id,
            ).first()
            if role is None:
                raise TrialNotFound("Trial or role not found")
            existing = run(
                connection, "SELECT * FROM model_calls WHERE id = :id", id=attempt_id
            ).first()
            if existing is not None:
                if (existing.trial_id, existing.role_id) != (trial_id, role_id):
                    raise RecordConflict("This attempt belongs to another role")
                if existing.status != "pending":
                    # For example, reconciled while the caller was cut off. It must not be sent.
                    raise UnresolvedAttempt("This attempt has already ended")
                return existing.attempt_number
            if role.status in {"running", "uncertain"}:
                raise UnresolvedAttempt("An earlier attempt has no known outcome")
            if role.status in {"succeeded", "recovered"}:
                raise InvalidTransition("This role already has an accepted result")
            if _attempt_count(connection, trial_id, role_id) >= MAX_ATTEMPTS:
                raise InvalidTransition("This role has used its one retry")
            run(
                connection,
                "UPDATE role_executions SET status = 'running', error_category = NULL,"
                " finished_at = NULL, started_at = coalesce(started_at, now())"
                " WHERE trial_id = :trial AND role_id = :role",
                trial=trial_id,
                role=role_id,
            )
            return run(
                connection,
                "INSERT INTO model_calls (id, trial_id, role_id, attempt_number, requested_model,"
                " estimated_cost_usd, reserved_cost_usd, requested_settings)"
                " SELECT :id, :trial, :role, coalesce(max(attempt_number), 0) + 1, :model,"
                " CAST(:estimated AS numeric), CAST(:reserved AS numeric),"
                " CAST(:settings AS jsonb)"
                " FROM model_calls WHERE trial_id = :trial AND role_id = :role"
                " RETURNING attempt_number",
                id=attempt_id,
                trial=trial_id,
                role=role_id,
                model=role.model,
                estimated=estimated_cost_usd,
                reserved=reserved_cost_usd,
                settings=None if requested_settings is None else json.dumps(requested_settings),
            ).scalar_one()

    def record_reply(self, attempt_id: UUID, reply: Reply) -> None:
        """Save a reply before checking it, so that nothing after this can lose it.

        If the trial was settled meanwhile, its record stays as it is. The reply is then kept as an
        addendum, and TrialEnded tells the runner to stop.
        """
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            late = _add_if_late(connection, attempt, reply)
            if late:
                pass
            elif attempt.status in {"pending", "uncertain"}:
                _finish_attempt(connection, attempt, "received", reply)
            elif _original_text(attempt) != reply.text:
                raise RecordConflict("This attempt already has a different reply")
        if late:
            raise TrialEnded(KEPT_APART)

    def record_correction(
        self, correction_id: UUID, attempt_id: UUID, details: CallDetails
    ) -> None:
        """Add usage or cost learned after a call ended. Nothing recorded earlier is changed.

        A cost is the whole cost of the call, not a difference. The caller chooses the ID, so that
        repeating this after an unclear commit adds nothing.
        """
        if not any(value is not None for value in asdict(details).values()):
            raise ValueError("Nothing usable to record")
        with self._transaction() as connection:
            _lock_attempt(connection, attempt_id)
            _add(connection, correction_id, attempt_id, "provider_record", details)

    def record_success(self, attempt_id: UUID, reply: Reply) -> AdvocateResult | JudgeResult:
        """Save a valid reply as the role's result. Raises OutputInvalid and saves nothing if the
        reply breaks its contract; use record_failure for that."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            finish_reason = attempt.finish_reason or reply.finish_reason
            output = check_response(PARSERS[attempt.role_id], reply.text, finish_reason)
            if not _already_recorded(attempt, "succeeded", None, reply):
                _accept(connection, attempt, output, reply)
        return output

    def record_failure(
        self,
        attempt_id: UUID,
        error_category: str,
        issues: Sequence[Issue] = (),
        reply: CallDetails | None = None,
    ) -> None:
        """Save a failed attempt, with the original reply or other details if there were any.

        If the trial was settled meanwhile, they are kept as an addendum, as in record_reply."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            late = _add_if_late(connection, attempt, reply)
            if not late and not _already_recorded(attempt, "failed", error_category, reply):
                _reject(connection, attempt, error_category, issues, reply)
        if late:
            raise TrialEnded(KEPT_APART)

    def record_not_sent(self, attempt_id: UUID) -> None:
        """Mark an attempt whose call was certainly never sent, which releases its reservation.

        Only the code that would have sent it can know this. An attempt that was settled in the
        meantime stays as it is, and counts as possibly billed."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            if attempt.status == "uncertain":
                if _is_active(connection, attempt.trial_id):
                    raise RecordConflict("This attempt already has an outcome")
                raise TrialEnded("The trial was settled first, so this call counts as sent")
            if not _already_recorded(attempt, "failed", "not_sent", None):
                nothing = CallDetails(actual_cost_usd=Decimal(0))
                _reject(connection, attempt, "not_sent", (), nothing)

    def record_uncertain(
        self,
        attempt_id: UUID,
        error_category: str = "outcome_unknown",
        reply: CallDetails | None = None,
    ) -> None:
        """Mark a call whose outcome is unknown, with whatever is known about it. The role stays
        blocked until it is resolved. Details that come too late are kept as in record_reply."""
        with self._transaction() as connection:
            attempt = _lock_attempt(connection, attempt_id)
            if (attempt.status, attempt.error_category) == ("uncertain", error_category):
                return
            late = _add_if_late(connection, attempt, reply)
            if not late and attempt.status != "uncertain":
                if attempt.status != "pending":
                    raise RecordConflict("This attempt already has an outcome")
                _doubt(connection, attempt, error_category, reply)
        if late:
            raise TrialEnded(KEPT_APART)

    # Reusing an earlier argument

    def recover_argument(self, trial_id: UUID, role_id: str) -> AdvocateResult | None:
        """Reuse the reviewer's latest compatible argument, if they chose that. Otherwise None.

        The source must be the same role, with the same model, provider and requested settings, in
        a trial that completed without reusing anything. Their snapshots must agree in the case,
        profile, evidence rules, prompts, schema and settings. Only the schedule of the calls may
        differ. PostgreSQL checks the snapshots, role and model again. An argument that was cut
        off, or that turned out to come from another model or provider, is not reused.
        """
        if role_id not in ADVOCATE_IDS:
            raise InvalidTransition("Only an advocate's argument can be reused")
        with self._transaction() as connection:
            role = run(
                connection,
                "SELECT status, model, output FROM role_executions"
                " WHERE trial_id = :trial AND role_id = :role FOR UPDATE",
                trial=trial_id,
                role=role_id,
            ).first()
            if role is None:
                raise TrialNotFound("Trial or role not found")
            if role.status == "recovered":
                return _parse_stored(role_id, role.output)
            candidates = run(
                connection,
                "SELECT source.accepted_attempt_id AS attempt_id, source.output, origin.id,"
                " origin.synthetic, origin.model_configuration -> 'models' -> :model AS before,"
                " current.model_configuration -> 'models' -> :model AS now"
                " FROM trials current JOIN trials origin USING (reviewer_id, synthetic)"
                " JOIN role_executions source ON source.trial_id = origin.id"
                " WHERE current.id = :trial AND current.recovery_allowed"
                " AND origin.status = 'completed'"
                " AND snapshots_agree(origin.snapshot_hash, current.snapshot_hash)"
                " AND source.role_id = :role AND source.model = :model"
                " ORDER BY origin.finished_at DESC",
                trial=trial_id,
                role=role_id,
                model=role.model,
            ).all()
            answers = {
                answer.trial_id: answer
                for answer in _accepted_answers(connection, [source.id for source in candidates])
                if answer.role_id == role_id
            }
            for source in candidates:
                answer = answers[source.id]
                if answer.finish_reason == TRUNCATED or _identity(answer) == "conflicting":
                    continue
                if not source.synthetic and not asked_alike(
                    _registered(source.before), _registered(source.now)
                ):
                    continue
                try:
                    output = _parse_stored(role_id, source.output)
                except OutputInvalid:
                    continue  # Accepted under older rules, so no longer compatible.
                run(
                    connection,
                    "UPDATE role_executions SET status = 'recovered', error_category = NULL,"
                    " output = (SELECT output FROM role_executions"
                    "  WHERE accepted_attempt_id = :source),"
                    " recovered_from_attempt_id = :source, finished_at = now()"
                    " WHERE trial_id = :trial AND role_id = :role",
                    source=source.attempt_id,
                    trial=trial_id,
                    role=role_id,
                )
                return output
        return None

    # Interrupted trials

    @contextmanager
    def claim(self, trial_id: UUID) -> Iterator[None]:
        """Hold a trial while running it. PostgreSQL drops the claim if this process dies.

        This needs a direct or session-pooled connection, not transaction pooling.
        """
        if trial_id in self._claimed:
            raise TrialAlreadyRunning("This process is already running the trial")
        self._claimed.add(trial_id)
        connection = None
        try:
            try:
                connection = self.engine.connect()
                connection.execution_options(isolation_level="AUTOCOMMIT")
                connection.detach()  # Closing it then ends the session and releases the claim.
                claimed = run(
                    connection, f"SELECT pg_try_advisory_lock({CLAIM_KEY})", id=str(trial_id)
                ).scalar_one()
            except DBAPIError as error:
                raise _translate(error) from error
            except PoolTimeout as error:
                raise StorageUnavailable("Every database connection is in use") from error
            if not claimed:
                raise TrialAlreadyRunning("Another worker is running this trial")
            yield
        finally:
            self._claimed.discard(trial_id)
            if connection is not None:
                with suppress(SQLAlchemyError):
                    connection.close()

    def interrupted_trials(self, queued_for: timedelta = QUEUE_GRACE) -> tuple[UUID, ...]:
        """Unfinished trials that may have no runner. reconcile_trial checks each claim."""
        with self._transaction() as connection:
            found = run(
                connection,
                f"SELECT id FROM trials WHERE status IN {ACTIVE}"
                " AND NOT (status = 'queued' AND created_at > now() - CAST(:grace AS interval))"
                " ORDER BY created_at",
                grace=queued_for,
            ).scalars()
            return tuple(trial for trial in found if trial not in self._claimed)

    def mark_calls_over(self, trial_id: UUID) -> None:
        """Note that a trial this process gave up on has no call left, so it needs no waiting."""
        self._calls_over.add(trial_id)

    def reconcile_trial(self, trial_id: UUID, calls_are_over: bool = False) -> TrialStatus | None:
        """Settle a trial whose runner is gone. Returns its final status, or None if it is already
        finished or may still be running. This never calls a model.

        A free claim is not enough: a healthy runner loses it with its connection, and calls may go
        on after a runner has died. Until they must have ended, the trial stays active, which also
        keeps other paid trials from starting.
        """
        if trial_id in self._claimed:
            return None
        calls_are_over = calls_are_over or trial_id in self._calls_over
        with self._transaction() as connection:
            if not run(
                connection, f"SELECT pg_try_advisory_xact_lock({CLAIM_KEY})", id=str(trial_id)
            ).scalar_one():
                return None
            unresolved = run(
                connection,
                "SELECT model_calls.* FROM model_calls JOIN trials ON trials.id = trial_id"
                f" WHERE trial_id = :id AND trials.status IN {ACTIVE}"
                " AND model_calls.status IN ('pending', 'received')"
                " ORDER BY model_calls.id FOR UPDATE OF model_calls",
                id=trial_id,
            ).all()
            if not calls_are_over and _may_be_running(connection, trial_id):
                return None
            for attempt in unresolved:
                if attempt.status == "received":
                    _settle_saved_reply(connection, attempt)
                else:
                    # It may never have been sent, or it may have been answered and billed.
                    _doubt(connection, attempt, INTERRUPTED)
            return run(
                connection,
                "UPDATE trials SET status = ending.status,"
                " error_category = CASE ending.status WHEN 'failed' THEN :reason END,"
                " finished_at = CASE ending.status WHEN 'failed' THEN now()"
                "  ELSE ending.last_result END"
                " FROM (SELECT max(finished_at) AS last_result,"
                "  CASE WHEN count(output) < 7 THEN 'failed'"
                "   WHEN bool_or(status = 'recovered') THEN 'completed_recovered'"
                "   ELSE 'completed' END AS status"
                "  FROM role_executions WHERE trial_id = :id) ending"
                f" WHERE id = :id AND trials.status IN {ACTIVE} RETURNING trials.status",
                id=trial_id,
                reason=STORAGE_FAILED if trial_id in self._calls_over else INTERRUPTED,
            ).scalar_one_or_none()

    def _transaction(self) -> AbstractContextManager[Connection]:
        return transaction(self.engine)


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """Save everything or nothing, and report problems as application errors."""
    try:
        with engine.begin() as connection:
            yield connection
    except DBAPIError as error:
        raise _translate(error) from error
    except PoolTimeout as error:
        raise StorageUnavailable("Every database connection is in use") from error


def _duration(trial: TrialRecord | TrialSummary) -> timedelta | None:
    """Wall-clock time, not the sum of calls that ran side by side.

    None for an interrupted trial: finished_at is then when the interruption was found."""
    if trial.started_at is None or trial.finished_at is None:
        return None
    if trial.error_category in {INTERRUPTED, STORAGE_FAILED}:
        return None
    return trial.finished_at - trial.started_at


def run(connection: Connection, sql: str, **values: Any) -> Any:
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
    if state == "TB003":
        return BudgetRefused(message)
    lost = isinstance(error, (OperationalError, InterfaceError)) and state is None
    if lost or (state or "").startswith(REPEATABLE_STATES) or error.connection_invalidated:
        return StorageUnavailable("The database could not be reached")
    if state in UNMIGRATED_STATES:
        return StorageNotMigrated("The database is not migrated")
    return error


def _active_trial(connection: Connection, reviewer_id: UUID) -> UUID | None:
    return run(
        connection,
        f"SELECT id FROM trials WHERE reviewer_id = :reviewer AND status IN {ACTIVE}",
        reviewer=reviewer_id,
    ).scalar_one_or_none()


def _paid_trial_active(connection: Connection) -> bool:
    return run(
        connection,
        f"SELECT EXISTS (SELECT FROM trials WHERE NOT synthetic AND status IN {ACTIVE})",
    ).scalar_one()


def _accepted_answers(connection: Connection, trials: Sequence[UUID]) -> Sequence[Row[Any]]:
    """The call behind each accepted or reused result, with its own trial's registry entry and
    every name that was recorded for it later."""
    return run(
        connection,
        "SELECT role_executions.trial_id, role_id, trials.synthetic, calls.finish_reason,"
        " trials.model_configuration -> 'models' -> calls.requested_model AS registered,"
        " calls.returned_model, calls.provider_name, later.models, later.providers"
        " FROM role_executions"
        " JOIN model_calls calls USING (role_id) JOIN trials ON trials.id = calls.trial_id"
        " CROSS JOIN LATERAL (SELECT"
        "  coalesce(array_agg(returned_model) FILTER (WHERE returned_model IS NOT NULL), '{}')"
        "   AS models,"
        "  coalesce(array_agg(provider_name) FILTER (WHERE provider_name IS NOT NULL), '{}')"
        "   AS providers"
        "  FROM call_addenda WHERE attempt_id = calls.id) later"
        " WHERE role_executions.trial_id = ANY(:trials)"
        " AND calls.id = coalesce(accepted_attempt_id, recovered_from_attempt_id)",
        trials=list(trials),
    ).all()


def _clean(connection: Connection, trials: Sequence[UUID], wanted: str) -> tuple[UUID, ...]:
    """The completed trials whose seven answers all have this identity and weren't cut off."""
    answers = _accepted_answers(connection, trials)
    return tuple(
        trial
        for trial in trials
        if all(
            _identity(answer) == wanted and answer.finish_reason != TRUNCATED
            for answer in answers
            if answer.trial_id == trial
        )
    )


def _identity(answer: Row[Any]) -> Identity | Literal["simulated"]:
    """Later information can show that an answer came from elsewhere. It can't verify one that
    didn't name its source when it arrived."""
    if answer.synthetic:
        return "simulated"
    model = answer.registered and RegisteredModel.model_validate(answer.registered)
    named_later = [check_identity(model, name, None) for name in answer.models]
    named_later += [check_identity(model, None, name) for name in answer.providers]
    if "conflicting" in named_later:
        return "conflicting"
    return check_identity(model, answer.returned_model, answer.provider_name)


def _may_be_running(connection: Connection, trial_id: UUID) -> bool:
    """Judge by what was saved and when, using only PostgreSQL's clock."""
    trial = run(
        connection,
        "SELECT snapshots.content, now() AS now,"
        " greatest(trials.created_at, trials.started_at, calls.last_step) AS last_step,"
        " calls.last_open_call FROM trials"
        " JOIN snapshots ON snapshots.content_hash = trials.snapshot_hash"
        " CROSS JOIN LATERAL (SELECT max(greatest(created_at, finished_at)) AS last_step,"
        "  max(created_at) FILTER (WHERE status = 'pending') AS last_open_call"
        "  FROM model_calls WHERE trial_id = trials.id) calls"
        " WHERE trials.id = :id",
        id=trial_id,
    ).first()
    if trial is None:
        return False
    settings = Settings.model_validate(json.loads(bytes(trial.content))["settings"])
    quiet = timedelta(seconds=settings.longest_wait_seconds)  # Every role may wait for a retry.
    if trial.now < trial.last_step + quiet + SETTLE_MARGIN:
        return True
    if trial.last_open_call is None:
        return False
    longest_call = timedelta(seconds=settings.timeout_seconds)
    return trial.now < trial.last_open_call + longest_call + SETTLE_MARGIN


def _is_active(connection: Connection, trial_id: UUID) -> bool:
    """Whether the trial is unfinished. It then stays so until this transaction ends."""
    return run(
        connection,
        f"SELECT status IN {ACTIVE} FROM trials WHERE id = :id FOR SHARE",
        id=trial_id,
    ).scalar_one()


def _attempt_count(connection: Connection, trial_id: UUID, role_id: str) -> int:
    return run(
        connection,
        "SELECT count(*) FROM model_calls WHERE trial_id = :trial AND role_id = :role",
        trial=trial_id,
        role=role_id,
    ).scalar_one()


def _lock_attempt(connection: Connection, attempt_id: UUID) -> Row[Any]:
    attempt = run(
        connection, "SELECT * FROM model_calls WHERE id = :id FOR UPDATE", id=attempt_id
    ).first()
    if attempt is None:
        raise RecordConflict("This attempt was never recorded")
    return attempt


def _already_recorded(
    attempt: Row[Any], status: str, error_category: str | None, reply: CallDetails | None
) -> bool:
    """Tell a harmless repeat of the same save from a contradictory one."""
    if attempt.status in {"pending", "uncertain"}:
        return False
    if _original_text(attempt) != getattr(reply, "text", None):
        raise RecordConflict("This attempt already has a different reply")
    if attempt.status == "received":
        return False
    if (attempt.status, attempt.error_category) != (status, error_category):
        raise RecordConflict("This attempt already has a different outcome")
    return True


def _storable(value: str) -> str:
    return UNSTORABLE.sub("\ufffd", value)


def _reply_columns(details: CallDetails) -> dict[str, Any]:
    values = asdict(details)
    for name in NAMES:
        if values[name]:
            values[name] = _storable(values[name])
    original = values.pop("text", None)
    if original is not None:
        values["response_text"] = _storable(original)
        if values["response_text"] != original:
            values["response_original"] = original.encode("utf-8", "surrogatepass")
    return values


def _add(
    connection: Connection, addendum_id: UUID, attempt_id: UUID, source: str, details: CallDetails
) -> None:
    values = {"attempt_id": attempt_id, "source": source, **_reply_columns(details)}
    existing = run(connection, "SELECT * FROM call_addenda WHERE id = :id", id=addendum_id).first()
    if existing is None:
        run(
            connection,
            f"INSERT INTO call_addenda (id, {', '.join(values)})"
            f" VALUES (:id, {', '.join(f':{name}' for name in values)})",
            id=addendum_id,
            **values,
        )
    elif any(getattr(existing, name) != value for name, value in values.items()):
        raise RecordConflict("This addendum already says something else")


def _add_if_late(connection: Connection, attempt: Row[Any], details: CallDetails | None) -> bool:
    """Keep what is learned about a call after its trial was settled without it. The trial's own
    record can't change any more, but the cost must still count."""
    if details is None or attempt.status != "uncertain":
        return False
    if _is_active(connection, attempt.trial_id):
        return False
    source = "late_reply" if isinstance(details, Reply) else "provider_record"
    # The same ID for every repeat.
    _add(connection, uuid5(attempt.id, "late reply"), attempt.id, source, details)
    return True


def _original_text(attempt: Row[Any] | AttemptRecord | Addendum) -> str | None:
    if attempt.response_original is not None:
        return bytes(attempt.response_original).decode("utf-8", "surrogatepass")
    return attempt.response_text


def _accept(
    connection: Connection,
    attempt: Row[Any],
    output: AdvocateResult | JudgeResult,
    reply: Reply | None = None,
) -> None:
    _finish_attempt(connection, attempt, "succeeded", reply)
    data = json.dumps(output.model_dump(mode="json"), ensure_ascii=False)
    _finish_role(connection, attempt, "succeeded", output=data, accepted=attempt.id)


def _reject(
    connection: Connection,
    attempt: Row[Any],
    error_category: str,
    issues: Sequence[Issue] = (),
    reply: CallDetails | None = None,
) -> None:
    _finish_attempt(connection, attempt, "failed", reply, error_category, issues)
    _finish_role(connection, attempt, "failed", error=error_category)


def _doubt(
    connection: Connection,
    attempt: Row[Any],
    error_category: str,
    reply: CallDetails | None = None,
) -> None:
    _finish_attempt(connection, attempt, "uncertain", reply, error_category)
    _finish_role(connection, attempt, "uncertain")


def _settle_saved_reply(connection: Connection, attempt: Row[Any]) -> None:
    """Check a reply that was saved but not checked before its runner stopped."""
    try:
        text = _original_text(attempt) or ""
        output = check_response(PARSERS[attempt.role_id], text, attempt.finish_reason)
    except OutputInvalid as error:
        _reject(connection, attempt, error.category, error.issues)
    else:
        _accept(connection, attempt, output)


def _finish_attempt(
    connection: Connection,
    attempt: Row[Any],
    status: AttemptStatus,
    reply: CallDetails | None = None,
    error_category: str | None = None,
    issues: Sequence[Issue] = (),
) -> None:
    outcome = {
        "status": status,
        "error_category": error_category,
        "validation_issues": json.dumps([asdict(issue) for issue in issues]) if issues else None,
    }
    if attempt.status != "received":  # Otherwise the reply is saved and can't change.
        outcome |= _reply_columns(reply) if reply else {}
    columns = ", ".join(
        f"{name} = CAST(:{name} AS jsonb)" if name == "validation_issues" else f"{name} = :{name}"
        for name in outcome
    )
    if attempt.status != "received":
        columns += ", finished_at = now()"
    run(connection, f"UPDATE model_calls SET {columns} WHERE id = :id", id=attempt.id, **outcome)


def _finish_role(
    connection: Connection,
    attempt: Row[Any],
    status: RoleStatus,
    output: str | None = None,
    accepted: UUID | None = None,
    error: str | None = None,
) -> None:
    run(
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


def _judgment(connection: Connection, trial_id: UUID) -> HumanJudgment | None:
    found = run(
        connection,
        "SELECT verdict, reasoning, created_at, updated_at FROM human_judgments"
        " WHERE trial_id = :id",
        id=trial_id,
    ).first()
    return None if found is None else HumanJudgment(**found._mapping)


def _trial_record(
    trial: Row[Any],
    roles: Sequence[Row[Any]],
    attempts: Sequence[Row[Any]],
    addenda: Sequence[Row[Any]],
    identities: Mapping[str, Identity | Literal["simulated"]],
    judgment: HumanJudgment | None,
) -> TrialRecord:
    by_id = {role.role_id: role for role in roles}
    configuration = trial.model_configuration
    return TrialRecord(
        id=trial.id,
        mode=trial.mode,
        synthetic=trial.synthetic,
        allowlist_version=configuration["allowlist_version"],
        model_limits=configuration.get("limits", {}),
        snapshot_hash=trial.snapshot_hash,
        recovery_allowed=trial.recovery_allowed,
        status=trial.status,
        error_category=trial.error_category,
        created_at=trial.created_at,
        started_at=trial.started_at,
        finished_at=trial.finished_at,
        published_at=trial.published_at,
        estimated_cost_usd=trial.estimated_cost_usd,
        reserved_cost_usd=trial.reserved_cost_usd,
        roles=tuple(
            _role_record(
                by_id[role.id],
                [
                    _attempt_record(attempt, [a for a in addenda if a.attempt_id == attempt.id])
                    for attempt in attempts
                    if attempt.role_id == role.id
                ],
                identities.get(role.id),
            )
            for role in ROLES
        ),
        human_judgment=judgment,
    )


def _registered(entry: Any) -> RegisteredModel | None:
    return None if entry is None else RegisteredModel.model_validate(entry)


def _models(configuration: Mapping[str, Any]) -> dict[str, RegisteredModel]:
    """The registry entries saved with a trial. Very old trials have none."""
    entries = configuration.get("models", {})
    return {name: RegisteredModel.model_validate(entry) for name, entry in entries.items()}


def _parse_stored(role_id: str, output: Any) -> Any:
    return PARSERS[role_id](json.dumps(output))


def _role_record(
    role: Row[Any],
    attempts: Sequence[AttemptRecord],
    identity: Identity | Literal["simulated"] | None,
) -> RoleRecord:
    output = None if role.output is None else _parse_stored(role.role_id, role.output)
    recovered_from = role.recovered_from_attempt_id and RecoverySource(
        trial_id=role.source_trial_id,
        attempt_id=role.recovered_from_attempt_id,
        attempt_number=role.source_attempt_number,
        model=role.source_model,
        returned_model=role.source_returned_model,
        completed_at=role.source_completed_at,
    )
    return RoleRecord(
        role_id=role.role_id,
        model=role.model,
        status=role.status,
        output=output,
        error_category=role.error_category,
        accepted_attempt_id=role.accepted_attempt_id,
        recovered_from=recovered_from,
        identity=identity,
        started_at=role.started_at,
        finished_at=role.finished_at,
        attempts=tuple(attempts),
    )


def _attempt_record(attempt: Row[Any], addenda: Sequence[Row[Any]]) -> AttemptRecord:
    issues = tuple(Issue(**issue) for issue in attempt.validation_issues or ())
    later = tuple(Addendum(**_fields(Addendum, addendum)) for addendum in addenda)
    values = _fields(AttemptRecord, attempt, except_for={"validation_issues", "addenda"})
    return AttemptRecord(**values, validation_issues=issues, addenda=later)


def _fields(
    record: type, row: Row[Any], except_for: Collection[str] = frozenset()
) -> dict[str, Any]:
    values = {f.name: getattr(row, f.name) for f in fields(record) if f.name not in except_for}
    if values["response_original"] is not None:
        values["response_original"] = bytes(values["response_original"])
    return values


def _total(costs: Iterable[Decimal | None]) -> Decimal:
    return sum((cost for cost in costs if cost is not None), Decimal(0))
