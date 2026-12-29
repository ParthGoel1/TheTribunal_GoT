"""What happens during a trial, and where the pipeline writes it down.

The pipeline reports each step to a Journal and never decides how it is kept. MemoryJournal
serves samples and tests; execution.py has the one that saves to PostgreSQL.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from typing import TYPE_CHECKING, Literal, Protocol, get_args
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from app.contracts import AdvocateResult, JudgeResult
from app.issues import Issue
from app.model_config import Mode
from app.roles import ROLES

if TYPE_CHECKING:
    from app.pipeline import ModelRequest

logger = logging.getLogger(__name__)

TrialStatus = Literal[
    "queued",
    "running_advocates",
    "running_judges",
    "completed",
    "completed_recovered",
    "failed",
]
RoleStatus = Literal["pending", "running", "succeeded", "recovered", "failed", "uncertain"]
# These calls certainly gave no usable result.
FailureCategory = Literal[
    # The reply itself.
    "invalid_json",
    "invalid_output",
    "truncated",
    "content_refused",
    # Not what was approved.
    "wrong_model",
    "wrong_provider",
    # Refused before any work began. It often passes, so one retry can help.
    "rate_limited",
    "provider_unavailable",
    # Needs the owner.
    "authentication_failed",
    "insufficient_credits",
    "request_rejected",
    # Never sent: when its record was saved, it no longer fitted before the deadline.
    "not_sent",
    # Anything else, for example an answer in an unknown form.
    "model_error",
]
# These calls may have been answered and billed.
DoubtCategory = Literal[
    "timeout",
    "outcome_unknown",
    "internal_error",
    "interrupted",
    # An error that came after, or perhaps after, the provider had begun to work on the answer.
    "provider_error",
]


# Why a service was too busy, in our own words. The provider's text is never kept.
RateLimitReason = Literal[
    # The provider of the model.
    "provider",
    # A limit that the account's administrator has set.
    "account",
    # A temporary limit for accounts that have only just added credit.
    "new_account",
    # Credit that is held by calls in progress.
    "held_credit",
    # It gave no reason, or one that we don't know.
    "unspecified",
]


# The largest values the database columns hold.
MAX_COUNT = 2**31 - 1
MAX_COST_USD = Decimal("999999")
COST_STEP = Decimal("0.00000001")
MAX_NAME_LENGTH = 500
NAMES = ("returned_model", "provider_name", "provider_request_id", "finish_reason")
NUMBERS = (
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "latency_ms",
    "http_status",
    "retry_after_ms",
)


@dataclass(frozen=True, kw_only=True)
class CallDetails:
    """What a provider says about a call. Anything missing or unusable is None, never zero.

    Values are cleaned here, before anything is saved, so that odd details can't cost a reply.
    """

    returned_model: str | None = None
    provider_name: str | None = None
    provider_request_id: str | None = None
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    # Already part of output_tokens.
    reasoning_tokens: int | None = None
    actual_cost_usd: Decimal | None = None
    latency_ms: int | None = None
    http_status: int | None = None
    retry_after_ms: int | None = None
    rate_limit_reason: RateLimitReason | None = None

    def __post_init__(self) -> None:
        ignored = []
        for names, clean in (
            (NAMES, _name),
            (NUMBERS, _whole_number),
            (("actual_cost_usd",), _cost),
            (("rate_limit_reason",), _reason),
        ):
            for name in names:
                value = getattr(self, name)
                usable = None if value is None else clean(value)
                if value is not None and usable is None:
                    ignored.append(name)
                object.__setattr__(self, name, usable)
        if ignored:
            # The values come from outside, so record only which ones were unusable.
            logger.warning("Unusable call details are treated as unknown: %s", ", ".join(ignored))


@dataclass(frozen=True, kw_only=True)
class Reply(CallDetails):
    """What a provider returned: the exact text, and whatever else is known about the call."""

    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("A reply needs its text")
        super().__post_init__()


def _name(value: object) -> str | None:
    usable = isinstance(value, str) and value.strip() and len(value) <= MAX_NAME_LENGTH
    return value if usable else None


def _whole_number(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= MAX_COUNT else None


def _reason(value: object) -> str | None:
    return value if value in get_args(RateLimitReason) else None


def _cost(value: object) -> Decimal | None:
    """Rounded up to the precision that is stored, so that a tiny cost never becomes zero."""
    if type(value) not in {int, float, Decimal}:
        return None
    cost = Decimal(repr(value) if isinstance(value, float) else value)
    if not cost.is_finite() or not 0 <= cost <= MAX_COST_USD:
        return None
    return abs(cost).quantize(COST_STEP, rounding=ROUND_CEILING)


@dataclass(frozen=True)
class Attempt:
    id: UUID
    role_id: str
    number: int


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RecoverySource(Frozen):
    """Where a reused argument was first produced."""

    trial_id: UUID
    attempt_id: UUID
    attempt_number: int
    model: str
    returned_model: str | None
    completed_at: datetime


class RoleError(Frozen):
    category: FailureCategory | DoubtCategory
    issues: tuple[Issue, ...] = ()


class AttemptResult(Frozen):
    number: int
    status: Literal["pending", "received", "succeeded", "failed", "uncertain"]
    error: RoleError | None = None


class RoleResult(Frozen):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    model: str
    status: RoleStatus = "pending"
    output: AdvocateResult | JudgeResult | None = None
    attempts: tuple[AttemptResult, ...] = ()
    recovered_from: RecoverySource | None = None

    @property
    def error(self) -> RoleError | None:
        """Why the role has no result, if it has none."""
        return self.attempts[-1].error if self.attempts and self.output is None else None


class TrialResult(Frozen):
    """Seven separate results. There is deliberately no combined verdict."""

    mode: Mode
    status: TrialStatus
    error_category: str | None = None
    roles: tuple[RoleResult, ...]


class TrialStopped(Exception):
    """No further call may be sent in this trial. Calls in progress still finish."""

    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


class Journal(Protocol):
    """Each method returns only once the step is recorded, or raises to stop the trial."""

    async def advance(self, status: Literal["running_advocates", "running_judges"]) -> None: ...

    async def finish(self, status: TrialStatus, error_category: str | None = None) -> None: ...

    async def begin(self, request: "ModelRequest") -> Attempt:
        """Record an attempt. Its call may be sent only after this returns.

        Raises TrialStopped if the call isn't allowed."""
        ...

    async def not_sent(self, attempt: Attempt) -> None:
        """Record that this call was certainly never sent, so that it cost nothing."""
        ...

    async def received(self, attempt: Attempt, reply: Reply) -> None: ...

    async def succeeded(
        self, attempt: Attempt, reply: Reply, output: AdvocateResult | JudgeResult
    ) -> None: ...

    async def failed(
        self,
        attempt: Attempt,
        category: FailureCategory,
        issues: Sequence[Issue] = (),
        reply: CallDetails | None = None,
    ) -> None: ...

    async def uncertain(
        self, attempt: Attempt, category: DoubtCategory, reply: CallDetails | None = None
    ) -> None: ...

    async def recover(self, role_id: str) -> AdvocateResult | None:
        """Reuse an earlier argument if the reviewer chose that and a compatible one exists."""
        ...


