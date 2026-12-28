"""The only code that can send a prompt to a paid provider.

One call of `complete` sends at most one request. Repeats belong to the pipeline, which records and
budgets each of them. Whether live calls are allowed at all is decided in live.py.

The provider's texts can repeat a prompt or a key, so they never become part of an error or a log.
"""

import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import fields
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2
from pydantic import SecretStr

from app.costs import requested_settings
from app.journal import CallDetails, FailureCategory
from app.model_config import RegisteredModel
from app.pipeline import ModelError, ModelRequest, OutcomeUnknown, Reply
from app.roles import ROLES

# Fixed, so that no setting can send the key or a prompt elsewhere.
URL = "https://openrouter.ai/api/v1/chat/completions"
CONNECT_SECONDS = 10
MAX_REPLY_BYTES = 5_000_000
KINDS = {role.id: role.kind for role in ROLES}

# What went wrong, and whether one retry can help. By the provider's own type, or else its code.
Failure = tuple[FailureCategory, bool]
OTHER: Failure = ("model_error", False)
TYPES: dict[str, Failure] = {
    "authentication": ("authentication_failed", False),
    "payment_required": ("insufficient_credits", False),
    "content_policy_violation": ("content_refused", False),
    "refusal": ("content_refused", False),
    "max_tokens_exceeded": ("truncated", False),
    "rate_limit_exceeded": ("rate_limited", True),
    "provider_overloaded": ("provider_unavailable", True),
    "provider_unavailable": ("provider_unavailable", True),
}
CODES: dict[int, Failure] = {
    401: ("authentication_failed", False),
    402: ("insufficient_credits", False),
    408: ("provider_unavailable", True),
    429: ("rate_limited", True),
}
# These say that the model never started. After any other server error it may have.
CERTAIN_SERVER_ERRORS = {502, 503, 529}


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
    wait = _requested_wait(headers)
    if status != 200:
        if 500 <= status and (status not in CERTAIN_SERVER_ERRORS or not _is_error(body)):
            raise OutcomeUnknown(f"Status {status}")
        if status == 408:
            raise OutcomeUnknown("Status 408")
        body = body if isinstance(body, dict) else {}
    elif body is None:
        raise OutcomeUnknown("The reply can't be read")
    elif not isinstance(body, dict):
        body = {}

    details = CallDetails(
        **_metadata(body),
        latency_ms=latency_ms,
        http_status=status,
        retry_after_ms=None if wait is None else round(wait * 1000),
    )
    choice = _first(body.get("choices"))
    error = body.get("error") or choice.get("error")
    if status != 200 or error or details.finish_reason == "error":
        category, retryable = _failure(status, error if isinstance(error, dict) else {})
        if headers.get("X-Should-Retry", "").lower() == "false":
            retryable = False
        raise ModelError(
            category, retryable=retryable, category=category, retry_after=wait, details=details
        )

    message = choice.get("message")
    text = message.get("content") if isinstance(message, dict) else ()
    refusal = message.get("refusal") if isinstance(message, dict) else None
    if text is None:
        text = refusal if isinstance(refusal, str) else ""
    if not isinstance(text, str):
        raise ModelError("Unknown form", retryable=False, details=details)
    reply = Reply(
        text=text, **{field.name: getattr(details, field.name) for field in fields(CallDetails)}
    )
    if category := _unacceptable(model, reply, refusal):
        raise ModelError(category, retryable=False, category=category, details=reply)
    return reply


def _unacceptable(model: RegisteredModel, reply: Reply, refusal: Any) -> FailureCategory | None:
    """Why a complete answer can't be used. What the provider left out stays unknown."""
    assert model.provider is not None
    if reply.returned_model not in {None, model.id, model.canonical_slug}:
        return "wrong_model"
    names = {model.provider.slug.casefold(), model.provider.name.casefold()}
    if reply.provider_name is not None and reply.provider_name.casefold() not in names:
        return "wrong_provider"
    if refusal or reply.finish_reason == "content_filter":
        return "content_refused"
    return None


def _failure(status: int, error: Mapping[str, Any]) -> Failure:
    """Classify an error, whether it is the whole response or arrived within one."""
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    code = error.get("code") if status == 200 else status
    if type(code) is not int:
        code = 0
    if code == 402 and metadata.get("limit_source") == "openrouter_in_flight_budget":
        return "rate_limited", True  # Credit is only held by calls that are still running.
    kind = metadata.get("error_type")
    if isinstance(kind, str) and kind in TYPES:
        return TYPES[kind]
    if code in CODES:
        return CODES[code]
    if code >= 500:
        return "provider_unavailable", True
    return ("request_rejected", False) if code >= 300 else OTHER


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


def _is_error(body: Any) -> bool:
    return isinstance(body, dict) and isinstance(body.get("error"), dict)


def _first(choices: Any) -> dict[str, Any]:
    found = choices[0] if isinstance(choices, list) and choices else None
    return found if isinstance(found, dict) else {}


def _requested_wait(headers: httpx2.Headers) -> float | None:
    """Seconds until a retry is welcome, or None if the provider doesn't say."""
    if value := headers.get("Retry-After"):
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
    reset = headers.get("X-RateLimit-Reset", "")
    if re.fullmatch(r"\d{13}", reset):
        return max(0.0, int(reset) / 1000 - time.time())
    return None
