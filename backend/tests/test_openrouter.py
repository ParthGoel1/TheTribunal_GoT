"""FR-05, FR-10, NFR-02; AC-10, AC-11, AC-18, AC-27: what is sent to OpenRouter, and what its
answers mean. Every answer is invented, and no test reaches the network."""

import asyncio
import logging
import socket
import time
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from app.openrouter import MAX_REPLY_BYTES, URL, OpenRouterClient
from app.pipeline import (
    OUTPUT_SCHEMAS,
    ModelError,
    ModelRequest,
    OutcomeUnknown,
    Reply,
    Settings,
)
from app.prompts import Prompt
from tests.models import paid_model
from tests.openrouter_replies import KEY, Provider, answer, completion, failure

MODEL = paid_model()


def request(settings: Settings | None = None, model: str = MODEL.id) -> ModelRequest:
    prompt = Prompt(system="Private system text", user="Private user text")
    return ModelRequest(
        "jon_snow", model, prompt, OUTPUT_SCHEMAS["advocate"], settings or Settings()
    )


def complete(provider: Provider, model=MODEL, settings: Settings | None = None) -> Reply:
    return asyncio.run(provider.client(model).complete(request(settings, model.id)))


def doubtful(respond: Any, model=MODEL) -> OutcomeUnknown:
    provider = Provider(respond)
    with pytest.raises(OutcomeUnknown) as caught:
        complete(provider, model)
    assert len(provider.requests) == 1
    return caught.value


def refused(respond: Any, model=MODEL) -> ModelError:
    provider = Provider(respond)
    with pytest.raises(ModelError) as caught:
        complete(provider, model)
    assert len(provider.requests) <= 1, "the client never repeats a request by itself"
    return caught.value


# What is sent


def test_the_request_asks_for_exactly_what_was_approved() -> None:
    provider = Provider(answer(body=completion()))
    complete(provider)
    [sent], [body] = provider.requests, provider.bodies
    assert (sent.method, str(sent.url)) == ("POST", URL)
    assert URL == "https://openrouter.ai/api/v1/chat/completions"
    assert sent.headers["Authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "test/model",
        "messages": [
            {"role": "system", "content": "Private system text"},
            {"role": "user", "content": "Private user text"},
        ],
        "max_tokens": 2000,
        "temperature": 0.7,
        "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "advocate_result",
                "strict": True,
                "schema": OUTPUT_SCHEMAS["advocate"],
            },
        },
        "provider": {
            "only": ["test-provider"],
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
            "max_price": {"prompt": "0.40", "completion": "1.60"},
        },
    }


def test_nothing_personal_accompanies_the_request() -> None:
    provider = Provider(answer(body=completion()))
    complete(provider)
    names = {name.lower() for name in provider.requests[0].headers}
    assert not names & {"http-referer", "referer", "x-title", "cookie"}


def test_a_models_own_settings_are_used() -> None:
    model = paid_model(
        parameters=["max_tokens", "response_format", "structured_outputs", "reasoning"],
        reasoning={"effort": "low", "within_output_limit": True},
        output_limit=6000,
    )
    provider = Provider(answer(body=completion()))
    complete(provider, model)
    [body] = provider.bodies
    assert "temperature" not in body  # It has none, and would be refused with it.
    assert body["reasoning"] == {"effort": "low", "exclude": True}
    assert body["max_tokens"] == 6000


@pytest.mark.parametrize("changes", [{"status": "proposed"}, {"pricing": None}])
def test_an_unusable_model_is_never_requested(changes) -> None:
    provider = Provider(answer(body=completion()))
    with pytest.raises(ModelError) as caught:
        complete(provider, paid_model(**changes))
    assert provider.requests == []
    assert (caught.value.category, caught.value.retryable) == ("request_rejected", False)


def test_an_unknown_model_is_never_requested() -> None:
    provider = Provider(answer(body=completion()))
    with pytest.raises(ModelError):
        asyncio.run(provider.client(MODEL).complete(request(model="test/other")))
    assert provider.requests == []


