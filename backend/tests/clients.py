"""Browser-like clients for API tests. HTTPS, because the session cookie is Secure."""

from typing import Any
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.access import ReviewerAccess
from app.store import TrialStore

ORIGIN = "https://testserver"


def url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def browser(app: FastAPI, **options: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, **options)


def sign_in(client: TestClient, store: TrialStore, reviewer: UUID) -> str:
    """Sign in with a new code, and return the code."""
    code = ReviewerAccess(store).issue_code(reviewer)
    response = client.post("/api/session", json={"code": code})
    assert response.status_code == 200, response.text
    return code
