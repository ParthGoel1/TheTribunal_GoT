"""The only code that can send a prompt to a paid provider.

One call of `complete` sends at most one request. Repeats belong to the pipeline, which records and
budgets each of them. Whether live calls are allowed at all is decided in live.py.

The provider's texts can repeat a prompt or a key, so they never become part of an error or a log.
"""

import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import fields, replace
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2
from pydantic import SecretStr

from app.costs import requested_settings
from app.journal import CallDetails, FailureCategory, RateLimitReason
from app.model_config import RegisteredModel, check_identity
from app.pipeline import ModelError, ModelRequest, OutcomeUnknown, Reply
from app.roles import ROLES

# Fixed, so that no setting can send the key or a prompt elsewhere.
URL = "https://openrouter.ai/api/v1/chat/completions"
CONNECT_SECONDS = 10
MAX_REPLY_BYTES = 5_000_000
KINDS = {role.id: role.kind for role in ROLES}

# What went wrong, by the provider's own type or else its code. These last, so asking again is
# pointless whether or not any work was done.
LASTING_TYPES: dict[str, FailureCategory] = {
    "authentication": "authentication_failed",
    "payment_required": "insufficient_credits",
    "content_policy_violation": "content_refused",
    "refusal": "content_refused",
    "max_tokens_exceeded": "truncated",
}
LASTING_CODES: dict[int, FailureCategory] = {
    401: "authentication_failed",
    402: "insufficient_credits",
}
# These pass. As the status of the response itself they are documented as refusals before any work
# began. Within an answer, or together with another type, they are not: OpenRouter sends status 200
# as soon as a provider accepts. 502 is left out because it also stands for an invalid answer.
REFUSALS: dict[int, FailureCategory] = {429: "rate_limited", 503: "provider_unavailable"}
REFUSAL_TYPES = {None, "rate_limit_exceeded", "provider_overloaded"}
# Credit that is only held by calls in progress. It passes, but only after the wait asked for.
IN_FLIGHT = "openrouter_in_flight_budget"
# OpenRouter's names for limits, and ours. Anything else it says about a limit is dropped.
LIMIT_SOURCES: dict[str, RateLimitReason] = {
    IN_FLIGHT: "held_credit",
    "openrouter_guardrail_rate_limit": "account",
    "openrouter_new_account": "new_account",
}


class OpenRouterClient:
    """A ModelClient for registered models. A test passes its own transport."""

    def __init__(
        self,
        key: str,
        models: Iterable[RegisteredModel],
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if not re.fullmatch(r"[!-~]+", key):
            raise ValueError("The OpenRouter key is empty or has characters that no key has")
        self._key = SecretStr(key)
        self._models = {model.id: model for model in models}
        self._transport = transport

    async def complete(self, request: ModelRequest) -> Reply:
        model = self._models.get(request.model)
        if model is None or model.problem is not None:
            raise ModelError(
                "This model can't be used", retryable=False, category="request_rejected"
            )
        started = time.monotonic()
        status, headers, content = await self._send(request, _body(request, model))
        latency_ms = round((time.monotonic() - started) * 1000)
        return _read(model, status, headers, content, latency_ms)

    async def _send(
        self, request: ModelRequest, body: dict[str, Any]
    ) -> tuple[int, httpx2.Headers, bytes]:
        timeout = httpx2.Timeout(request.settings.timeout_seconds, connect=CONNECT_SECONDS)
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}"}
        try:
            # trust_env is off because a proxy from the environment would see every prompt.
            async with (
                httpx2.AsyncClient(
                    transport=self._transport,
                    timeout=timeout,
                    trust_env=False,
                    follow_redirects=False,
                ) as client,
                client.stream("POST", URL, json=body, headers=headers) as response,
            ):
                content = bytearray()
                async for part in response.aiter_bytes():
                    content += part
                    if len(content) > MAX_REPLY_BYTES:
                        raise OutcomeUnknown("The reply is far too long")
                return response.status_code, response.headers, bytes(content)
        except (httpx2.ConnectError, httpx2.ConnectTimeout):
            raise ModelError("No connection", category="provider_unavailable") from None
        except httpx2.HTTPError as error:
            raise OutcomeUnknown(type(error).__name__) from None


