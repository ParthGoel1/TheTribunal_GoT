"""Signing in and out, and the check that guards every private endpoint."""

import logging
from collections.abc import Callable
from datetime import datetime
from ipaddress import IPv6Address, ip_address
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.access import (
    SESSION_LIFETIME,
    CodeRejected,
    Reviewer,
    ReviewerAccess,
    Session,
    SignInLimiter,
)
from app.http_rules import problem, storage_problem
from app.store import StorageUnavailable

logger = logging.getLogger(__name__)

# Headers in which proxies name the visitor. Most of them can be invented by the visitor.
ADDRESS_HEADERS = (
    *("cf-connecting-ip", "cf-connecting-ipv6", "cf-pseudo-ipv4", "true-client-ip"),
    *("x-forwarded-for", "x-real-ip", "forwarded"),
)

# The __Host- prefix makes browsers require Secure and this exact host.
COOKIE = "__Host-tribunal_session"


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, StringConstraints(max_length=100)]


class ReviewerView(BaseModel):
    label: str
    role: Literal["owner", "reviewer"]


class SessionView(BaseModel):
    status: Literal["signed_in", "signed_out", "unavailable"]
    reviewer: ReviewerView | None = None
    expires_at: datetime | None = None


def reviewer_gate(access: ReviewerAccess | None) -> Callable[[Request], Reviewer]:
    """A dependency that lets only signed-in reviewers through. It fails closed."""

    def require_reviewer(request: Request) -> Reviewer:
        token = request.cookies.get(COOKIE)
        if not token:
            raise problem(401, "sign_in_required", "Sign in first.")
        if access is None:
            raise storage_problem()
        session = access.session(token)
        if session is None:
            raise problem(401, "session_ended", "This session has ended. Sign in again.")
        return session.reviewer

    return require_reviewer


def _holds_address(request: Request, header: str) -> bool:
    try:
        ip_address(request.headers[header])
    except (KeyError, ValueError):
        return False
    return True


def client_address(request: Request, header: str | None) -> str:
    """Who to count a failed sign-in for.

    Behind a proxy, every visitor shares the proxy's address. `header` names the one header that
    the hosting provider sets itself and refuses from visitors. X-Forwarded-For isn't such a header.
    """
    peer = request.client.host if request.client else "unknown"
    try:
        address = ip_address(request.headers[header]) if header else ip_address(peer)
    except (KeyError, ValueError):
        return peer
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One connection usually has a whole /64 network of addresses to choose from.
        return str(IPv6Address(int(address) >> 64 << 64))
    return str(address)


def session_router(
    access: ReviewerAccess | None, limiter: SignInLimiter, address_header: str | None = None
) -> APIRouter:
    router = APIRouter()
    reported: set[str] = set()

    @router.get("/api/session")
    def get_session(request: Request) -> SessionView:
        """Say who is signed in. This is public, so it only describes the caller."""
        if access is None:
            return SessionView(status="unavailable")
        try:
            # Looked up even without a cookie, to find out whether signing in is possible.
            session = access.session(request.cookies.get(COOKIE, ""))
        except StorageUnavailable:
            return SessionView(status="unavailable")
        return _view(session) if session else SessionView(status="signed_out")

    @router.post("/api/session")
    def sign_in(body: SignIn, request: Request, response: Response) -> SessionView:
        if access is None:
            raise storage_problem()
        if address_header and not reported and not _holds_address(request, address_header):
            reported.add(address_header)
            # Only names, because the values are personal data.
            arrived = [name for name in ADDRESS_HEADERS if name in request.headers]
            logger.warning(
                "No usable %s arrived, so failed sign-ins of all visitors count together."
                " Address headers that arrived: %s",
                address_header,
                ", ".join(arrived) or "none",
            )
        client = client_address(request, address_header)
        if (wait := limiter.reserve(client)) is not None:
            refusal = problem(429, "too_many_attempts", "Too many failed attempts. Try later.")
            refusal.headers = {"Retry-After": str(wait)}
            raise refusal
        try:
            token, session = access.sign_in(body.code)
        except CodeRejected as error:
            raise problem(401, "code_rejected", "That access code isn’t valid.") from error
        except StorageUnavailable:
            limiter.release(client)
            raise
        limiter.release(client)
        if previous := request.cookies.get(COOKIE):
            access.sign_out(previous)
        response.set_cookie(
            COOKIE,
            token,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return _view(session)

    @router.delete("/api/session", status_code=204)
    def sign_out(request: Request, response: Response) -> None:
        if token := request.cookies.get(COOKIE):
            if access is None:
                raise storage_problem()
            access.sign_out(token)
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")

    return router


def _view(session: Session) -> SessionView:
    reviewer = ReviewerView(label=session.reviewer.label, role=session.reviewer.role)
    return SessionView(status="signed_in", reviewer=reviewer, expires_at=session.expires_at)
