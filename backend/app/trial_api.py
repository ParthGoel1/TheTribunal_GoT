"""Start, watch, list, replay, export and rerun the signed-in reviewer's trials.

Reading a trial never calls a model. A trial that belongs to someone else looks missing.
"""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.access import Reviewer
from app.budget import refusal_for
from app.case_api import CaseBriefing, case_briefing
from app.case_assets import Case
from app.contracts import AdvocateResult, JudgeResult
from app.costs import trial_cost
from app.database import storage_status
from app.exports import CaseVersions, Schedule, file_name, ledger, protocol
from app.http_rules import problem, storage_problem
from app.journal import RateLimitReason, RecoverySource, RoleError, RoleStatus, TrialStatus
from app.live import LiveInference
from app.model_api import ConfigurationRequest
from app.model_config import Allowlist, Mode, configuration_issues
from app.pipeline import ConfigurationInvalid, ModelClient, Settings
from app.reruns import Obstacle, rerun_obstacles
from app.roles import ROLES
from app.sample import Behavior
from app.snapshots import (
    SnapshotVersions,
    restore_case,
    snapshot_schedule,
    snapshot_trial,
    snapshot_versions,
)
from app.store import (
    UNSTORABLE,
    ActiveTrialExists,
    AttemptRecord,
    AttemptStatus,
    BudgetRefused,
    HumanVerdict,
    InvalidTransition,
    PaidTrialActive,
    ReviewerNotAllowed,
    RoleRecord,
    TrialNotFound,
    TrialPlan,
    TrialRecord,
    TrialStore,
    TrialSummary,
)
from app.worker import TrialRunner


class StartRequest(ConfigurationRequest):
    # Chosen by the browser once for each start, so that a repeated request can't start twice.
    request_id: UUID
    recovery_allowed: bool = False
    # What the fake model does. Refused for real models.
    behavior: Behavior | None = None


class RerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    # The reviewer has seen the setup and its cost, and wants a new trial.
    confirmed: Literal[True]


class TrialStarted(BaseModel):
    trial_id: UUID


class Estimate(BaseModel):
    """What a trial would cost. Prices of synthetic models are invented, and nothing is paid."""

    synthetic: bool
    estimated_usd: Decimal
    # What would be reserved: a cautious calculation, but no guaranteed limit on the real cost.
    maximum_usd: Decimal
    # Why it would be refused now. Starting the trial decides for certain.
    refusal: Literal["budget_refused", "trial_limit_reached"] | None


class RerunPlan(BaseModel):
    """What a rerun would do. Reading this starts and reserves nothing."""

    mode: Mode
    assignments: Mapping[str, str]
    simulated: bool
    # A rerun is refused if there are any.
    obstacles: list[Obstacle]
    # Whether calls would be sent at other times than in the original. That is no obstacle.
    schedule_changed: bool
    # At current prices. None if a rerun is impossible.
    estimate: Estimate | None


def _storable(text: str) -> str | None:
    """Reasoning exactly as written, or None if it says nothing."""
    if UNSTORABLE.search(text):
        raise ValueError("Contains a character that can't be saved")
    return text if text.strip() else None


class JudgmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: HumanVerdict
    # The same limit as in PostgreSQL.
    reasoning: (
        Annotated[str, StringConstraints(max_length=5000), AfterValidator(_storable)] | None
    ) = None


class JudgmentView(BaseModel):
    """The reviewer's own judgment. Never include it in anything public."""

    verdict: HumanVerdict
    reasoning: str | None
    created_at: datetime
    updated_at: datetime


class CostView(BaseModel):
    """What the provider reported. If `complete` is false, the real total may be higher."""

    known_usd: Decimal
    complete: bool
    # Calculated before the start, and none of the real cost. `maximum_usd` is what was reserved,
    # and the real cost could be higher. None for trials from before costs were calculated.
    estimated_usd: Decimal | None
    maximum_usd: Decimal | None