@pytest.mark.parametrize("key", ["", "  ", "two\nlines", "sp ace", "ключ"])
def test_a_malformed_key_is_refused_without_repeating_it(key) -> None:
    with pytest.raises(ValueError) as caught:
        OpenRouterClient(key, [MODEL])
    assert not key.strip() or key not in str(caught.value)


# Answers


def test_a_complete_answer_keeps_its_details() -> None:
    reply = complete(Provider(answer(body=completion('{"a": 1}'))))
    assert reply.text == '{"a": 1}'
    assert (reply.returned_model, reply.provider_name) == ("test/model", "Test Provider")
    assert (reply.provider_request_id, reply.finish_reason) == ("gen-1", "stop")
    assert (reply.input_tokens, reply.output_tokens, reply.reasoning_tokens) == (1200, 300, 120)
    assert reply.actual_cost_usd == Decimal("0.00096")
    assert (reply.http_status, reply.retry_after_ms) == (200, None)
    assert reply.latency_ms is not None


@pytest.mark.parametrize("usage", [None, [], "free", {"cost": "free", "prompt_tokens": -1}])
def test_missing_or_odd_usage_is_unknown_and_never_zero(usage) -> None:
    reply = complete(Provider(answer(body=completion("text") | {"usage": usage})))
    assert reply.text == "text"
    assert (reply.actual_cost_usd, reply.input_tokens, reply.reasoning_tokens) == (None,) * 3


def test_only_the_answer_itself_is_essential() -> None:
    reply = complete(Provider(answer(body={"choices": [{"message": {"content": "text"}}]})))
    assert reply.text == "text"
    assert (reply.returned_model, reply.provider_name, reply.finish_reason) == (None,) * 3


def test_a_price_that_leaves_something_out_is_not_a_cost() -> None:
    """With an own provider key, OpenRouter reports only its fee."""
    body = completion(usage={"is_byok": True, "cost": 0})
    assert complete(Provider(answer(body=body))).actual_cost_usd is None


@pytest.mark.parametrize("content", ["", None])
def test_a_cut_off_answer_reports_why_it_is_empty(content) -> None:
    body = completion(content, choice={"finish_reason": "length"})
    reply = complete(Provider(answer(body=body)))
    assert (reply.text, reply.finish_reason) == ("", "length")
    assert reply.actual_cost_usd == Decimal("0.00096")


@pytest.mark.parametrize(
    ("changes", "category"),
    [
        ({"model": "test/other"}, "wrong_model"),
        ({"model": "test/model:nitro"}, "wrong_model"),
        ({"provider": "Someone Else"}, "wrong_provider"),
    ],
)
def test_a_substitute_is_refused_and_recorded(changes, category) -> None:
    error = refused(answer(body=completion("text", **changes)))
    assert (error.category, error.retryable) == (category, False)
    assert isinstance(error.details, Reply) and error.details.text == "text"
    assert error.details.returned_model == changes.get("model", "test/model")
    assert error.details.actual_cost_usd == Decimal("0.00096")


@pytest.mark.parametrize("name", ["test-provider", "Test Provider", "test provider"])
def test_the_provider_may_be_named_either_way(name) -> None:
    assert complete(Provider(answer(body=completion(provider=name)))).provider_name == name


def test_a_dated_name_of_the_same_model_is_accepted() -> None:
    model = paid_model(canonical_slug="test/model-2026-12-01")
    reply = complete(Provider(answer(body=completion(model="test/model-2026-12-01"))), model)
    assert reply.returned_model == "test/model-2026-12-01"


@pytest.mark.parametrize(
    "changes",
    [{"message": {"refusal": "I can’t."}}, {"choice": {"finish_reason": "content_filter"}}],
)
def test_a_refusal_is_not_repeated(changes) -> None:
    error = refused(answer(body=completion(None, **changes)))
    assert (error.category, error.retryable) == ("content_refused", False)
    assert error.details.actual_cost_usd == Decimal("0.00096")


@pytest.mark.parametrize(
    "body",
    [
        [],
        {},
        {"choices": []},
        {"choices": "x"},
        {"choices": [None]},
        {"choices": [{"message": None}]},
        {"choices": [{"message": {"content": [{"type": "text"}]}}]},
    ],
)
def test_an_answer_in_an_unknown_form_has_an_unknown_outcome(body) -> None:
    error = doubtful(answer(body=body))
    assert error.category == "outcome_unknown"
    assert error.details.http_status == 200


