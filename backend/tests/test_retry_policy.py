"""FR-08, NFR-01, NFR-03; AC-09, AC-18: what is repeated, when, and for how long."""

import asyncio
import json
from decimal import Decimal
from typing import Any

import pytest

from app import pipeline
from app.contracts import OutputInvalid
from app.execution import run_stored_trial
from app.journal import CallDetails
from app.pipeline import ModelError, OutcomeUnknown, Reply, Settings
from app.store import SETTLE_MARGIN, TrialEnded
from tests.openrouter_replies import Provider, answer, completion, failure
from tests.test_pipeline import (
    ADVOCATES,
    JUDGES,
    RecordingClient,
    malformed,
    run,
    statuses,
    valid_reply,
)
from tests.test_store_recovery import PAID_SETUP, age, begin, fail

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


@pytest.mark.parametrize("role", ["jon_snow", "judge_b"])
def test_a_cut_off_reply_that_still_parses_is_not_a_result(case, waits, role) -> None:
    """R8A-09: the provider says that more was to come, whatever the text looks like."""

    class CutOff(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            reason = "length" if request.role_id == role else "stop"
            return Reply(text=answer.text, finish_reason=reason)

    client = CutOff()
    result = run(case, client, settings=DEFAULTS)
    assert client.called().count(role) == 1
    [cut] = [r for r in result.roles if r.role_id == role]
    assert (cut.output, cut.error.category, cut.error.issues) == (None, "truncated", ())
    assert result.status == "failed"


@pytest.mark.parametrize("reason", [None, "tool_calls", "error"])
def test_a_broken_reply_that_may_be_incomplete_is_not_repeated(case, waits, reason) -> None:
    """R8A-01: only a reply that is known to be complete is worth correcting."""

    class Unclear(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            broken = request.role_id == "jon_snow"
            return Reply(text="{}", finish_reason=reason) if broken else answer

    client = Unclear()
    result = run(case, client, settings=DEFAULTS)
    assert client.called().count("jon_snow") == 1
    assert result.roles[0].error.category == "invalid_output"


@pytest.mark.parametrize("place", ["top", "choice"])
@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504, 524])
def test_an_error_after_the_provider_accepted_is_asked_only_once(case, waits, code, place) -> None:
    """R8A-01, through the real client: one paid request, not two."""
    error = failure(code)

    def respond(request):
        body = json.loads(request.content)
        if body["model"] != "paid/jon_snow":
            role = body["model"].removeprefix("paid/")
            return answer(body=completion(valid_reply(role), model=body["model"]))
        broken = completion("half", model=body["model"], choice={"finish_reason": "error"})
        if place == "top":
            return answer(body=broken | error, retry_after="1")
        broken["choices"][0] |= error
        return answer(body=broken, retry_after="1")

    provider = Provider(respond)
    models = PAID_SETUP["allowlist"].models
    options = {
        "assignments": PAID_SETUP["assignments"],
        "approved": PAID_SETUP["allowlist"].approved,
    }
    result = run(case, provider.client(*models), settings=DEFAULTS, **options)
    asked = [body["model"] for body in provider.bodies]
    assert asked.count("paid/jon_snow") == 1
    assert (result.roles[0].status, waits) == ("uncertain", [])
    assert result.roles[0].error.category == "provider_error"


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
    assert 30 <= limited <= 35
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
        rate_limit_reason="provider",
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
    kept = ("http_status", "retry_after_ms", "rate_limit_reason", "provider_name")
    for name in (*kept, "provider_request_id"):
        assert getattr(first, name) == getattr(details, name)
    assert (first.reasoning_tokens, first.output_tokens) == (7, 9)
    assert (first.finish_reason, first.actual_cost_usd) == ("error", Decimal("0.004"))
    assert second.status == "succeeded"


