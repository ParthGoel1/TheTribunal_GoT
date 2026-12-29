"""The two private JSON downloads of a finished trial: its protocol and its model calls.

They are built from the saved records alone, so exporting asks no model and changes nothing. What
isn't known is null, never zero. Amounts are US dollars, written as text to keep them exact.
A change to the form of a file needs a new schema version.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel

from app.case_assets import Case
from app.contracts import AdvocateResult, JudgeResult
from app.issues import Issue
from app.journal import RateLimitReason, RecoverySource, RoleStatus, TrialStatus
from app.model_config import Mode
from app.roles import ROLES
from app.snapshots import SnapshotVersions
from app.store import Addendum, AttemptRecord, AttemptStatus, RoleRecord, TrialRecord

NOT_INCLUDED = [
    "The charge sheet, the profiles and the prompts. Their hashes identify the versions used.",
    "The reviewer's own human judgment, and who the reviewer is.",
    "Replies that were rejected or came too late, and the providers' references for the calls.",
]
Identity = Literal["simulated", "verified", "unverified", "conflicting"]


class TrialHeader(BaseModel):
    id: UUID
    mode: Mode
    # True if a fake model wrote every result. They then say nothing about the case.
    simulated: bool
    status: TrialStatus
    error_category: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    # From start to end. Calls run side by side, so this isn't the sum of their durations.
    duration_ms: int | None
    approved_model_list: str
    argument_reuse_allowed: bool
    # Whether all seven results are known to come from the approved models and providers.
    identity: Identity | None


class CaseVersions(BaseModel):
    case: str
    prompts: str | None
    output_format: str | None
    settings: str | None


class Schedule(BaseModel):
    """When calls were sent. It can change how long a trial takes and whether it fails, but not what
    anyone was asked. Null for something that older trials didn't record."""

    parallel_calls: int | None
    # Lower limits of single models, if this trial used them.
    parallel_calls_by_model: Mapping[str, int]
    # Before the one retry, if the provider doesn't say how long to wait.
    busy_wait_seconds: float | None
    other_wait_seconds: float | None
    # A longer wait that the provider asks for ends the participant's attempts.
    longest_requested_wait_seconds: float | None
    # Until when calls could run, counted from the start.
    sending_limit_seconds: float | None

    @classmethod
    def of(cls, settings: Mapping[str, float | None], limits: Mapping[str, int]) -> Self:
        """`settings` are those of `snapshot_schedule`."""
        return cls(
            parallel_calls=settings["concurrency"],
            parallel_calls_by_model=limits,
            busy_wait_seconds=settings["rate_limit_delay_seconds"],
            other_wait_seconds=settings["retry_delay_seconds"],
            longest_requested_wait_seconds=settings["max_retry_after_seconds"],
            sending_limit_seconds=settings["deadline_seconds"],
        )


class CaseReference(BaseModel):
    case_id: str
    title: str
    question: str
    source_sha256: str
    # The case, prompts, output format and settings together.
    snapshot_sha256: str
    versions: CaseVersions


class Origin(BaseModel):
    """Where a reused argument was first written."""

    trial_id: UUID
    attempt_number: int
    model: str
    returned_model: str | None
    completed_at: datetime


class Participant(BaseModel):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    model: str
    status: RoleStatus
    error_category: str | None
    started_at: datetime | None
    finished_at: datetime | None
    attempts: int
    identity: Identity | None
    recovered_from: Origin | None
    # Exactly as saved. Null if this participant gave no valid result.
    output: AdvocateResult | JudgeResult | None


class Protocol(BaseModel):
    schema_name: Literal["tribunal.trial-protocol"] = "tribunal.trial-protocol"
    # 1.1: `versions.settings` no longer covers when calls were sent, which is in `schedule`.
    schema_version: Literal["1.1"] = "1.1"
    exported_at: datetime
    not_included: list[str] = NOT_INCLUDED
    trial: TrialHeader
    case: CaseReference
    schedule: Schedule
    participants: list[Participant]


class Tokens(BaseModel):
    input: int | None
    output: int | None
    # Already counted in `output`. Never add the two up.
    reasoning_included_in_output: int | None


class CallCost(BaseModel):
    # What counts for this call now, once. Null if nobody reported it.
    counted_usd: Decimal | None
    status: Literal["reported", "corrected", "not_sent", "unknown"]
    # As first recorded. A later correction appears only in `counted_usd` and below.
    reported_during_trial_usd: Decimal | None
    # Calculated before the call. The reservation is cautious, but no guaranteed maximum.
    estimated_usd: Decimal | None
    reserved_usd: Decimal | None


