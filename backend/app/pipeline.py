"""The fixed two-stage workflow: four independent advocates, then three independent judges.

Both versions use this one pipeline; only the role-to-model mapping differs. A role gets one
retry, and only after a refusal before any work began or a complete reply in the wrong format. A
call with an unknown or interrupted outcome is never repeated, because it may have been billed.
"""

import asyncio
import logging
import random
from collections.abc import Callable, Coroutine, Iterable, Mapping
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass, field, replace
from time import monotonic
from typing import Annotated, Any, Protocol

from pydantic import Field

from app.case_assets import Case
from app.contracts import (
    AdvocateResult,
    JudgeResult,
    OutputInvalid,
    check_response,
    parse_advocate_result,
    parse_judge_result,
)
from app.issues import Issue
from app.journal import (
    CallDetails,
    DoubtCategory,
    FailureCategory,
    Frozen,
    Journal,
    MemoryJournal,
    Reply,
    TrialResult,
    TrialStopped,
)
from app.model_config import DEFAULT_OUTPUT_TOKENS, Mode, configuration_issues
from app.prompts import (
    ADVOCATES,
    JUDGES,
    MAX_ATTEMPTS,
    Prompt,
    advocate_prompt,
    judge_prompt,
    retry_prompt,
)
from app.roles import Role

logger = logging.getLogger(__name__)

# The finish reason of a reply that its model completed. OpenRouter uses the same names for all.
COMPLETE = "stop"

OUTPUT_SCHEMAS = {
    "advocate": AdvocateResult.model_json_schema(),
    "judge": JudgeResult.model_json_schema(),
}


# Spreads retries, so that roles refused together don't all come back at the same moment.
MAX_JITTER_SECONDS = 5


class Settings(Frozen):
    """Requested settings, identical for every role and both versions.

    The values are provisional until real models are chosen.
    """

    temperature: Annotated[float, Field(ge=0, le=2)] = 0.7
    max_output_tokens: Annotated[int, Field(gt=0)] = DEFAULT_OUTPUT_TOKENS
    # One call. Provisional until real models have been measured.
    timeout_seconds: Annotated[float, Field(gt=0)] = 90
    # Of all models together. The list of approved models can set a lower limit for one of them.
    concurrency: Annotated[int, Field(ge=1)] = 4
    # Before the one retry, if the provider doesn't say how long to wait.
    retry_delay_seconds: Annotated[float, Field(ge=0)] = 2
    rate_limit_delay_seconds: Annotated[float, Field(ge=0)] = 30
    # A longer requested wait ends the role instead.
    max_retry_after_seconds: Annotated[float, Field(ge=0)] = 60
    # Until when calls may run, counted from the start of the trial. No call is sent that could
    # still be running then. Two stages of two calls and one wait take at most 490 seconds; the
    # rest is for saving. Roles that take turns can need longer, and are then cut short here. The
    # last results may still be saved after it (see docs/inference.md).
    deadline_seconds: Annotated[float, Field(gt=0)] = 540

    @property
    def longest_wait_seconds(self) -> float:
        """The longest time in which a healthy trial may have no call in progress."""
        delays = (self.retry_delay_seconds, self.rate_limit_delay_seconds)
        return max(*delays, self.max_retry_after_seconds) + MAX_JITTER_SECONDS


@dataclass(frozen=True)
class ModelRequest:
    """One stateless request. `role_id` is for our records and is not part of the prompt."""

    role_id: str
    model: str
    prompt: Prompt
    output_schema: dict[str, Any] = field(hash=False)
    settings: Settings


