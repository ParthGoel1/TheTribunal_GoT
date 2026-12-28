"""What happens during a trial, and where the pipeline writes it down.

The pipeline reports each step to a Journal and never decides how it is kept. MemoryJournal
serves samples and tests; execution.py has the one that saves to PostgreSQL.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from app.contracts import AdvocateResult, JudgeResult
from app.issues import Issue
from app.model_config import Mode
from app.roles import ROLES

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
FailureCategory = Literal["model_error", "invalid_output"]
# These calls may have been answered and billed.
DoubtCategory = Literal["timeout", "outcome_unknown", "internal_error", "interrupted"]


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


class Journal(Protocol):
    """Each method returns only once the step is recorded, or raises to stop the trial."""

    async def advance(self, status: Literal["running_advocates", "running_judges"]) -> None: ...

    async def finish(self, status: TrialStatus, error_category: str | None = None) -> None: ...

    async def begin(self, role_id: str) -> Attempt:
        """Record an attempt. Its call may be sent only after this returns."""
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
        reply: Reply | None = None,
    ) -> None: ...

    async def uncertain(self, attempt: Attempt, category: DoubtCategory) -> None: ...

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

    async def begin(self, role_id: str) -> Attempt:
        role = next(role for role in self.trial.roles if role.role_id == role_id)
        number = len(role.attempts) + 1
        attempts = (*role.attempts, AttemptResult(number=number, status="pending"))
        self._update(role_id, status="running", attempts=attempts)
        return Attempt(uuid4(), role_id, number)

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
        reply: Reply | None = None,
    ) -> None:
        self._end(attempt, "failed", RoleError(category=category, issues=tuple(issues)))
        self._update(attempt.role_id, status="failed")

    async def uncertain(self, attempt: Attempt, category: DoubtCategory) -> None:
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