# Errors inside an answer with status 200. The provider had accepted the request by then, so it may
# have started to write, whatever the error says.

TEMPORARY = [408, 429, 500, 502, 503, 504, 524, 529]


@pytest.mark.parametrize("code", [*TEMPORARY, "502", None, 0, True])
@pytest.mark.parametrize("place", ["top", "choice"])
def test_an_error_inside_an_answer_is_never_a_confirmed_refusal(code, place) -> None:
    """R8A-01: such a call may have been billed, so nothing may repeat it."""
    error = failure(code)
    body = completion("half an ans", choice={"finish_reason": "error"})
    if place == "top":
        body |= error
    else:
        body["choices"][0] |= error
    caught = doubtful(answer(body=body, retry_after="5"))
    assert caught.category == "provider_error"
    kept = caught.details
    assert isinstance(kept, Reply) and kept.text == "half an ans"
    assert kept.actual_cost_usd == Decimal("0.00096")
    assert (kept.output_tokens, kept.reasoning_tokens) == (300, 120)
    assert (kept.provider_request_id, kept.finish_reason) == ("gen-1", "error")
    assert (kept.returned_model, kept.provider_name) == ("test/model", "Test Provider")
    assert (kept.http_status, kept.retry_after_ms) == (200, 5000)


@pytest.mark.parametrize("code", TEMPORARY)
@pytest.mark.parametrize(
    "rest", [{}, {"usage": None}, {"usage": {"completion_tokens": 0, "cost": 0}}, {"choices": []}]
)
def test_missing_evidence_of_writing_does_not_confirm_a_refusal(code, rest) -> None:
    caught = doubtful(answer(body={"id": "gen-1"} | failure(code) | rest))
    assert caught.category == "provider_error"
    assert caught.details.provider_request_id == "gen-1"


@pytest.mark.parametrize("kind", ["rate_limit_exceeded", "provider_overloaded"])
def test_a_typed_error_inside_an_answer_is_not_repeated_either(kind) -> None:
    caught = doubtful(answer(body=failure(503, error_type=kind)))
    assert caught.category == "provider_error"


@pytest.mark.parametrize(
    ("code", "metadata", "category"),
    [
        (400, {}, "request_rejected"),
        (402, {}, "insufficient_credits"),
        (403, {"error_type": "refusal"}, "content_refused"),
    ],
)
def test_a_lasting_error_inside_an_answer_keeps_its_reason_and_cost(
    code, metadata, category
) -> None:
    error = refused(answer(body=completion("half") | failure(code, **metadata)))
    assert (error.category, error.retryable) == (category, False)
    assert error.details.text == "half"
    assert error.details.actual_cost_usd == Decimal("0.00096")


def test_an_error_reason_without_an_explanation_is_still_an_error() -> None:
    error = doubtful(answer(body=completion("half", choice={"finish_reason": "error"})))
    assert error.category == "provider_error"


# Refused requests


@pytest.mark.parametrize(
    ("status", "metadata", "category", "retryable"),
    [
        (400, {}, "request_rejected", False),
        (401, {}, "authentication_failed", False),
        (403, {}, "request_rejected", False),
        (403, {"error_type": "content_policy_violation"}, "content_refused", False),
        (403, {"error_type": "refusal"}, "content_refused", False),
        (400, {"error_type": "max_tokens_exceeded"}, "truncated", False),
        (404, {}, "request_rejected", False),
        (413, {}, "request_rejected", False),
        (422, {}, "request_rejected", False),
        (429, {}, "rate_limited", True),
        (429, {"error_type": "rate_limit_exceeded"}, "rate_limited", True),
        (503, {}, "provider_unavailable", True),
        (503, {"error_type": "provider_overloaded"}, "provider_unavailable", True),
        (302, {}, "request_rejected", False),
    ],
)
def test_refusals_are_told_apart(status, metadata, category, retryable) -> None:
    error = refused(answer(status, failure(status, **metadata), location="https://example.com"))
    assert (error.category, error.retryable) == (category, retryable)
    assert error.details.http_status == status
    assert error.details.actual_cost_usd is None, "nobody said that it was free"