class ModelError(Exception):
    """The call certainly gave no usable reply.

    It is `retryable` only if the request never left or was refused before any work began.
    Otherwise it may have cost something, and `details` holds whatever the provider said about it.
    """

    def __init__(
        self,
        message: str = "",
        *,
        retryable: bool = True,
        category: FailureCategory = "model_error",
        retry_after: float | None = None,
        details: CallDetails | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.category = category
        self.retry_after = retry_after
        self.details = details


class OutcomeUnknown(Exception):
    """The request was sent, and it may have been answered and billed. It is never repeated.

    `details` holds what is known, for example half an answer and its cost.
    """

    def __init__(
        self,
        message: str = "",
        *,
        category: DoubtCategory = "outcome_unknown",
        details: CallDetails | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.details = details


class ModelClient(Protocol):
    async def complete(self, request: ModelRequest) -> Reply:
        """Send one request, once. A client must not retry by itself.

        Raise a retryable ModelError only when it is certain that no work was done. Any other
        error, including a timeout, counts as an unknown outcome.
        """
        ...


class ConfigurationInvalid(Exception):
    def __init__(self, issues: tuple[Issue, ...]) -> None:
        super().__init__(f"Configuration is not valid ({len(issues)} issues)")
        self.issues = issues


async def run_trial(
    case: Case,
    mode: Mode,
    assignments: Mapping[str, str],
    approved: Mapping[str, str],
    client: ModelClient,
    settings: Settings | None = None,
    limits: Mapping[str, int] | None = None,
) -> TrialResult:
    """Run a trial that is kept only in memory."""
    if issues := configuration_issues(mode, assignments, approved):
        raise ConfigurationInvalid(issues)
    journal = MemoryJournal(mode, assignments)
    await conduct_trial(case, assignments, client, settings or Settings(), journal, limits)
    return journal.trial


async def conduct_trial(
    case: Case,
    assignments: Mapping[str, str],
    client: ModelClient,
    settings: Settings,
    journal: Journal,
    limits: Mapping[str, int] | None = None,
) -> None:
    """Run both stages, reporting each step to the journal. If the journal can't record a step,
    its error ends the trial after the calls already in progress have settled.

    `limits` says how many roles may ask one model at the same time. The others wait for their
    turn. That changes only when a role is asked, never what it is asked."""
    try:
        await _run_stages(case, assignments, client, settings, journal, limits or {})
    except TrialStopped as stop:
        await journal.finish("failed", stop.category)


async def _run_stages(
    case: Case,
    assignments: Mapping[str, str],
    client: ModelClient,
    settings: Settings,
    journal: Journal,
    limits: Mapping[str, int],
) -> None:
    schedule = _Schedule(settings, limits)
    clock = _Clock(settings)

    def play[T: AdvocateResult | JudgeResult](
        role: Role, prompt: Prompt, parse: Callable[[str], T]
    ) -> Coroutine[Any, Any, T | None]:
        request = ModelRequest(
            role_id=role.id,
            model=assignments[role.id],
            prompt=prompt,
            output_schema=OUTPUT_SCHEMAS[role.kind],
            settings=settings,
        )
        return _play_role(request, parse, client, journal, schedule, clock)

    async def advocate(role: Role) -> tuple[AdvocateResult | None, bool]:
        """Return the argument, and whether it was reused."""
        argument = await play(role, advocate_prompt(case, role.id), parse_advocate_result)
        if argument is not None:
            return argument, False
        return await journal.recover(role.id), True

    await journal.advance("running_advocates")
    results = await _settle_all(schedule.watch(advocate(role)) for role in ADVOCATES)
    arguments = {
        role.id: argument
        for role, (argument, _) in zip(ADVOCATES, results, strict=True)
        if argument is not None
    }
    if len(arguments) < len(ADVOCATES):
        return await journal.finish("failed", "role_failed")

    await journal.advance("running_judges")
    judgments = await _settle_all(
        schedule.watch(play(role, judge_prompt(case, role.id, arguments), parse_judge_result))
        for role in JUDGES
    )
    if None in judgments:
        return await journal.finish("failed", "role_failed")
    reused = any(was_reused for _, was_reused in results)
    await journal.finish("completed_recovered" if reused else "completed")


async def _settle_all[T](tasks: Iterable[Coroutine[Any, Any, T]]) -> list[T]:
    """Wait for every role, so that one failure never discards another role's work."""
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    for outcome in outcomes:
        if isinstance(outcome, BaseException):
            raise outcome
    return outcomes


async def _play_role[T: AdvocateResult | JudgeResult](
    request: ModelRequest,
    parse: Callable[[str], T],
    client: ModelClient,
    journal: Journal,
    schedule: "_Schedule",
    clock: "_Clock",
) -> T | None:
    """Ask one role once its model is free, with at most one retry. Returns None if there is no
    valid result."""
    # Kept while the role waits for its retry. Otherwise the next one would ask a model that is
    # known to be busy, and use up one of its own two attempts.
    async with schedule.turn(request.model):
        return await _ask(request, parse, client, journal, schedule, clock)


async def _ask[T: AdvocateResult | JudgeResult](
    request: ModelRequest,
    parse: Callable[[str], T],
    client: ModelClient,
    journal: Journal,
    schedule: "_Schedule",
    clock: "_Clock",
) -> T | None:
    original = request.prompt
    while True:
        async with schedule.calls:
            schedule.check()
            if not clock.allows_call():
                raise TrialStopped("deadline_passed")
            attempt = await journal.begin(request)
            # Recording it can take most of a minute. Nothing may be awaited between this check and
            # the call, so an attempt is either recorded as unsent or counts as possibly billed.
            if not clock.allows_call():
                await journal.not_sent(attempt)
                raise TrialStopped("deadline_passed")
            reply = await call_model(request, client)
            if isinstance(reply, ModelError):
                await journal.failed(attempt, reply.category, (), reply.details)
                if not reply.retryable:
                    return None
            elif isinstance(reply, OutcomeUnknown):
                await journal.uncertain(attempt, reply.category, reply.details)
                return None
            else:
                # Saved before it is checked, so that a paid reply can't be lost by what follows.
                await journal.received(attempt, reply)
                try:
                    output = check_response(parse, reply.text, reply.finish_reason)
                except OutputInvalid as error:
                    await journal.failed(attempt, error.category, error.issues, reply)
                    if reply.finish_reason != COMPLETE:
                        # The same limit would cut it off again, or it was interrupted.
                        return None
                    request = replace(request, prompt=retry_prompt(original, error.issues))
                else:
                    await journal.succeeded(attempt, reply, output)
                    return output
        if attempt.number >= MAX_ATTEMPTS:
            return None
        wait = _wait_before_retry(reply, request.settings) if isinstance(reply, ModelError) else 0
        if wait is None or not clock.allows_call(wait):
            return None
        if wait:
            await _pause(wait)


class _Schedule:
    """Decides when each role of one trial may ask. It never sees a prompt or an answer."""

    def __init__(self, settings: Settings, limits: Mapping[str, int]) -> None:
        self.calls = asyncio.Semaphore(settings.concurrency)
        self._turns = {model: asyncio.Semaphore(limit) for model, limit in limits.items()}
        self._stopped_by: Exception | None = None

    def turn(self, model: str) -> AbstractAsyncContextManager[Any]:
        return self._turns.get(model) or nullcontext()

    async def watch[T](self, role: Coroutine[Any, Any, T]) -> T:
        """Remember an error that ends the trial, so that no role still waiting asks after it."""
        try:
            return await role
        except Exception as error:
            self._stopped_by = self._stopped_by or error
            raise

    def check(self) -> None:
        if self._stopped_by is not None:
            raise self._stopped_by


class _Clock:
    """The deadline of one trial, counted from when it starts to run."""

    def __init__(self, settings: Settings) -> None:
        self.call_seconds = settings.timeout_seconds
        self.ends = monotonic() + settings.deadline_seconds

    def allows_call(self, wait: float = 0) -> bool:
        """Whether a call sent after this wait must be over by the deadline."""
        return monotonic() + wait + self.call_seconds <= self.ends


def _wait_before_retry(error: ModelError, settings: Settings) -> float | None:
    """None if the provider asks for more patience than a trial has."""
    if error.retry_after is not None:
        delay = error.retry_after
        if delay > settings.max_retry_after_seconds:
            return None
    elif error.category == "rate_limited":
        delay = settings.rate_limit_delay_seconds
    else:
        delay = settings.retry_delay_seconds
    return delay + random.uniform(0, min(delay, MAX_JITTER_SECONDS))


async def _pause(seconds: float) -> None:
    await asyncio.sleep(seconds)


async def call_model(
    request: ModelRequest, client: ModelClient
) -> Reply | ModelError | OutcomeUnknown:
    """Make one call. Error messages may hold provider or model text, so they are not kept."""
    try:
        async with asyncio.timeout(request.settings.timeout_seconds):
            return await client.complete(request)
    except (ModelError, OutcomeUnknown) as error:
        return error
    except TimeoutError:
        return OutcomeUnknown(category="timeout")
    except Exception as error:
        logger.error("Role %s failed unexpectedly: %s", request.role_id, type(error).__name__)
        return OutcomeUnknown(category="internal_error")