class CallCostView(BaseModel):
    # None if the provider didn't say. It is never assumed to be zero. A call that was certainly
    # never sent cost nothing. While it is None, the reservation `maximum_usd` counts instead.
    usd: Decimal | None
    status: Literal["reported", "corrected", "not_sent", "unknown"]
    estimated_usd: Decimal | None
    maximum_usd: Decimal | None


class AttemptView(BaseModel):
    number: int
    status: AttemptStatus
    error: RoleError | None
    requested_settings: Mapping[str, Any] | None
    returned_model: str | None
    provider_name: str | None
    provider_request_id: str | None
    finish_reason: str | None
    # Which kind of limit a refused call ran into. Never the provider's own text.
    rate_limit_reason: RateLimitReason | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    # Already part of output_tokens.
    reasoning_tokens: int | None
    # None for a simulated trial.
    cost: CallCostView | None


class RoleView(BaseModel):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    model: str
    status: RoleStatus
    output: AdvocateResult | JudgeResult | None
    attempts: list[AttemptView]
    recovered_from: RecoverySource | None
    # Whether the result is known to come from the approved model and provider. None without one.
    identity: Literal["simulated", "verified", "unverified", "conflicting"] | None
    duration_ms: int | None


class TrialFacts(BaseModel):
    id: UUID
    # From the trial's own snapshot, not from the case that is installed now.
    case_title: str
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
    # Without repeats: one for Version 1, seven for Version 2.
    models: list[str]
    judged: bool
    reused_arguments: int
    # Complete, fresh and from confirmed sources, or simulated throughout. Offered for comparison.
    clean_experiment: bool


