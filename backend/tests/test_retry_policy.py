"""FR-08, NFR-01, NFR-03; AC-09, AC-18: what is repeated, when, and for how long."""

import asyncio
import json
from decimal import Decimal
from typing import Any

import pytest

from app import pipeline
from app.execution import run_stored_trial
from app.journal import CallDetails
from app.pipeline import ModelError, Reply, Settings
from app.store import SETTLE_MARGIN
from tests.test_pipeline import (
    ADVOCATES,
    JUDGES,
    RecordingClient,
    malformed,
    run,
    statuses,
)
from tests.test_store_recovery import age, begin, fail

DEFAULTS = Settings()


class Clock:
    """Stands in for the time, so that waiting takes none."""

    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    async def pause(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(pipeline, "_pause", clock.pause)
    monkeypatch.setattr(pipeline, "monotonic", lambda: clock.now)
    return clock


@pytest.fixture
def waits(clock: Clock) -> list[float]:
    return clock.waits


def failing(category: str, retryable: bool = True, retry_after: float | None = None) -> Any:
    async def fail_so() -> str:
        raise ModelError("secret", retryable=retryable, category=category, retry_after=retry_after)

    return fail_so


# Which failures are repeated


@pytest.mark.parametrize("category", ["rate_limited", "provider_unavailable"])
def test_a_passing_problem_gets_one_retry(case, waits, category) -> None:
    client = RecordingClient(jon_snow=[failing(category), None])
    result = run(case, client, settings=DEFAULTS)
    assert result.status == "completed"
    first, second = [r for r in client.requests if r.role_id == "jon_snow"]
    assert first == second
    assert result.roles[0].attempts[0].error.category == category


@pytest.mark.parametrize(
    "category",
    ["authentication_failed", "insufficient_credits", "request_rejected", "content_refused"],
)
def test_a_lasting_problem_is_not_repeated(case, waits, category) -> None:
    client = RecordingClient(jon_snow=failing(category, retryable=False))
    result = run(case, client, settings=DEFAULTS)
    assert client.called().count("jon_snow") == 1
    assert result.roles[0].error.category == category
    assert waits == []


@pytest.mark.parametrize("text", ["", '{"position": "cut o', "null"])
def test_a_cut_off_reply_is_not_repeated_with_the_same_limit(case, waits, text) -> None:
    class CutOff(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            cut = request.role_id == "jon_snow"
            return Reply(text=text, finish_reason="length") if cut else answer

    client = CutOff()
    result = run(case, client, settings=DEFAULTS)
    assert client.called().count("jon_snow") == 1
    assert result.roles[0].error.category == "truncated"
    assert statuses(result)["grey_worm"] == "succeeded"


def test_a_complete_reply_that_just_fits_the_limit_is_accepted(case, waits) -> None:
    class JustFits(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            return Reply(text=answer.text, finish_reason="length")

    assert run(case, JustFits(), settings=DEFAULTS).status == "completed"


def test_broken_json_and_a_broken_contract_are_told_apart(case, waits) -> None:
    async def prose() -> str:
        return "I think that he was right."

    client = RecordingClient(jon_snow=[prose, None], grey_worm=[malformed, None])
    result = run(case, client, settings=DEFAULTS)
    assert result.status == "completed"
    assert result.roles[0].attempts[0].error.category == "invalid_json"
    assert result.roles[3].attempts[0].error.category == "invalid_output"
    retries = [r for r in client.requests if "rejected because" in r.prompt.system]
    assert {r.role_id for r in retries} == {"jon_snow", "grey_worm"}
    assert waits == []  # The service is fine, so there is nothing to wait for.


# How long to wait


def test_the_requested_wait_is_respected(case, waits) -> None:
    run(
        case,
        RecordingClient(jon_snow=[failing("rate_limited", retry_after=42), None]),
        settings=DEFAULTS,
    )
    [wait] = waits
    assert 42 <= wait <= 47


def test_other_waits_depend_on_the_problem(case, waits) -> None:
    run(case, RecordingClient(jon_snow=[failing("rate_limited"), None]), settings=DEFAULTS)
    run(case, RecordingClient(jon_snow=[failing("provider_unavailable"), None]), settings=DEFAULTS)
    limited, unavailable = waits
    assert 15 <= limited <= 20
    assert 2 <= unavailable <= 4


def test_roles_that_failed_together_do_not_return_together(case, waits) -> None:
    run(
        case,
        RecordingClient(**{role: [failing("rate_limited"), None] for role in ADVOCATES}),
        settings=DEFAULTS,
    )
    assert len(set(waits)) == 4


def test_a_wait_that_is_too_long_is_not_shortened(case, waits) -> None:
    """Asking too early would only fail again."""
    client = RecordingClient(jon_snow=failing("rate_limited", retry_after=61))
    result = run(case, client, settings=DEFAULTS)
    assert client.called().count("jon_snow") == 1
    assert result.roles[0].error.category == "rate_limited"
    assert waits == []


# The deadline of the whole trial


def test_the_slowest_allowed_trial_fits_before_the_deadline() -> None:
    stage = 2 * DEFAULTS.timeout_seconds + DEFAULTS.longest_wait_seconds
    assert 2 * stage <= DEFAULTS.deadline_seconds
    # What is left covers slow saves of about ten seconds between each of the steps.
    assert DEFAULTS.deadline_seconds - 2 * stage >= 45


def test_no_retry_starts_that_could_pass_the_deadline(case, waits) -> None:
    settings = Settings(deadline_seconds=100, timeout_seconds=90)
    client = RecordingClient(jon_snow=failing("rate_limited", retry_after=11))
    result = run(case, client, settings=settings)
    assert client.called().count("jon_snow") == 1
    assert (result.status, result.error_category) == ("failed", "role_failed")


def test_no_judge_is_asked_after_the_deadline(case, clock) -> None:
    settings = Settings(deadline_seconds=100, timeout_seconds=60)

    class Slow(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            clock.now += 15
            return answer

    client = Slow()
    result = run(case, client, settings=settings)
    assert sorted(client.called()) == sorted(ADVOCATES)
    assert (result.status, result.error_category) == ("failed", "deadline_passed")
    assert statuses(result) == dict.fromkeys(ADVOCATES, "succeeded") | dict.fromkeys(
        JUDGES, "pending"
    )


def test_older_settings_can_still_be_read() -> None:
    older = {
        "temperature": 0.7,
        "max_output_tokens": 2000,
        "timeout_seconds": 90,
        "concurrency": 4,
        "retry_delay_seconds": 1,
    }
    assert Settings.model_validate(json.loads(json.dumps(older))).deadline_seconds == 540


# Stored trials


def test_a_failure_keeps_what_the_provider_said_about_it(store, reviewer, start, case) -> None:
    details = CallDetails(
        http_status=429,
        retry_after_ms=0,
        provider_name="Test Provider",
        provider_request_id="gen-1",
        reasoning_tokens=7,
        output_tokens=9,
        finish_reason="error",
        actual_cost_usd=Decimal("0.004"),
    )

    async def limited() -> str:
        raise ModelError(category="rate_limited", retry_after=0, details=details)

    trial = start(reviewer, settings=Settings(retry_delay_seconds=0))
    asyncio.run(run_stored_trial(store, trial, case, RecordingClient(jon_snow=[limited, None])))
    first, second = store.get_trial(trial, reviewer).roles[0].attempts
    assert (first.status, first.error_category) == ("failed", "rate_limited")
    for name in ("http_status", "retry_after_ms", "provider_name", "provider_request_id"):
        assert getattr(first, name) == getattr(details, name)
    assert (first.reasoning_tokens, first.output_tokens) == (7, 9)
    assert (first.finish_reason, first.actual_cost_usd) == ("error", Decimal("0.004"))
    assert second.status == "succeeded"


@pytest.mark.parametrize(
    ("text", "finish_reason", "category"),
    [("{", "length", "truncated"), ("{", "stop", "invalid_json"), ("{}", "stop", "invalid_output")],
)
def test_a_saved_reply_is_judged_the_same_after_a_crash(
    store, reviewer, start, text, finish_reason, category
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    store.record_reply(begin(store, trial), Reply(text=text, finish_reason=finish_reason))
    store.reconcile_trial(trial, calls_are_over=True)
    [attempt] = store.get_trial(trial, reviewer).roles[0].attempts
    assert attempt.error_category == category


def test_a_trial_waiting_to_retry_is_not_mistaken_for_an_interrupted_one(
    store, reviewer, start
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    age(store, 1000)
    fail(store, trial)
    age(store, SETTLE_MARGIN.total_seconds() + DEFAULTS.longest_wait_seconds - 5)
    assert store.reconcile_trial(trial) is None
    age(store, 10)
    assert store.reconcile_trial(trial) == "failed"
