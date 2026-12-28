"""Rules for every request: protective headers, and for the API no acting from other websites, no
caching and one error format."""

import logging
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.store import StorageUnavailable

logger = logging.getLogger(__name__)

# Only this site's own files may run or be shown, and no other site may put it in a frame.
PROTECTION = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none';"
        " base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    # Browsers ignore this on plain HTTP, so local work isn't affected.
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # Not "no-referrer": browsers could then hide the Origin that is checked below.
    "Referrer-Policy": "same-origin",
}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def problem(status: int, code: str, message: str, **details: Any) -> HTTPException:
    """An error the browser can recognize by its code."""
    return HTTPException(status, {"code": code, "message": message, **details})


def storage_problem() -> HTTPException:
    return problem(503, "storage_unavailable", "Trial storage is unavailable.")


class ProtectiveHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_protected(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(PROTECTION)
            await send(message)

        await self.app(scope, receive, send_protected if scope["type"] == "http" else send)


class ApiRules:
    """Plain ASGI, so that it never ties a request's work to the browser's connection."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api"):
            return await self.app(scope, receive, send)

        async def send_uncached(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        if scope["method"] not in SAFE_METHODS and _from_another_site(Headers(scope=scope)):
            refusal = problem(403, "cross_site_request", "Use this site’s own pages for that.")
            response = JSONResponse({"detail": refusal.detail}, refusal.status_code)
            return await response(scope, receive, send_uncached)
        await self.app(scope, receive, send_uncached)


def _from_another_site(headers: Headers) -> bool:
    """Browsers send these headers and pages can't change them. Other clients may omit them, but
    another website can't make those send a reviewer's cookie."""
    if headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
        return True
    origin = headers.get("origin")
    # Only the host is compared: behind a hosting proxy the app itself sees plain HTTP.
    return origin is not None and urlsplit(origin).netloc != headers.get("host")


def add_error_formats(app: FastAPI) -> None:
    @app.exception_handler(StorageUnavailable)
    async def storage_unavailable(_: Request, error: StorageUnavailable) -> JSONResponse:
        logger.warning("Storage unavailable during a request: %s", error)
        answer = storage_problem()
        return JSONResponse({"detail": answer.detail}, answer.status_code)

    @app.exception_handler(RequestValidationError)
    async def request_invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        # The default answer repeats the input, which could be a mistyped access code.
        issues = [
            {
                "path": ".".join(str(part) for part in issue["loc"]),
                "code": issue["type"],
                "message": issue["msg"],
            }
            for issue in error.errors()
        ]
        detail = {
            "code": "request_invalid",
            "message": "The request isn’t valid.",
            "issues": issues,
        }
        return JSONResponse({"detail": detail}, 422)