class TrialView(TrialFacts):
    question: str
    allowlist_version: str
    snapshot_hash: str
    # Hashes of the parts of the snapshot, to say what differs from another trial.
    versions: CaseVersions
    schedule: Schedule
    recovery_allowed: bool
    # "verified" only if all seven results are. Others are no clean experiments. None until then.
    identity: Literal["simulated", "verified", "unverified"] | None
    roles: list[RoleView]
    # None if the reviewer hasn't saved one. That is not the same as UNDECIDED.
    human_judgment: JudgmentView | None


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
    fake_model: Callable[[Behavior], ModelClient],
    live: LiveInference | None = None,
) -> APIRouter:
    router = APIRouter()
    SignedIn = Annotated[Reviewer, Depends(gate)]

    def ready_store() -> TrialStore:
        if store is None:
            raise storage_problem()
        return store

    @lru_cache(maxsize=16)  # Snapshots never change, and most trials share one.
    def recorded(snapshot_hash: str) -> tuple[Case, SnapshotVersions, dict[str, float | None]]:
        snapshot = ready_store().get_snapshot(snapshot_hash)
        return restore_case(snapshot), snapshot_versions(snapshot), snapshot_schedule(snapshot)

    def schedule_of(trial: TrialRecord) -> Schedule:
        return Schedule.of(recorded(trial.snapshot_hash)[2], trial.model_limits)

    def recorded_case(snapshot_hash: str) -> Case:
        return recorded(snapshot_hash)[0]

    def own_trial(trial_id: str, reviewer: Reviewer) -> TrialRecord:
        try:
            return ready_store().get_trial(UUID(trial_id), reviewer.id)
        except (TrialNotFound, ValueError) as error:
            raise _not_found() from error

    def ended_trial(trial_id: str, reviewer: Reviewer) -> TrialRecord:
        trial = own_trial(trial_id, reviewer)
        if trial.finished_at is None:
            raise problem(409, "trial_running", "This trial is still running.")
        return trial

    def facts(trial: TrialRecord | TrialSummary) -> dict[str, object]:
        title = recorded_case(trial.snapshot_hash).charge_sheet.title
        return _facts(trial) | {"case_title": title}

    def model_client(behavior: Behavior | None) -> ModelClient:
        if allowlist.synthetic:
            return fake_model(behavior or "completed")
        if live is None:
            raise problem(503, "live_models_unavailable", "Real models can’t be used now.")
        if behavior is not None:
            raise problem(422, "simulation_only", "Only a simulated trial can be told what to do.")
        return live.client

    def create(
        reviewer: Reviewer,
        case: Case,
        mode: Mode,
        assignments: Mapping[str, str],
        request_id: UUID,
        recovery_allowed: bool = False,
    ) -> UUID:
        """The one way to start a trial. The store and PostgreSQL apply every limit here."""
        if storage_status(ready_store().engine) != "ready":
            raise storage_problem()
        try:
            return ready_store().start_trial(
                reviewer.id,
                case,
                mode,
                assignments,
                allowlist,
                recovery_allowed=recovery_allowed,
                request_id=request_id,
            )
        except (
            ActiveTrialExists,
            BudgetRefused,
            ConfigurationInvalid,
            InvalidTransition,
            PaidTrialActive,
            ReviewerNotAllowed,
        ) as error:
            raise _refusal(error) from error

    def launched(
        trial_id: UUID, case: Case, client: ModelClient, response: Response
    ) -> TrialStarted:
        if runner is not None:
            runner.launch(trial_id, case, client)
        response.headers["Location"] = f"/api/trials/{trial_id}"
        return TrialStarted(trial_id=trial_id)

    def estimated(
        reviewer: Reviewer, case: Case, mode: Mode, assignments: Mapping[str, str]
    ) -> Estimate:
        try:
            if issues := configuration_issues(mode, assignments, allowlist.approved):
                raise ConfigurationInvalid(issues)
            cost = trial_cost(case, assignments, allowlist.models, Settings())
        except ConfigurationInvalid as error:
            raise _refusal(error) from error
        reason = None
        if not allowlist.synthetic:
            reason = refusal_for(ready_store().engine, reviewer.id, cost.maximum)
        return Estimate(
            synthetic=allowlist.synthetic,
            estimated_usd=cost.estimated,
            maximum_usd=cost.maximum,
            refusal=reason and _public_reason(reason),
        )

    def rerun_setup(trial_id: str, reviewer: Reviewer) -> tuple[TrialPlan, Case, list[Obstacle]]:
        """The original setup, the installed case, and what stops them from fitting together."""
        plan = ready_store().trial_plan(ended_trial(trial_id, reviewer).id)
        case = get_approved_case()
        original = ready_store().get_snapshot(plan.snapshot_hash)
        return plan, case, rerun_obstacles(plan, original, case, allowlist)

    def schedule_changed(plan: TrialPlan, case: Case) -> bool:
        original = Schedule.of(recorded(plan.snapshot_hash)[2], plan.limits)
        limits = {
            model.id: model.max_concurrent_calls
            for model in allowlist.models
            if model.max_concurrent_calls and model.id in plan.assignments.values()
        }
        return original != Schedule.of(snapshot_schedule(snapshot_trial(case, Settings())), limits)

    def create_rerun(trial_id: str, request: RerunRequest, reviewer: Reviewer) -> tuple[UUID, Case]:
        plan, case, obstacles = rerun_setup(trial_id, reviewer)
        if obstacles:
            raise problem(
                409,
                "rerun_incompatible",
                "This trial can’t be run again with the same setup.",
                obstacles=[obstacle.model_dump() for obstacle in obstacles],
            )
        # The installed case is the original one, or there would be an obstacle. The rerun gets a
        # snapshot of its own if calls are scheduled differently now.
        return create(reviewer, case, plan.mode, plan.assignments, request.request_id), case

    @router.post("/api/trials", status_code=202)
    async def start_trial(
        request: StartRequest, reviewer: SignedIn, response: Response
    ) -> TrialStarted:
        """Save a trial and answer at once. It then runs whether or not anyone is watching."""
        client = model_client(request.behavior)
        case = await asyncio.to_thread(get_approved_case)
        trial_id = await asyncio.to_thread(
            create,
            reviewer,
            case,
            request.mode,
            request.assignments,
            request.request_id,
            request.recovery_allowed,
        )
        return launched(trial_id, case, client, response)

    @router.get("/api/trials/{trial_id}/rerun")
    def plan_rerun(trial_id: str, reviewer: SignedIn) -> RerunPlan:
        """The setup of an ended trial, what it would cost now, and whether it can be repeated."""
        plan, case, obstacles = rerun_setup(trial_id, reviewer)
        return RerunPlan(
            mode=plan.mode,
            assignments=plan.assignments,
            simulated=plan.synthetic,
            obstacles=obstacles,
            schedule_changed=schedule_changed(plan, case),
            estimate=None if obstacles else estimated(reviewer, case, plan.mode, plan.assignments),
        )

    @router.post("/api/trials/{trial_id}/rerun", status_code=202)
    async def rerun_trial(
        trial_id: str, request: RerunRequest, reviewer: SignedIn, response: Response
    ) -> TrialStarted:
        """Start a new trial with the setup of an ended one, which stays as it is."""
        client = model_client(None)  # Before anything is saved, because it can refuse.
        new_id, case = await asyncio.to_thread(create_rerun, trial_id, request, reviewer)
        return launched(new_id, case, client, response)

    @router.post("/api/trial-estimates")
    def estimate_trial(request: ConfigurationRequest, reviewer: SignedIn) -> Estimate:
        """Calculate the cost of a trial without storing or sending anything."""
        return estimated(reviewer, get_approved_case(), request.mode, request.assignments)

    @router.get("/api/trials")
    def list_trials(
        reviewer: SignedIn,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        before: UUID | None = None,
    ) -> TrialPage:
        # One more than asked for shows whether there is another page.
        found = ready_store().list_trials(reviewer.id, limit + 1, before)
        page = found[:limit]
        clean = ready_store().clean_experiments([trial.id for trial in page])
        return TrialPage(
            trials=[
                TrialEntry(
                    **facts(trial),
                    models=list(trial.models),
                    judged=trial.judged,
                    reused_arguments=trial.reused_arguments,
                    clean_experiment=trial.id in clean,
                )
                for trial in page
            ],
            next=page[-1].id if len(found) > limit else None,
        )

    @router.get("/api/trials/{trial_id}")
    def get_trial(trial_id: str, reviewer: SignedIn) -> TrialView:
        trial = own_trial(trial_id, reviewer)
        judgment = trial.human_judgment
        case, versions, _ = recorded(trial.snapshot_hash)
        return TrialView(
            **facts(trial),
            question=case.question,
            allowlist_version=trial.allowlist_version,
            snapshot_hash=trial.snapshot_hash,
            versions=CaseVersions(**asdict(versions)),
            schedule=schedule_of(trial),
            recovery_allowed=trial.recovery_allowed,
            identity=trial.identity,
            roles=[_role(role, trial.synthetic) for role in trial.roles],
            human_judgment=judgment and JudgmentView(**asdict(judgment)),
        )

    @router.get("/api/trials/{trial_id}/case")
    def get_trial_case(trial_id: str, reviewer: SignedIn) -> CaseBriefing:
        """The case as this trial used it, even if another version is installed now."""
        return case_briefing(recorded_case(own_trial(trial_id, reviewer).snapshot_hash))

    @router.get("/api/trials/{trial_id}/protocol")
    def export_protocol(trial_id: str, reviewer: SignedIn) -> Response:
        """The setup and every original result of an ended trial, as a file."""
        trial = ended_trial(trial_id, reviewer)
        case, versions, _ = recorded(trial.snapshot_hash)
        exported = protocol(trial, case, versions, schedule_of(trial), datetime.now(UTC))
        return _download(exported, file_name("protocol", trial))

    @router.get("/api/trials/{trial_id}/ledger")
    def export_ledger(trial_id: str, reviewer: SignedIn) -> Response:
        """Every recorded model call of an ended trial, as a file."""
        trial = ended_trial(trial_id, reviewer)
        return _download(ledger(trial, datetime.now(UTC)), file_name("ledger", trial))

    @router.put("/api/trials/{trial_id}/human-judgment")
    def save_judgment(trial_id: str, request: JudgmentRequest, reviewer: SignedIn) -> JudgmentView:
        """Save or replace the reviewer's own judgment. This never calls a model."""
        if storage_status(ready_store().engine) != "ready":
            raise storage_problem()
        try:
            judgment = ready_store().save_judgment(
                UUID(trial_id), reviewer.id, request.verdict, request.reasoning
            )
        except (TrialNotFound, ValueError) as error:
            raise _not_found() from error
        except InvalidTransition as error:
            message = "Only a completed trial can be judged."
            raise problem(409, "trial_not_completed", message) from error
        return JudgmentView(**asdict(judgment))

    return router