def _body(request: ModelRequest, model: RegisteredModel) -> dict[str, Any]:
    asked = requested_settings(model, request.settings)
    assert model.pricing is not None  # Checked with the model's `problem`.
    price = {
        "prompt": str(model.pricing.input_usd_per_million),
        "completion": str(model.pricing.output_usd_per_million),
    }
    if model.pricing.request_usd:
        price["request"] = str(model.pricing.request_usd)
    body = {
        "model": model.id,
        "messages": [
            {"role": "system", "content": request.prompt.system},
            {"role": "user", "content": request.prompt.user},
        ],
        "max_tokens": asked["max_output_tokens"],
        "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": f"{KINDS[request.role_id]}_result",
                "strict": True,
                "schema": request.output_schema,
            },
        },
        "provider": {
            "only": [asked["provider"]],
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
            "max_price": price,
        },
    }
    if asked["temperature"] is not None:
        body["temperature"] = asked["temperature"]
    if asked["reasoning"]:
        # The reasoning is still paid for, but we have no use for its text.
        body["reasoning"] = asked["reasoning"] | {"exclude": True}
    return body


def _read(
    model: RegisteredModel, status: int, headers: httpx2.Headers, content: bytes, latency_ms: int
) -> Reply:
    body = _parse(content)
    known = body if isinstance(body, dict) else {}
    wait = _requested_wait(headers)
    details = CallDetails(
        **_metadata(known),
        latency_ms=latency_ms,
        http_status=status,
        retry_after_ms=None if wait is None else round(wait * 1000),
    )
    choice = _first(known.get("choices"))
    message = choice.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    refusal = message.get("refusal") if isinstance(message, dict) else None
    if isinstance(text, str):
        details = _reply(text, details)

    error = known.get("error") or choice.get("error")
    if status != 200 or error or details.finish_reason == "error":
        raise _failure(status, headers, known, error, details)
    if text is None and isinstance(message, dict):
        details = _reply(refusal if isinstance(refusal, str) else "", details)
    if not isinstance(details, Reply):
        raise OutcomeUnknown("The answer has an unknown form", details=details)
    if category := _unacceptable(model, details, refusal):
        raise ModelError(category, retryable=False, category=category, details=details)
    return details


def _reply(text: str, details: CallDetails) -> Reply:
    return Reply(
        text=text, **{field.name: getattr(details, field.name) for field in fields(CallDetails)}
    )


def _unacceptable(model: RegisteredModel, reply: Reply, refusal: Any) -> FailureCategory | None:
    """Why a complete answer can't be used. One that doesn't say who gave it can be used, but its
    trial is no verified experiment (see `check_identity`)."""
    if check_identity(model, reply.returned_model, None) == "conflicting":
        return "wrong_model"
    if check_identity(model, None, reply.provider_name) == "conflicting":
        return "wrong_provider"
    if refusal or reply.finish_reason == "content_filter":
        return "content_refused"
    return None


