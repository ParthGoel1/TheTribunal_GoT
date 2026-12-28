"""The fixed two-stage workflow: four independent advocates, then three independent judges.

Both versions use this one pipeline; only the role-to-model mapping differs. Each role gets one
request. Retries, recovery, storage and call records are added in later turns.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.case_assets import Case
from app.contracts import (
    AdvocateResult,
    JudgeResult,
    OutputInvalid,
    parse_advocate_result,
    parse_judge_result,
)
from app.issues import Issue
from app.model_config import Mode, configuration_issues
from app.prompts import ADVOCATES, JUDGES, Prompt, advocate_prompt, judge_prompt
from app.roles import Role

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # One retry. PostgreSQL enforces the same limit.

OUTPUT_SCHEMAS = {
    "advocate": AdvocateResult.model_json_schema(),
    "judge": JudgeResult.model_json_schema(),
}


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Settings(_Frozen):
    """Requested settings, identical for every role and both versions.

    The values are provisional until real models are chosen.
    """

    temperature: Annotated[float, Field(ge=0, le=2)] = 0.7
    max_output_tokens: Annotated[int, Field(gt=0)] = 2000
    timeout_seconds: Annotated[float, Field(gt=0)] = 90
    concurrency: Annotated[int, Field(ge=1)] = 4


@dataclass(frozen=True)
class ModelRequest:
    """One stateless request. `role_id` is for our records and is not part of the prompt."""

    role_id: str
    model: str
    prompt: Prompt
    output_schema: dict[str, Any] = field(hash=False)
    settings: Settings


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


class ModelError(Exception):
    """The provider could not produce a reply."""


class ModelClient(Protocol):
    async def complete(self, request: ModelRequest) -> str:
        """Return the model's raw reply or raise ModelError."""
        ...


class ConfigurationInvalid(Exception):
    def __init__(self, issues: tuple[Issue, ...]) -> None:
        super().__init__(f"Configuration is not valid ({len(issues)} issues)")
        self.issues = issues


class RoleError(_Frozen):
    category: Literal["model_error", "timeout", "invalid_output", "internal_error"]
    issues: tuple[Issue, ...] = ()


class RecoverySource(_Frozen):
    """Where a reused argument was first produced."""

    trial_id: UUID
    attempt_id: UUID
    attempt_number: int
    model: str
    returned_model: str | None
    completed_at: datetime


class RoleResult(_Frozen):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    model: str
    status: Literal["pending", "succeeded", "failed"]
    output: AdvocateResult | JudgeResult | None = None
    error: RoleError | None = None


class TrialResult(_Frozen):
    """Seven separate results. There is deliberately no combined verdict."""

    mode: Mode
    status: Literal["completed", "failed"]
    roles: tuple[RoleResult, ...]


async def run_trial(
    case: Case,
    mode: Mode,
    assignments: Mapping[str, str],
    approved: Collection[str],
    client: ModelClient,
    settings: Settings | None = None,
) -> TrialResult:
    if issues := configuration_issues(mode, assignments, approved):
        raise ConfigurationInvalid(issues)
    settings = settings or Settings()
    limit = asyncio.Semaphore(settings.concurrency)

    async def ask(
        role: Role, prompt: Prompt, parse: Callable[[str], AdvocateResult | JudgeResult]
    ) -> RoleResult:
        request = ModelRequest(
            role_id=role.id,
            model=assignments[role.id],
            prompt=prompt,
            output_schema=OUTPUT_SCHEMAS[role.kind],
            settings=settings,
        )
        async with limit:
            return await _settle(role, request, client, parse)

    # Each stage waits for every role to settle, so one failure never discards another's work.
    advocates = await _gather(
        ask(role, advocate_prompt(case, role.id), parse_advocate_result) for role in ADVOCATES
    )
    arguments = {
        result.role_id: result.output
        for result in advocates
        if isinstance(result.output, AdvocateResult)
    }
    if len(arguments) == len(ADVOCATES):
        judges = await _gather(
            ask(role, judge_prompt(case, role.id, arguments), parse_judge_result) for role in JUDGES
        )
    else:
        judges = tuple(_result(role, assignments[role.id], "pending") for role in JUDGES)

    roles = advocates + judges
    completed = all(role.status == "succeeded" for role in roles)
    return TrialResult(mode=mode, status="completed" if completed else "failed", roles=roles)


async def _gather(tasks: Iterable[Awaitable[RoleResult]]) -> tuple[RoleResult, ...]:
    return tuple(await asyncio.gather(*tasks))


async def _settle(
    role: Role,
    request: ModelRequest,
    client: ModelClient,
    parse: Callable[[str], AdvocateResult | JudgeResult],
) -> RoleResult:
    """Turn any outcome of one request into a result, without repeating untrusted text."""
    try:
        async with asyncio.timeout(request.settings.timeout_seconds):
            raw = await client.complete(request)
        return _result(role, request.model, "succeeded", output=parse(raw))
    except OutputInvalid as error:
        failure = RoleError(category="invalid_output", issues=error.issues)
    except TimeoutError:
        failure = RoleError(category="timeout")
    except ModelError:
        failure = RoleError(category="model_error")
    except Exception as error:
        # The message may hold provider or model text, so record only the type.
        logger.error("Role %s failed unexpectedly: %s", role.id, type(error).__name__)
        failure = RoleError(category="internal_error")
    return _result(role, request.model, "failed", error=failure)


def _result(
    role: Role,
    model: str,
    status: Literal["pending", "succeeded", "failed"],
    output: AdvocateResult | JudgeResult | None = None,
    error: RoleError | None = None,
) -> RoleResult:
    return RoleResult(
        role_id=role.id,
        kind=role.kind,
        side=role.side,
        model=model,
        status=status,
        output=output,
        error=error,
    )