def _download(content: BaseModel, name: str) -> Response:
    return Response(
        content.model_dump_json(indent=2) + "\n",
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _not_found() -> HTTPException:
    return problem(404, "trial_not_found", "There is no such trial.")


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
        case BudgetRefused() if _public_reason(str(error)) == "trial_limit_reached":
            message = "You have started as many trials as one day allows. Try again tomorrow."
            return problem(429, "trial_limit_reached", message)
        case BudgetRefused():
            message = "There isn’t enough budget left for this trial, so nothing was started."
            return problem(409, "budget_refused", message)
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


def _public_reason(reason: str) -> Literal["budget_refused", "trial_limit_reached"]:
    """The state of the budget is for the owner, so a reviewer learns only this much."""
    return "trial_limit_reached" if reason == "trial_limit_reached" else "budget_refused"


def _facts(trial: TrialRecord | TrialSummary) -> dict[str, object]:
    duration = trial.duration
    if trial.finished_at is None and trial.started_at is not None:
        duration = datetime.now(UTC) - trial.started_at
    cost = CostView(
        known_usd=trial.latest_known_cost_usd,
        complete=trial.latest_cost_is_complete,
        estimated_usd=trial.estimated_cost_usd,
        maximum_usd=trial.reserved_cost_usd,
    )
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


def _role(role: RoleRecord, simulated: bool) -> RoleView:
    participant = next(known for known in ROLES if known.id == role.role_id)
    timed = role.status == "succeeded" and role.started_at and role.finished_at
    return RoleView(
        role_id=role.role_id,
        kind=participant.kind,
        side=participant.side,
        model=role.model,
        status=role.status,
        output=role.output,
        attempts=[_attempt(attempt, simulated) for attempt in role.attempts],
        recovered_from=role.recovered_from,
        identity=role.identity,
        duration_ms=_milliseconds(role.finished_at - role.started_at) if timed else None,
    )


def _attempt(attempt: AttemptRecord, simulated: bool) -> AttemptView:
    cost = CallCostView(
        usd=attempt.latest_cost_usd,
        status=attempt.cost_status,
        estimated_usd=attempt.estimated_cost_usd,
        maximum_usd=attempt.reserved_cost_usd,
    )
    category = attempt.error_category
    if category is None and attempt.status == "uncertain":
        category = "outcome_unknown"
    return AttemptView(
        number=attempt.attempt_number,
        status=attempt.status,
        error=RoleError(category=category, issues=attempt.validation_issues) if category else None,
        requested_settings=attempt.requested_settings,
        returned_model=attempt.returned_model,
        provider_name=attempt.provider_name,
        provider_request_id=attempt.provider_request_id,
        finish_reason=attempt.finish_reason,
        rate_limit_reason=attempt.rate_limit_reason,
        latency_ms=attempt.latency_ms,
        input_tokens=attempt.input_tokens,
        output_tokens=attempt.output_tokens,
        reasoning_tokens=attempt.reasoning_tokens,
        cost=None if simulated else cost,
    )


def _milliseconds(duration: timedelta | None) -> int | None:
    return None if duration is None else max(0, round(duration / timedelta(milliseconds=1)))