class MemoryJournal:
    """Keeps a trial in memory. `earlier` holds arguments that may be reused, if any."""

    def __init__(
        self,
        mode: Mode,
        assignments: Mapping[str, str],
        earlier: Mapping[str, tuple[AdvocateResult, RecoverySource]] | None = None,
    ) -> None:
        self.earlier = earlier or {}
        self.trial = TrialResult(
            mode=mode,
            status="queued",
            roles=tuple(
                RoleResult(
                    role_id=role.id, kind=role.kind, side=role.side, model=assignments[role.id]
                )
                for role in ROLES
            ),
        )

    async def advance(self, status: Literal["running_advocates", "running_judges"]) -> None:
        self.trial = self.trial.model_copy(update={"status": status})

    async def finish(self, status: TrialStatus, error_category: str | None = None) -> None:
        self.trial = self.trial.model_copy(
            update={"status": status, "error_category": error_category}
        )

    async def begin(self, request: "ModelRequest") -> Attempt:
        role_id = request.role_id
        role = next(role for role in self.trial.roles if role.role_id == role_id)
        number = len(role.attempts) + 1
        attempts = (*role.attempts, AttemptResult(number=number, status="pending"))
        self._update(role_id, status="running", attempts=attempts)
        return Attempt(uuid4(), role_id, number)

    async def not_sent(self, attempt: Attempt) -> None:
        await self.failed(attempt, "not_sent")

    async def received(self, attempt: Attempt, reply: Reply) -> None:
        self._end(attempt, "received")

    async def succeeded(
        self, attempt: Attempt, reply: Reply, output: AdvocateResult | JudgeResult
    ) -> None:
        self._end(attempt, "succeeded")
        self._update(attempt.role_id, status="succeeded", output=output)

    async def failed(
        self,
        attempt: Attempt,
        category: FailureCategory,
        issues: Sequence[Issue] = (),
        reply: CallDetails | None = None,
    ) -> None:
        self._end(attempt, "failed", RoleError(category=category, issues=tuple(issues)))
        self._update(attempt.role_id, status="failed")

    async def uncertain(
        self, attempt: Attempt, category: DoubtCategory, reply: CallDetails | None = None
    ) -> None:
        self._end(attempt, "uncertain", RoleError(category=category))
        self._update(attempt.role_id, status="uncertain")

    async def recover(self, role_id: str) -> AdvocateResult | None:
        if role_id not in self.earlier:
            return None
        output, source = self.earlier[role_id]
        self._update(role_id, status="recovered", output=output, recovered_from=source)
        return output

    def _end(self, attempt: Attempt, status: str, error: RoleError | None = None) -> None:
        role = next(role for role in self.trial.roles if role.role_id == attempt.role_id)
        ended = role.attempts[-1].model_copy(update={"status": status, "error": error})
        self._update(attempt.role_id, attempts=(*role.attempts[:-1], ended))

    def _update(self, role_id: str, **changes: object) -> None:
        roles = tuple(
            role.model_copy(update=changes) if role.role_id == role_id else role
            for role in self.trial.roles
        )
        self.trial = self.trial.model_copy(update={"roles": roles})