class LaterInformation(BaseModel):
    """Learned after the outcome was recorded. It never changes the original record."""

    source: Literal["late_reply", "provider_record"]
    recorded_at: datetime
    returned_model: str | None
    returned_provider: str | None
    finish_reason: str | None
    tokens: Tokens
    reported_cost_usd: Decimal | None


class Call(BaseModel):
    role_id: str
    attempt_number: int
    outcome: AttemptStatus
    # Whether this reply became the participant's result.
    accepted: bool
    error_category: str | None
    validation_issues: list[Issue]
    http_status: int | None
    retry_after_ms: int | None
    rate_limit_reason: RateLimitReason | None
    requested_model: str
    returned_model: str | None
    requested_provider: str | None
    returned_provider: str | None
    requested_settings: Mapping[str, Any] | None
    finish_reason: str | None
    recorded_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    tokens: Tokens
    # Null for a simulated call, because nothing was bought.
    cost: CallCost | None
    later_information: list[LaterInformation]


class ReusedArgument(BaseModel):
    """No call of this trial, and no cost of it either."""

    role_id: str
    recovered_from: Origin


class CallCounts(BaseModel):
    recorded: int
    # Recorded, but the trial's time was up before they could be sent.
    not_sent: int
    succeeded: int
    failed: int
    # These may have been answered and billed.
    uncertain: int
    retries: int


class TokenTotal(BaseModel):
    # Null if no call reported it.
    known: int | None
    # False if a call that was sent didn't report it, so the real total may be higher.
    complete: bool


class TokenTotals(BaseModel):
    input: TokenTotal
    output: TokenTotal
    reasoning_included_in_output: TokenTotal


class CostTotals(BaseModel):
    known_usd: Decimal
    # False if a cost is unknown. The real total may then be higher than the known one.
    complete: bool
    calls_of_unknown_cost: int
    estimated_before_start_usd: Decimal | None
    reserved_before_start_usd: Decimal | None


class Totals(BaseModel):
    calls: CallCounts
    tokens: TokenTotals
    # Null for a simulated trial.
    cost: CostTotals | None


class Ledger(BaseModel):
    schema_name: Literal["tribunal.model-calls"] = "tribunal.model-calls"
    schema_version: Literal["1.0"] = "1.0"
    exported_at: datetime
    not_included: list[str] = NOT_INCLUDED
    currency: Literal["USD"] = "USD"
    trial: TrialHeader
    totals: Totals
    calls: list[Call]
    reused_arguments: list[ReusedArgument]


def protocol(
    trial: TrialRecord,
    case: Case,
    versions: SnapshotVersions,
    schedule: Schedule,
    exported_at: datetime,
) -> Protocol:
    known = {role.id: role for role in ROLES}
    return Protocol(
        exported_at=exported_at,
        trial=_header(trial),
        case=CaseReference(
            case_id=case.case_id,
            title=case.charge_sheet.title,
            question=case.question,
            source_sha256=case.source_sha256,
            snapshot_sha256=trial.snapshot_hash,
            versions=CaseVersions(**vars(versions)),
        ),
        schedule=schedule,
        participants=[
            Participant(
                role_id=role.role_id,
                kind=known[role.role_id].kind,
                side=known[role.role_id].side,
                model=role.model,
                status=role.status,
                error_category=role.error_category,
                started_at=role.started_at,
                finished_at=role.finished_at,
                attempts=len(role.attempts),
                identity=role.identity,
                recovered_from=_origin(role.recovered_from),
                output=role.output,
            )
            for role in trial.roles
        ],
    )


def ledger(trial: TrialRecord, exported_at: datetime) -> Ledger:
    attempts = [attempt for role in trial.roles for attempt in role.attempts]
    return Ledger(
        exported_at=exported_at,
        trial=_header(trial),
        totals=Totals(
            calls=_counts(attempts),
            tokens=TokenTotals(
                input=_token_total(attempts, lambda attempt: attempt.input_tokens),
                output=_token_total(attempts, lambda attempt: attempt.output_tokens),
                reasoning_included_in_output=_token_total(
                    attempts, lambda attempt: attempt.reasoning_tokens
                ),
            ),
            cost=None if trial.synthetic else _cost_totals(trial, attempts),
        ),
        calls=[
            _call(role, attempt, trial.synthetic)
            for role in trial.roles
            for attempt in role.attempts
        ],
        reused_arguments=[
            ReusedArgument(role_id=role.role_id, recovered_from=origin)
            for role in trial.roles
            if (origin := _origin(role.recovered_from))
        ],
    )


def file_name(kind: Literal["protocol", "ledger"], trial: TrialRecord) -> str:
    return f"tribunal-{kind}-{trial.created_at:%Y-%m-%d}-{str(trial.id)[:8]}.json"


