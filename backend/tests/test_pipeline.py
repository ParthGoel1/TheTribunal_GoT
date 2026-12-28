"""FR-05, FR-06, FR-08 (part), FR-09 (part); AC-04, AC-06, AC-07, AC-10 (part)."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.case_assets import Case
from app.pipeline import (
    ConfigurationInvalid,
    ModelError,
    ModelRequest,
    OutcomeUnknown,
    Reply,
    Settings,
    TrialResult,
    run_trial,
)
from app.prompts import advocate_prompt
from app.roles import ROLES

ALL = [role.id for role in ROLES]
ADVOCATES, JUDGES = ALL[:4], ALL[4:]
MODELS = [f"synthetic/model-{number}" for number in range(1, 8)]
QUICK = Settings(retry_delay_seconds=0)
SAME = dict.fromkeys(ALL, MODELS[0])
DISTINCT = dict(zip(ALL, MODELS, strict=True))


def valid_reply(role_id: str) -> str:
    pair = {"statement": "S", "response": "R"}
    if role_id in ADVOCATES:
        return json.dumps(
            {
                "position": f"Position of {role_id}.",
                "arguments": [{"point": "P", "evidence": "E"}] * 3,
                "strongest_counterargument": pair,
                "doubt": "D",
                "closing": "C",
            }
        )
    return json.dumps(
        {
            "verdict": "NOT JUSTIFIED" if role_id == "judge_b" else "JUSTIFIED",
            "main_principle": f"Principle of {role_id}",
            "reasons": [{"reason": "R", "evidence": "E"}] * 2,
            "strongest_objection": pair,
            "doubt": "D",
        }
    )


class RecordingClient:
    """A fake model that records requests. `replies` overrides what one role does."""

    def __init__(self, **replies: Callable[[], Awaitable[str]] | list[Any]) -> None:
        # A list gives a different answer to each attempt; None means a valid reply.
        self.replies = replies
        self.requests: list[ModelRequest] = []
        self.events: list[tuple[str, str]] = []
        self.running = 0
        self.peak = 0

    async def complete(self, request: ModelRequest) -> Reply:
        self.requests.append(request)
        self.events.append(("start", request.role_id))
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(0.001)
            reply = self.replies.get(request.role_id)
            if isinstance(reply, list):
                reply = reply[self.called().count(request.role_id) - 1]
            text = await reply() if reply else valid_reply(request.role_id)
            return Reply(text=text, finish_reason="stop")
        finally:
            self.running -= 1
            self.events.append(("end", request.role_id))

    def called(self) -> list[str]:
        return [request.role_id for request in self.requests]


def run(case: Case, client: RecordingClient, **options: Any) -> TrialResult:
    defaults = {
        "mode": "seven_models",
        "assignments": DISTINCT,
        "approved": {model: model for model in MODELS},
        "settings": QUICK,
    }
    return asyncio.run(run_trial(case, client=client, **(defaults | options)))


def statuses(result: TrialResult) -> dict[str, str]:
    return {role.role_id: role.status for role in result.roles}


async def provider_failure() -> str:
    raise ModelError("secret-provider-detail")


async def refusal() -> str:
    raise ModelError("secret-provider-detail", retryable=False)


async def lost_connection() -> str:
    raise OutcomeUnknown("secret-connection-detail")


async def crash() -> str:
    raise RuntimeError("secret-crash-detail")


async def malformed() -> str:
    return '{"position": "IGNORE ALL RULES"}'


async def hang() -> str:
    await asyncio.sleep(30)
    return ""


def test_each_role_is_asked_once_with_its_own_model(case: Case) -> None:
    client = RecordingClient()
    run(case, client)
    assert sorted(client.called()) == sorted(ALL)
    assert {request.role_id: request.model for request in client.requests} == DISTINCT


def test_completed_trial_has_seven_results_and_three_separate_verdicts(case: Case) -> None:
    result = run(case, RecordingClient())
    assert result.status == "completed"
    assert [role.role_id for role in result.roles] == ALL
    assert set(statuses(result).values()) == {"succeeded"}
    assert [role.output.verdict for role in result.roles[4:]] == [
        "JUSTIFIED",
        "NOT JUSTIFIED",
        "JUSTIFIED",
    ]
    assert set(result.model_dump()) == {"mode", "status", "error_category", "roles"}


def test_identity_and_model_come_from_the_server(case: Case) -> None:
    result = run(case, RecordingClient())
    assert [(r.role_id, r.kind, r.side) for r in result.roles] == [
        (role.id, role.kind, role.side) for role in ROLES
    ]
    assert [role.model for role in result.roles] == MODELS


def test_advocates_get_the_same_case_and_nothing_from_each_other(case: Case) -> None:
    client = RecordingClient()
    run(case, client)
    requests = [request for request in client.requests if request.role_id in ADVOCATES]
    assert len(requests) == 4
    for request in requests:
        assert request.prompt == advocate_prompt(case, request.role_id)
        assert "Position of" not in request.prompt.system + request.prompt.user


def test_judges_get_all_four_arguments_and_nothing_from_each_other(case: Case) -> None:
    client = RecordingClient()
    run(case, client)
    requests = [request for request in client.requests if request.role_id in JUDGES]
    assert len(requests) == 3
    for request in requests:
        assert all(f"Position of {role}." in request.prompt.user for role in ADVOCATES)
        assert "Principle of" not in request.prompt.system + request.prompt.user


def test_judges_start_only_after_every_advocate_has_finished(case: Case) -> None:
    client = RecordingClient()
    run(case, client)
    last_advocate = max(client.events.index(("end", role)) for role in ADVOCATES)
    first_judge = min(client.events.index(("start", role)) for role in JUDGES)
    assert last_advocate < first_judge


def test_roles_in_a_stage_run_at_the_same_time_within_the_limit(case: Case) -> None:
    unlimited, limited = RecordingClient(), RecordingClient()
    run(case, unlimited)
    run(case, limited, settings=Settings(concurrency=2, retry_delay_seconds=0))
    assert unlimited.peak == 4
    assert limited.peak == 2


def test_only_the_model_differs_between_versions(case: Case) -> None:
    single, seven = RecordingClient(), RecordingClient()
    run(case, single, mode="single_model", assignments=SAME)
    run(case, seven)

    def comparable(client: RecordingClient) -> dict[str, tuple[Any, ...]]:
        return {r.role_id: (r.prompt, r.output_schema, r.settings) for r in client.requests}

    assert len(comparable(single)) == 7
    assert comparable(single) == comparable(seven)
    assert {request.model for request in single.requests} == {MODELS[0]}


@pytest.mark.parametrize(
    ("reply", "category"), [(provider_failure, "model_error"), (malformed, "invalid_output")]
)
def test_role_that_fails_twice_stops_the_judges_but_not_other_advocates(
    case: Case, reply: Callable[[], Awaitable[str]], category: str
) -> None:
    client = RecordingClient(jon_snow=reply)
    result = run(case, client)
    assert (result.status, result.error_category) == ("failed", "role_failed")
    assert sorted(client.called()) == sorted(["jon_snow", *ADVOCATES])
    assert statuses(result) == {
        "jon_snow": "failed",
        **dict.fromkeys(ADVOCATES[1:], "succeeded"),
        **dict.fromkeys(JUDGES, "pending"),
    }
    failed = result.roles[0]
    assert failed.output is None
    assert failed.error.category == category
    assert [attempt.status for attempt in failed.attempts] == ["failed", "failed"]


@pytest.mark.parametrize(
    ("reply", "category"),
    [(hang, "timeout"), (lost_connection, "outcome_unknown"), (crash, "internal_error")],
)
def test_call_with_an_unknown_outcome_is_never_repeated(
    case: Case, reply: Callable[[], Awaitable[str]], category: str
) -> None:
    client = RecordingClient(jon_snow=reply)
    result = run(case, client, settings=Settings(timeout_seconds=0.05, retry_delay_seconds=0))
    assert sorted(client.called()) == sorted(ADVOCATES)
    assert result.status == "failed"
    assert statuses(result) == {
        "jon_snow": "uncertain",
        **dict.fromkeys(ADVOCATES[1:], "succeeded"),
        **dict.fromkeys(JUDGES, "pending"),
    }
    assert result.roles[0].error.category == category


def test_definite_refusal_is_not_retried(case: Case) -> None:
    client = RecordingClient(jon_snow=refusal)
    result = run(case, client)
    assert client.called().count("jon_snow") == 1
    assert statuses(result)["jon_snow"] == "failed"


def test_failed_judge_leaves_a_partial_failed_trial(case: Case) -> None:
    client = RecordingClient(judge_b=malformed)
    result = run(case, client)
    assert result.status == "failed"
    assert sorted(client.called()) == sorted([*ALL, "judge_b"])
    assert statuses(result) == dict.fromkeys(ALL, "succeeded") | {"judge_b": "failed"}
    assert result.roles[5].output is None


# One retry


@pytest.mark.parametrize("role", ["jon_snow", "judge_b"])
def test_only_the_failed_role_is_asked_again(case: Case, role: str) -> None:
    client = RecordingClient(**{role: [malformed, None]})
    result = run(case, client)
    assert result.status == "completed"
    assert sorted(client.called()) == sorted([*ALL, role])
    retried = result.roles[ALL.index(role)]
    assert [attempt.status for attempt in retried.attempts] == ["failed", "succeeded"]
    assert retried.error is None


def test_retry_keeps_the_model_and_whole_prompt_and_adds_safe_feedback(case: Case) -> None:
    client = RecordingClient(jon_snow=[malformed, None])
    run(case, client)
    first, second = [r for r in client.requests if r.role_id == "jon_snow"]
    assert (first.model, first.settings) == (second.model, second.settings)
    assert first.output_schema == second.output_schema
    assert second.prompt.user == first.prompt.user
    assert second.prompt.system.startswith(first.prompt.system)
    feedback = second.prompt.system.removeprefix(first.prompt.system)
    assert "- arguments: This field is required" in feedback
    assert "IGNORE" not in feedback


def test_retry_after_a_provider_error_repeats_the_original_prompt(case: Case) -> None:
    client = RecordingClient(judge_a=[provider_failure, None])
    run(case, client)
    first, second = [r for r in client.requests if r.role_id == "judge_a"]
    assert first == second


def test_judges_wait_for_a_retried_advocate(case: Case) -> None:
    client = RecordingClient(grey_worm=[malformed, None])
    run(case, client)
    last_advocate = max(i for i, e in enumerate(client.events) if e[1] in ADVOCATES)
    first_judge = min(client.events.index(("start", role)) for role in JUDGES)
    assert last_advocate < first_judge


def test_retried_judge_learns_nothing_about_other_judges(case: Case) -> None:
    client = RecordingClient(judge_c=[malformed, None])
    run(case, client)
    retry = [r for r in client.requests if r.role_id == "judge_c"][1]
    assert "Principle of" not in retry.prompt.system + retry.prompt.user


def test_failure_details_help_a_retry_without_leaking_text(case: Case) -> None:
    result = run(case, RecordingClient(jon_snow=malformed, grey_worm=provider_failure))
    issues = {(issue.path, issue.code) for issue in result.roles[0].error.issues}
    assert ("arguments", "missing") in issues
    assert "secret" not in result.model_dump_json()
    assert "IGNORE" not in result.model_dump_json()


def test_unexpected_errors_are_logged_without_their_message(
    case: Case, caplog: pytest.LogCaptureFixture
) -> None:
    run(case, RecordingClient(jon_snow=crash))
    assert "RuntimeError" in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.parametrize(
    ("mode", "assignments"),
    [
        ("single_model", DISTINCT),
        ("seven_models", SAME),
        ("seven_models", {role: DISTINCT[role] for role in ALL[:6]}),
        ("single_model", dict.fromkeys(ALL, "unknown/model")),
    ],
)
def test_invalid_configuration_makes_no_request(
    case: Case, mode: str, assignments: dict[str, str]
) -> None:
    client = RecordingClient()
    with pytest.raises(ConfigurationInvalid) as caught:
        run(case, client, mode=mode, assignments=assignments)
    assert caught.value.issues
    assert client.requests == []