# 502 can mean that the provider's own answer was invalid, and 529 is not documented.
@pytest.mark.parametrize("status", [408, 500, 502, 504, 524, 529])
def test_a_failure_that_may_have_reached_the_model_is_unknown(status) -> None:
    error = doubtful(answer(status, failure(status), retry_after="5"))
    assert error.category == "provider_error"
    assert (error.details.http_status, error.details.retry_after_ms) == (status, 5000)


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("kind", ["provider_unavailable", "timeout", "server", "unmapped"])
def test_a_reason_that_contradicts_the_status_leaves_doubt(status, kind) -> None:
    assert doubtful(answer(status, failure(status, error_type=kind))).category == "provider_error"


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize(
    "evidence",
    [
        {"usage": {"completion_tokens": 1}},
        {"usage": {"cost": 0.0001}},
        {"choices": [{"message": {"content": "half"}}]},
        {"choices": [{"message": {"content": ""}, "finish_reason": "error"}]},
    ],
    ids=["tokens", "cost", "text", "choice"],
)
def test_a_refusal_that_shows_work_was_not_only_a_refusal(status, evidence) -> None:
    assert doubtful(answer(status, failure(status) | evidence)).category == "provider_error"


@pytest.mark.parametrize("status", [200, 429, 502, 503])
@pytest.mark.parametrize("body", [b"", b"<html>Bad gateway</html>", b"[" * 100_000, b"\xff"])
def test_an_unreadable_answer_is_unknown(status, body) -> None:
    error = doubtful(answer(status, body))
    assert error.category == "outcome_unknown"
    assert error.details.http_status == status


def test_an_endless_answer_is_given_up() -> None:
    with pytest.raises(OutcomeUnknown):
        complete(Provider(answer(200, b" " * (MAX_REPLY_BYTES + 1))))


# Not enough credit (R8A-08)

IN_FLIGHT = {"limit_source": "openrouter_in_flight_budget", "reason": "in_flight_budget_exhausted"}


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"limit_source": "openrouter_key_limit"},
        {"limit_source": "openrouter_credits", "reason": "weight_exceeds_budget"},
        {"error_type": "payment_required"},
    ],
)
@pytest.mark.parametrize("headers", [{}, {"retry_after": "5"}])
def test_a_lack_of_credit_is_final_even_with_a_wait(metadata, headers) -> None:
    error = refused(answer(402, failure(402, **metadata), **headers))
    assert (error.category, error.retryable) == ("insufficient_credits", False)


@pytest.mark.parametrize("wait", ["5", "1.5", "60"])
def test_credit_held_by_running_calls_is_worth_the_requested_wait(wait) -> None:
    body = failure(402, **IN_FLIGHT, error_type="payment_required")
    error = refused(answer(402, body, retry_after=wait))
    assert (error.category, error.retryable) == ("rate_limited", True)
    assert error.retry_after == float(wait)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        *({"retry_after": value} for value in ("", "0", "-3", "nan", "inf", "soon", "1e9")),
        {"retry_after": "Wed, 01 Jan 2020 00:00:00 GMT"},
        # The time of a reset is about request limits, not about credit.
        {"x_ratelimit_reset": "4102444800000"},
        {"retry_after": "5", "x_should_retry": "false"},
    ],
    ids=str,
)
def test_without_a_usable_wait_nobody_asks_again(headers) -> None:
    error = refused(answer(402, failure(402, **IN_FLIGHT), **headers))
    assert (error.category, error.retryable) == ("rate_limited", False)


# How long to wait


@pytest.mark.parametrize(
    ("headers", "seconds"),
    [
        ({"retry_after": "7"}, 7),
        ({"retry_after": "1.5"}, 1.5),
        ({"retry_after": "0"}, 0),
        ({"retry_after": "-3"}, None),
        ({"retry_after": "nan"}, None),
        ({"retry_after": "inf"}, None),
        ({"retry_after": "soon"}, None),
        ({"retry_after": "Wed, 01 Jan 2020 00:00:00 GMT"}, 0),
        ({}, None),
    ],
)
def test_the_requested_wait_is_read(headers, seconds) -> None:
    error = refused(answer(429, failure(429), **headers))
    assert error.retry_after == seconds
    assert error.details.retry_after_ms == (None if seconds is None else round(seconds * 1000))