def _header(trial: TrialRecord) -> TrialHeader:
    return TrialHeader(
        id=trial.id,
        mode=trial.mode,
        simulated=trial.synthetic,
        status=trial.status,
        error_category=trial.error_category,
        created_at=trial.created_at,
        started_at=trial.started_at,
        finished_at=trial.finished_at,
        duration_ms=_milliseconds(trial.duration),
        approved_model_list=trial.allowlist_version,
        argument_reuse_allowed=trial.recovery_allowed,
        identity=trial.identity,
    )


def _origin(source: RecoverySource | None) -> Origin | None:
    if source is None:
        return None
    return Origin(
        trial_id=source.trial_id,
        attempt_number=source.attempt_number,
        model=source.model,
        returned_model=source.returned_model,
        completed_at=source.completed_at,
    )


def _call(role: RoleRecord, attempt: AttemptRecord, simulated: bool) -> Call:
    category = attempt.error_category
    if category is None and attempt.status == "uncertain":
        category = "outcome_unknown"
    cost = CallCost(
        counted_usd=attempt.latest_cost_usd,
        status=attempt.cost_status,
        reported_during_trial_usd=attempt.actual_cost_usd,
        estimated_usd=attempt.estimated_cost_usd,
        reserved_usd=attempt.reserved_cost_usd,
    )
    return Call(
        role_id=role.role_id,
        attempt_number=attempt.attempt_number,
        outcome=attempt.status,
        accepted=attempt.id == role.accepted_attempt_id,
        error_category=category,
        validation_issues=list(attempt.validation_issues),
        http_status=attempt.http_status,
        retry_after_ms=attempt.retry_after_ms,
        rate_limit_reason=attempt.rate_limit_reason,
        requested_model=attempt.requested_model,
        returned_model=attempt.returned_model,
        requested_provider=(attempt.requested_settings or {}).get("provider"),
        returned_provider=attempt.provider_name,
        requested_settings=attempt.requested_settings,
        finish_reason=attempt.finish_reason,
        recorded_at=attempt.created_at,
        finished_at=attempt.finished_at,
        duration_ms=attempt.latency_ms,
        tokens=_tokens(attempt),
        cost=None if simulated else cost,
        later_information=[
            LaterInformation(
                source=addendum.source,
                recorded_at=addendum.recorded_at,
                returned_model=addendum.returned_model,
                returned_provider=addendum.provider_name,
                finish_reason=addendum.finish_reason,
                tokens=_tokens(addendum),
                reported_cost_usd=addendum.actual_cost_usd,
            )
            for addendum in attempt.addenda
        ],
    )


def _tokens(record: AttemptRecord | Addendum) -> Tokens:
    return Tokens(
        input=record.input_tokens,
        output=record.output_tokens,
        reasoning_included_in_output=record.reasoning_tokens,
    )


def _was_sent(attempt: AttemptRecord) -> bool:
    return attempt.error_category != "not_sent"


def _counts(attempts: Sequence[AttemptRecord]) -> CallCounts:
    sent = [attempt for attempt in attempts if _was_sent(attempt)]

    def ended(status: AttemptStatus) -> int:
        return sum(attempt.status == status for attempt in sent)

    return CallCounts(
        recorded=len(attempts),
        not_sent=len(attempts) - len(sent),
        succeeded=ended("succeeded"),
        failed=ended("failed"),
        uncertain=ended("uncertain"),
        retries=sum(attempt.attempt_number > 1 for attempt in sent),
    )


def _token_total(
    attempts: Iterable[AttemptRecord], tokens: Callable[[AttemptRecord], int | None]
) -> TokenTotal:
    """As recorded during the trial. What came later stands beside its call."""
    counts = [tokens(attempt) for attempt in attempts if _was_sent(attempt)]
    known = [count for count in counts if count is not None]
    nothing_known = bool(counts) and not known
    return TokenTotal(
        known=None if nothing_known else sum(known), complete=len(known) == len(counts)
    )


def _cost_totals(trial: TrialRecord, attempts: Sequence[AttemptRecord]) -> CostTotals:
    return CostTotals(
        known_usd=trial.latest_known_cost_usd,
        complete=trial.latest_cost_is_complete,
        calls_of_unknown_cost=sum(attempt.latest_cost_usd is None for attempt in attempts),
        estimated_before_start_usd=trial.estimated_cost_usd,
        reserved_before_start_usd=trial.reserved_cost_usd,
    )


def _milliseconds(duration: timedelta | None) -> int | None:
    return None if duration is None else max(0, round(duration / timedelta(milliseconds=1)))