def _failure(
    status: int,
    headers: httpx2.Headers,
    body: Mapping[str, Any],
    error: Any,
    details: CallDetails,
) -> ModelError | OutcomeUnknown:
    """Tell lasting problems, refusals before any work began, and everything else apart.

    Everything else may have been billed, so it is an unknown outcome and never repeated.
    """
    explained = isinstance(error, dict)
    error = error if explained else {}
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    code = error.get("code") if status == 200 else status
    code = code if type(code) is int else 0
    kind = metadata.get("error_type")
    kind = kind if isinstance(kind, str) else None

    def certain(category: FailureCategory, retryable: bool = False) -> ModelError:
        if headers.get("X-Should-Retry", "").lower() == "false":
            retryable = False
        wait = _requested_wait(headers)
        known = details
        if category == "rate_limited":
            known = replace(details, rate_limit_reason=_limit_reason(metadata))
        return ModelError(
            category, retryable=retryable, category=category, retry_after=wait, details=known
        )

    untouched = status != 200 and explained and not _shows_work(body, details)
    if code == 402 and metadata.get("limit_source") == IN_FLIGHT:
        if untouched:
            return certain("rate_limited", retryable=bool(_retry_after(headers)))
    elif kind in LASTING_TYPES:
        return certain(LASTING_TYPES[kind])
    elif code in LASTING_CODES:
        return certain(LASTING_CODES[code])
    elif untouched and code in REFUSALS and kind in REFUSAL_TYPES:
        return certain(REFUSALS[code], retryable=True)
    elif 300 <= code < 500 and code not in {408, 429}:
        return certain("request_rejected")
    if status != 200 and not explained:
        return OutcomeUnknown(f"Status {status} without a readable reason", details=details)
    return OutcomeUnknown(f"Status {status}", category="provider_error", details=details)


def _limit_reason(metadata: Mapping[str, Any]) -> RateLimitReason:
    source = metadata.get("limit_source")
    if source is not None:
        return LIMIT_SOURCES.get(source, "unspecified") if type(source) is str else "unspecified"
    # OpenRouter names the provider, or its code, only if the provider refused.
    named = (metadata.get("provider_name"), metadata.get("provider_code"))
    return (
        "provider"
        if any(isinstance(name, str | int) and name for name in named)
        else ("unspecified")
    )


def _shows_work(body: Mapping[str, Any], details: CallDetails) -> bool:
    """Whether a refusal contradicts itself, by reporting an answer, usage or a cost."""
    return bool(body.get("choices") or details.output_tokens or details.actual_cost_usd)


def _metadata(body: Mapping[str, Any]) -> dict[str, Any]:
    """Whatever the provider says about the call. CallDetails drops what is unusable."""
    usage = body.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    written = usage.get("completion_tokens_details")
    written = written if isinstance(written, dict) else {}
    # With an own provider key, the cost leaves out what that provider charges.
    cost = None if usage.get("is_byok") else usage.get("cost")
    return {
        "returned_model": body.get("model"),
        "provider_name": body.get("provider"),
        "provider_request_id": body.get("id"),
        "finish_reason": _first(body.get("choices")).get("finish_reason"),
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": written.get("reasoning_tokens"),
        "actual_cost_usd": cost,
    }


def _parse(content: bytes) -> Any:
    """None if it isn't JSON. Decimals keep the exact cost."""
    try:
        return json.loads(content, parse_float=Decimal)
    except (ValueError, ArithmeticError, RecursionError):
        return None


def _first(choices: Any) -> dict[str, Any]:
    found = choices[0] if isinstance(choices, list) and choices else None
    return found if isinstance(found, dict) else {}


def _requested_wait(headers: httpx2.Headers) -> float | None:
    """Seconds until a retry is welcome, or None if the provider doesn't say."""
    if headers.get("Retry-After"):
        return _retry_after(headers)
    reset = headers.get("X-RateLimit-Reset", "")
    if re.fullmatch(r"\d{13}", reset):
        return max(0.0, int(reset) / 1000 - time.time())
    return None


def _retry_after(headers: httpx2.Headers) -> float | None:
    value = headers.get("Retry-After", "")
    try:
        seconds = float(value)
    except ValueError:
        try:
            until = parsedate_to_datetime(value)
        except ValueError:
            return None
        until = until if until.tzinfo else until.replace(tzinfo=UTC)
        seconds = max(0.0, (until - datetime.now(UTC)).total_seconds())
    return seconds if 0 <= seconds < 86_400 else None