def test_the_time_of_a_reset_is_a_wait() -> None:
    reset = str(int((time.time() + 30) * 1000))
    error = refused(answer(429, failure(429), x_ratelimit_reset=reset))
    assert 25 < error.retry_after <= 30


def test_a_provider_can_forbid_a_retry() -> None:
    error = refused(answer(503, failure(503), x_should_retry="false"))
    assert (error.category, error.retryable) == ("provider_unavailable", False)


# Connections


@pytest.mark.parametrize("kind", [httpx2.ConnectError, httpx2.ConnectTimeout])
def test_a_request_that_never_left_may_be_repeated(kind) -> None:
    error = refused(kind("no route"))
    assert (error.category, error.retryable) == ("provider_unavailable", True)


@pytest.mark.parametrize(
    "kind", [httpx2.ReadError, httpx2.ReadTimeout, httpx2.WriteError, httpx2.RemoteProtocolError]
)
def test_a_connection_lost_midway_leaves_the_outcome_unknown(kind) -> None:
    with pytest.raises(OutcomeUnknown):
        complete(Provider(kind("lost")))


# Secrets


def test_neither_key_nor_texts_reach_logs_or_errors(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    leaking = failure(401, f"Bad key {KEY} for Private user text")
    seen = []
    for respond in (
        answer(401, leaking),
        answer(200, leaking),
        answer(500, leaking),
        httpx2.ReadError(f"{KEY} Private user text"),
    ):
        with pytest.raises((ModelError, OutcomeUnknown)) as caught:
            complete(Provider(respond))
        error: BaseException | None = caught.value
        seen += [repr(error), repr(vars(error)), repr(error.__cause__)]
    client = OpenRouterClient(KEY, [MODEL])
    seen += [repr(client), str(vars(client)), caplog.text]
    assert not [text for text in seen if KEY in text or "Private" in text]


def test_proxy_settings_of_the_machine_are_ignored(monkeypatch) -> None:
    """A proxy would see the key and every prompt."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    provider = Provider(answer(body=completion()))
    complete(provider)
    assert len(provider.requests) == 1


# The tests themselves


def test_no_test_can_reach_another_machine() -> None:
    with pytest.raises(AssertionError, match="network"):
        socket.create_connection(("openrouter.ai", 443), timeout=1)
    with pytest.raises(AssertionError, match="network"):
        asyncio.run(OpenRouterClient(KEY, [MODEL]).complete(request()))


# Why the service was too busy, in our own words only

REASONS = {
    "the provider": ({"provider_name": "Test Provider", "raw": "SECRET"}, "provider"),
    "the provider's code": ({"provider_code": "SECRET"}, "provider"),
    "a limit of the account": ({"limit_source": "openrouter_guardrail_rate_limit"}, "account"),
    "a new account": ({"limit_source": "openrouter_new_account"}, "new_account"),
    "something unknown": ({"limit_source": "SECRET"}, "unspecified"),
    "nothing": ({}, "unspecified"),
    "nonsense": ({"limit_source": ["SECRET"], "provider_name": 7}, "unspecified"),
}


@pytest.mark.parametrize(("metadata", "reason"), REASONS.values(), ids=REASONS)
def test_only_known_reasons_of_a_rate_limit_are_kept(metadata, reason) -> None:
    error = refused(answer(429, failure(429, "SECRET", **metadata)))
    assert (error.category, error.details.rate_limit_reason) == ("rate_limited", reason)
    assert "SECRET" not in repr(error.details)


def test_credit_held_by_running_calls_is_a_reason_of_its_own() -> None:
    body = failure(402, limit_source="openrouter_in_flight_budget")
    error = refused(answer(402, body, retry_after="3"))
    assert (error.category, error.details.rate_limit_reason) == ("rate_limited", "held_credit")


def test_other_failures_have_no_such_reason() -> None:
    error = refused(answer(503, failure(503, provider_name="Test Provider")))
    assert (error.category, error.details.rate_limit_reason) == ("provider_unavailable", None)
