"""The fixed two-stage workflow: four independent advocates, then three independent judges.

Both versions use this one pipeline; only the role-to-model mapping differs. A role gets one
retry, and only after a failure that is certain. A call with an unknown outcome is never repeated,
because it may have been answered and billed.
"""

import asyncio
import logging
from collections.abc import Callable, Collection, Coroutine, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Protocol

from pydantic import Field

from app.case_assets import Case
from app.contracts import (
    AdvocateResult,
    JudgeResult,
    OutputInvalid,
    parse_advocate_result,
    parse_judge_result,
)
from app.issues import Issue
from app.journal import (
    DoubtCategory,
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

OUTPUT_SCHEMAS = {
    "advocate": AdvocateResult.model_json_schema(),
    "judge": JudgeResult.model_json_schema(),
}


class Settings(Frozen):
    """Requested settings, identical for every role and both versions.

    The values are provisional until real models are chosen.
    """

    temperature: Annotated[float, Field(ge=0, le=2)] = 0.7
    max_output_tokens: Annotated[int, Field(gt=0)] = DEFAULT_OUTPUT_TOKENS
    timeout_seconds: Annotated[float, Field(gt=0)] = 90
    concurrency: Annotated[int, Field(ge=1)] = 4
    retry_delay_seconds: Annotated[float, Field(ge=0)] = 1


@dataclass(frozen=True)
class ModelRequest:
    """One stateless request. `role_id` is for our records and is not part of the prompt."""

    role_id: str
    model: str
    prompt: Prompt
    output_schema: dict[str, Any] = field(hash=False)
    settings: Settings


class ModelError(Exception):
    """The call certainly produced no reply: it was refused, or it was never sent."""

    def __init__(self, message: str = "", *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class OutcomeUnknown(Exception):
    """The request was sent, but it isn't known whether it was answered and billed."""


class ModelClient(Protocol):
    async def complete(self, request: ModelRequest) -> Reply:
        """Send one request, once. A client must not retry by itself.

        Raise ModelError only when it is certain that no reply was produced. Any other error,
        including a timeout, counts as an unknown outcome.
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
    approved: Collection[str],
    client: ModelClient,
    settings: Settings | None = None,
) -> TrialResult:
    """Run a trial that is kept only in memory."""
    if issues := configuration_issues(mode, assignments, approved):
        raise ConfigurationInvalid(issues)
    journal = MemoryJournal(mode, assignments)
    await conduct_trial(case, assignments, client, settings or Settings(), journal)
    return journal.trial


async def conduct_trial(
    case: Case,
    assignments: Mapping[str, str],
    client: ModelClient,
    settings: Settings,
    journal: Journal,
) -> None:
    """Run both stages, reporting each step to the journal. If the journal can't record a step,
    its error ends the trial after the calls already in progress have settled."""
    try:
        await _run_stages(case, assignments, client, settings, journal)
    except TrialStopped as stop:
        await journal.finish("failed", stop.category)


async def _run_stages(
    case: Case,
    assignments: Mapping[str, str],
    client: ModelClient,
    settings: Settings,
    journal: Journal,
) -> None:
    limit = asyncio.Semaphore(settings.concurrency)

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
        return _play_role(request, parse, client, journal, limit)

    async def advocate(role: Role) -> tuple[AdvocateResult | None, bool]:
        """Return the argument, and whether it was reused."""
        argument = await play(role, advocate_prompt(case, role.id), parse_advocate_result)
        if argument is not None:
            return argument, False
        return await journal.recover(role.id), True

    await journal.advance("running_advocates")
    results = await _settle_all(advocate(role) for role in ADVOCATES)
    arguments = {
        role.id: argument
        for role, (argument, _) in zip(ADVOCATES, results, strict=True)
        if argument is not None
    }
    if len(arguments) < len(ADVOCATES):
        return await journal.finish("failed", "role_failed")

    await journal.advance("running_judges")
    judgments = await _settle_all(
        play(role, judge_prompt(case, role.id, arguments), parse_judge_result) for role in JUDGES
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
    limit: asyncio.Semaphore,
) -> T | None:
    """Ask one role, with at most one retry. Returns None if there is no valid result."""
    original = request.prompt
    while True:
        async with limit:
            attempt = await journal.begin(request)
            reply = await _call(request, client)
            if isinstance(reply, ModelError):
                await journal.failed(attempt, "model_error")
                if not reply.retryable:
                    return None
            elif isinstance(reply, str):
                await journal.uncertain(attempt, reply)
                return None
            else:
                # Saved before it is checked, so that a paid reply can't be lost by what follows.
                await journal.received(attempt, reply)
                try:
                    output = parse(reply.text)
                except OutputInvalid as error:
                    await journal.failed(attempt, "invalid_output", error.issues, reply)
                    request = replace(request, prompt=retry_prompt(original, error.issues))
                else:
                    await journal.succeeded(attempt, reply, output)
                    return output
        if attempt.number >= MAX_ATTEMPTS:
            return None
        if isinstance(reply, ModelError):
            await asyncio.sleep(request.settings.retry_delay_seconds)


async def _call(request: ModelRequest, client: ModelClient) -> Reply | ModelError | DoubtCategory:
    """Make one call. Error messages may hold provider or model text, so they are not kept."""
    try:
        async with asyncio.timeout(request.settings.timeout_seconds):
            return await client.complete(request)
    except ModelError as error:
        return error
    except TimeoutError:
        return "timeout"
    except OutcomeUnknown:
        return "outcome_unknown"
    except Exception as error:
        logger.error("Role %s failed unexpectedly: %s", request.role_id, type(error).__name__)
        return "internal_error"
