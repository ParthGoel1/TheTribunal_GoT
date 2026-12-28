"""Invented OpenRouter answers in the documented form. None was recorded from a real call."""

import json
from collections.abc import Callable
from typing import Any

import httpx2

from app.model_config import RegisteredModel
from app.openrouter import OpenRouterClient

KEY = "sk-or-test-not-a-real-key"


def completion(content: Any = "{}", **changes: Any) -> dict[str, Any]:
    """A successful answer. `choice`, `message` and `usage` change those parts."""
    parts = {name: changes.pop(name, {}) for name in ("choice", "message", "usage")}
    message = {"role": "assistant", "content": content, "refusal": None} | parts["message"]
    choice = {"index": 0, "finish_reason": "stop", "native_finish_reason": "stop"}
    usage = {
        "prompt_tokens": 1200,
        "completion_tokens": 300,
        "total_tokens": 1500,
        "completion_tokens_details": {"reasoning_tokens": 120},
        "cost": 0.00096,
        "is_byok": False,
    }
    return {
        "id": "gen-1",
        "object": "chat.completion",
        "created": 1798416000,
        "model": "test/model",
        "provider": "Test Provider",
        "choices": [choice | {"message": message} | parts["choice"]],
        "usage": usage | parts["usage"],
    } | changes


def failure(code: Any, message: str = "Refused", **metadata: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "metadata": metadata}}


def answer(status: int = 200, body: Any = None, **headers: str) -> httpx2.Response:
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    named = {name.replace("_", "-"): value for name, value in headers.items()}
    return httpx2.Response(status, content=content, headers=named)


class Provider:
    """Stands in for OpenRouter and keeps every request."""

    def __init__(self, respond: Callable[[httpx2.Request], httpx2.Response] | Any) -> None:
        self.respond = respond
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        result = self.respond(request) if callable(self.respond) else self.respond
        if isinstance(result, Exception):
            raise result
        return result

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.requests]

    def client(self, *models: RegisteredModel) -> OpenRouterClient:
        return OpenRouterClient(KEY, models, httpx2.MockTransport(self))
