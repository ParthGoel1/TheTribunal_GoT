"""Start, watch, list and replay the signed-in reviewer's trials.

Reading a trial never calls a model. A trial that belongs to someone else looks missing.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from app.access import Reviewer
from app.case_assets import Case
from app.contracts import AdvocateResult, JudgeResult
from app.database import storage_status
from app.http_rules import problem, storage_problem
from app.journal import RecoverySource, RoleError, RoleStatus, TrialStatus
from app.model_api import ConfigurationRequest
from app.model_config import Allowlist, Mode
from app.pipeline import ConfigurationInvalid, ModelClient
from app.roles import ROLES
from app.sample import Behavior
from app.store import (
    ActiveTrialExists,
    AttemptRecord,
    AttemptStatus,
    InvalidTransition,
    PaidTrialActive,
    ReviewerNotAllowed,
    RoleRecord,
    TrialNotFound,
    TrialRecord,
    TrialStore,
    TrialSummary,
)
from app.worker import TrialRunner


class StartRequest(ConfigurationRequest):
    # Chosen by the browser once for each start, so that a repeated request can't start twice.
    request_id: UUID
    recovery_allowed: bool = False
    # What the fake model does. It has no meaning for real models.
    behavior: Behavior = "completed"


class TrialStarted(BaseModel):
    trial_id: UUID


class CostView(BaseModel):
    """What the provider reported. If `complete` is false, the real total may be higher."""

    known_usd: Decimal
    complete: bool


class AttemptView(BaseModel):
    number: int
    status: AttemptStatus
    error: RoleError | None
    returned_model: str | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None


class RoleView(BaseModel):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    model: str
    status: RoleStatus
    output: AdvocateResult | JudgeResult | None
    attempts: list[AttemptView]
    recovered_from: RecoverySource | None
    duration_ms: int | None


class TrialFacts(BaseModel):
    id: UUID
    mode: Mode
    # True if a fake model wrote every result.
    simulated: bool
    status: TrialStatus
    error_category: str | None
    created_at: datetime
    finished_at: datetime | None
    # The time so far while the trial runs. None if it is unknown.
    duration_ms: int | None
    # None for a simulated trial, because nothing was bought.
    cost: CostView | None


class TrialEntry(TrialFacts):
    reused_arguments: int


class TrialView(TrialFacts):
    allowlist_version: str
    snapshot_hash: str
    recovery_allowed: bool
    roles: list[RoleView]


class TrialPage(BaseModel):
    trials: list[TrialEntry]
    # Pass this as `before` to get the next page.
    next: UUID | None


def trial_router(
    store: TrialStore | None,
    runner: TrialRunner | None,
    gate: Callable[..., Reviewer],
    get_approved_case: Callable[[], Case],
    allowlist: Allowlist,
    model_factory: Callable[[Behavior], ModelClient],
) -> APIRouter:
    router = APIRouter()
    SignedIn = Annotated[Reviewer, Depends(gate)]

    def ready_store() -> TrialStore:
        if store is None:
            raise storage_problem()
        return store

    def create(request: StartRequest, reviewer: Reviewer) -> tuple[UUID, Case]:
        if not allowlist.synthetic:
            raise problem(503, "live_models_unavailable", "Real models can’t be used yet.")
        case = get_approved_case()
        if storage_status(ready_store().engine) != "ready":
            raise storage_problem()
        try:
            trial_id = ready_store().start_trial(
                reviewer.id,
                case,
                request.mode,
                request.assignments,
                allowlist,
                recovery_allowed=request.recovery_allowed,
                request_id=request.request_id,
            )
        except (
            ActiveTrialExists,
            ConfigurationInvalid,
            InvalidTransition,
            PaidTrialActive,
            ReviewerNotAllowed,
        ) as error:
            raise _refusal(error) from error
        return trial_id, case

    @router.post("/api/trials", status_code=202)
    async def start_trial(
        request: StartRequest, reviewer: SignedIn, response: Response
    ) -> TrialStarted:
        """Save a trial and answer at once. It then runs whether or not anyone is watching."""
        trial_id, case = await asyncio.to_thread(create, request, reviewer)
        if runner is not None:
            runner.launch(trial_id, case, model_factory(request.behavior))
        response.headers["Location"] = f"/api/trials/{trial_id}"
        return TrialStarted(trial_id=trial_id)

    @router.get("/api/trials")
    def list_trials(
        reviewer: SignedIn,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        before: UUID | None = None,
    ) -> TrialPage:
        # One more than asked for shows whether there is another page.
        found = ready_store().list_trials(reviewer.id, limit + 1, before)
        page = found[:limit]
        return TrialPage(
            trials=[
                TrialEntry(**_facts(trial), reused_arguments=trial.reused_arguments)
                for trial in page
            ],
            next=page[-1].id if len(found) > limit else None,
        )

    @router.get("/api/trials/{trial_id}")
    def get_trial(trial_id: str, reviewer: SignedIn) -> TrialView:
        try:
            trial = ready_store().get_trial(UUID(trial_id), reviewer.id)
        except (TrialNotFound, ValueError) as error:
            raise problem(404, "trial_not_found", "There is no such trial.") from error
        return TrialView(
            **_facts(trial),
            allowlist_version=trial.allowlist_version,
            snapshot_hash=trial.snapshot_hash,
            recovery_allowed=trial.recovery_allowed,
            roles=[_role(role) for role in trial.roles],
        )

    return router


def _refusal(error: Exception) -> HTTPException:
    match error:
        case ActiveTrialExists():
            return problem(
                409,
                "active_trial",
                "You already have a trial in progress.",
                trial_id=str(error.trial_id),
            )
        case PaidTrialActive():
            return problem(409, "tribunal_busy", "Another trial is running. Try again later.")
        case ConfigurationInvalid():
            issues = [
                {"path": issue.path, "code": issue.code, "message": issue.message}
                for issue in error.issues
            ]
            return problem(422, "configuration_invalid", "Check the models.", issues=issues)
        case ReviewerNotAllowed():
            return problem(401, "session_ended", "This session has ended. Sign in again.")
        case _:
            return problem(409, "try_again", "Your other trial has just finished. Try again.")


def _facts(trial: TrialRecord | TrialSummary) -> dict[str, object]:
    duration = trial.duration
    if trial.finished_at is None and trial.started_at is not None:
        duration = datetime.now(UTC) - trial.started_at
    cost = CostView(known_usd=trial.known_cost_usd, complete=trial.cost_is_complete)
    return {
        "id": trial.id,
        "mode": trial.mode,
        "simulated": trial.synthetic,
        "status": trial.status,
        "error_category": trial.error_category,
        "created_at": trial.created_at,
        "finished_at": trial.finished_at,
        "duration_ms": _milliseconds(duration),
        "cost": None if trial.synthetic else cost,
    }


def _role(role: RoleRecord) -> RoleView:
    participant = next(known for known in ROLES if known.id == role.role_id)
    timed = role.status == "succeeded" and role.started_at and role.finished_at
    return RoleView(
        role_id=role.role_id,
        kind=participant.kind,
        side=participant.side,
        model=role.model,
        status=role.status,
        output=role.output,
        attempts=[_attempt(attempt) for attempt in role.attempts],
        recovered_from=role.recovered_from,
        duration_ms=_milliseconds(role.finished_at - role.started_at) if timed else None,
    )


def _attempt(attempt: AttemptRecord) -> AttemptView:
    category = attempt.error_category
    if category is None and attempt.status == "uncertain":
        category = "outcome_unknown"
    return AttemptView(
        number=attempt.attempt_number,
        status=attempt.status,
        error=RoleError(category=category, issues=attempt.validation_issues) if category else None,
        returned_model=attempt.returned_model,
        latency_ms=attempt.latency_ms,
        input_tokens=attempt.input_tokens,
        output_tokens=attempt.output_tokens,
    )


def _milliseconds(duration: timedelta | None) -> int | None:
    return None if duration is None else max(0, round(duration / timedelta(milliseconds=1)))