def test_an_interrupted_answer_keeps_its_text_usage_and_cost(store, reviewer, start, case) -> None:
    kept = Reply(
        text="half an ans\x00",
        http_status=200,
        returned_model="test/model",
        provider_request_id="gen-1",
        output_tokens=9,
        finish_reason="error",
        actual_cost_usd=Decimal("0.004"),
    )

    async def interrupted() -> str:
        raise OutcomeUnknown("secret", category="provider_error", details=kept)

    trial = start(reviewer, settings=Settings(retry_delay_seconds=0))
    client = RecordingClient(jon_snow=interrupted)
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "failed"
    record = store.get_trial(trial, reviewer)
    [attempt] = record.roles[0].attempts
    assert (attempt.status, attempt.error_category) == ("uncertain", "provider_error")
    assert (record.roles[0].status, record.roles[0].output) == ("uncertain", None)
    assert attempt.original_text == kept.text
    for name in ("http_status", "returned_model", "output_tokens", "actual_cost_usd"):
        assert getattr(attempt, name) == getattr(kept, name)
    assert record.known_cost_usd == Decimal("0.004")


@pytest.mark.parametrize("how", ["uncertain", "failed"])
@pytest.mark.parametrize("text", ["half", None])
def test_evidence_that_arrives_after_the_trial_ended_is_kept(
    store, reviewer, start, how, text
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    store.reconcile_trial(trial, calls_are_over=True)
    facts = {"actual_cost_usd": Decimal("0.004"), "http_status": 200}
    details = CallDetails(**facts) if text is None else Reply(text=text, **facts)
    for _ in range(2):
        with pytest.raises(TrialEnded):
            if how == "failed":
                store.record_failure(attempt, "request_rejected", (), details)
            else:
                store.record_uncertain(attempt, "provider_error", details)
    record = store.get_trial(trial, reviewer)
    [saved] = record.roles[0].attempts
    assert (saved.error_category, saved.actual_cost_usd) == ("interrupted", None)
    [late] = saved.addenda
    assert (late.original_text, late.actual_cost_usd) == (text, Decimal("0.004"))
    assert record.latest_known_cost_usd == Decimal("0.004")


@pytest.mark.parametrize("role", ["jon_snow", "judge_a"])
def test_a_stored_cut_off_reply_keeps_its_evidence_and_is_no_result(
    store, reviewer, start, case, role
) -> None:
    class CutOff(RecordingClient):
        async def complete(self, request):
            answer = await super().complete(request)
            if request.role_id != role:
                return answer
            usage = {"output_tokens": 2000, "actual_cost_usd": Decimal("0.004")}
            return Reply(text=answer.text, finish_reason="length", **usage)

    trial = start(reviewer, settings=Settings(retry_delay_seconds=0))
    client = CutOff()
    assert asyncio.run(run_stored_trial(store, trial, case, client)) == "failed"
    record = next(r for r in store.get_trial(trial, reviewer).roles if r.role_id == role)
    [attempt] = record.attempts
    assert (attempt.status, attempt.error_category) == ("failed", "truncated")
    assert (attempt.original_text, attempt.finish_reason) == (valid_reply(role), "length")
    assert (attempt.output_tokens, attempt.actual_cost_usd) == (2000, Decimal("0.004"))
    assert record.output is None


def test_the_store_itself_refuses_a_cut_off_reply(store, reviewer, start) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin(store, trial)
    cut = Reply(text=valid_reply("jon_snow"), finish_reason="length")
    store.record_reply(attempt, cut)
    # The saved reply decides, even if the caller leaves the reason out.
    for reply in (cut, Reply(text=cut.text)):
        with pytest.raises(OutputInvalid) as caught:
            store.record_success(attempt, reply)
        assert caught.value.category == "truncated"


@pytest.mark.parametrize(
    ("text", "finish_reason", "category"),
    [
        ("{", "length", "truncated"),
        (valid_reply("jon_snow"), "length", "truncated"),
        ("{", "stop", "invalid_json"),
        ("{}", "stop", "invalid_output"),
    ],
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
