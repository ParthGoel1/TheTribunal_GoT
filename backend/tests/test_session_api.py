"""FR-19, NFR-02, NFR-07; AC-17, AC-26: signing in over HTTP, and what it protects."""

import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.access import ReviewerAccess
from app.main import create_app
from app.store import TrialStore
from tests.clients import ORIGIN, browser, sign_in, url
from tests.synthetic_case import write_case
from tests.test_access import expire_sessions
from tests.test_store import count

# Everything else under /api must refuse anyone who isn't signed in.
PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/models"),
    ("GET", "/api/storage"),
    ("GET", "/api/session"),
    ("POST", "/api/session"),
    ("DELETE", "/api/session"),
    ("POST", "/api/configuration-checks"),
    ("POST", "/api/sample-trials"),
}


@pytest.fixture
def app(store: TrialStore, tmp_path: Path) -> FastAPI:
    manifest = write_case(tmp_path / "private")
    return create_app(
        asset_dir=tmp_path / "private", manifest_path=manifest, database_url=url(store.engine)
    )


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return browser(app)


def error(response) -> str:
    return response.json()["detail"]["code"]


# Signing in and out


def test_sign_in_sets_a_protected_cookie_and_returns_no_secret(client, store, reviewer) -> None:
    code = ReviewerAccess(store).issue_code(reviewer)
    response = client.post("/api/session", json={"code": code})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "signed_in"
    assert body["reviewer"] == {"label": "First reviewer", "role": "reviewer"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-tribunal_session=")
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "path=/", "max-age=43200"} <= attributes
    token = cookie.split("=", 1)[1].split(";")[0]
    assert token not in response.text and code not in response.text
    assert client.get("/api/session").json() == body
    assert response.headers["cache-control"] == "no-store"


def test_nobody_is_signed_in_at_first(client) -> None:
    assert client.get("/api/session").json() == {
        "status": "signed_out",
        "reviewer": None,
        "expires_at": None,
    }


@pytest.mark.parametrize("code", ["", "wrong", "AAAAAA-AAAAA-AAAAA-AAAAA-AAAAA"])
def test_wrong_code_is_refused(client, code) -> None:
    response = client.post("/api/session", json={"code": code})
    assert (response.status_code, error(response)) == (401, "code_rejected")
    assert "set-cookie" not in response.headers


def test_refusals_do_not_say_whether_a_code_once_existed(client, store, reviewer) -> None:
    access = ReviewerAccess(store)
    revoked = access.issue_code(reviewer)
    access.revoke(reviewer)
    answers = [client.post("/api/session", json={"code": code}) for code in (revoked, "wrong")]
    assert answers[0].status_code == answers[1].status_code == 401
    assert answers[0].json() == answers[1].json()


def test_a_rejected_request_never_repeats_what_was_typed(client) -> None:
    secret = "SECRET" * 100
    for body in ({"code": secret}, {"code": {"nested": secret}}, {"kode": secret}):
        response = client.post("/api/session", json=body)
        assert (response.status_code, error(response)) == (422, "request_invalid")
        assert "SECRET" not in response.text


def test_signing_out_ends_the_session_on_the_server(client, app, store, reviewer) -> None:
    sign_in(client, store, reviewer)
    stolen = dict(client.cookies)
    assert client.delete("/api/session").status_code == 204
    assert client.get("/api/session").json()["status"] == "signed_out"
    thief = browser(app, cookies=stolen)
    assert thief.get("/api/case").status_code == 401
    assert client.delete("/api/session").status_code == 204, "signing out twice is harmless"


def test_signing_in_again_replaces_the_session(client, store, reviewer) -> None:
    code = sign_in(client, store, reviewer)
    first = dict(client.cookies)
    client.post("/api/session", json={"code": code})
    assert dict(client.cookies) != first
    assert count(store, "sessions") == 1


@pytest.mark.parametrize("ending", ["expired", "revoked", "replaced"])
def test_an_ended_session_opens_nothing(client, store, reviewer, ending) -> None:
    sign_in(client, store, reviewer)
    assert client.get("/api/case").status_code == 200
    access = ReviewerAccess(store)
    match ending:
        case "expired":
            expire_sessions(store)
        case "revoked":
            access.revoke(reviewer)
        case "replaced":
            access.issue_code(reviewer)
    response = client.get("/api/case")
    assert (response.status_code, error(response)) == (401, "session_ended")
    assert "Synthetic" not in response.text
    assert client.get("/api/session").json()["status"] == "signed_out"


def test_failed_attempts_are_limited(client, store, reviewer) -> None:
    code = ReviewerAccess(store).issue_code(reviewer)
    for _ in range(10):
        assert client.post("/api/session", json={"code": "wrong"}).status_code == 401
    response = client.post("/api/session", json={"code": code})
    assert (response.status_code, error(response)) == (429, "too_many_attempts")
    assert 0 < int(response.headers["retry-after"]) <= 900


def test_blocked_sign_in_does_not_affect_people_already_signed_in(client, store, reviewer) -> None:
    sign_in(client, store, reviewer)
    for _ in range(11):
        client.post("/api/session", json={"code": "wrong"})
    assert client.get("/api/case").status_code == 200


# Everything private needs a session


def operations(app: FastAPI) -> Iterator[tuple[str, str]]:
    def walk(routes) -> Iterator[APIRoute]:
        for route in routes:
            if isinstance(route, APIRoute):
                yield route
            else:
                yield from walk(getattr(getattr(route, "original_router", None), "routes", ()))

    for route in walk(app.routes):
        for method in route.methods:
            yield method, route.path


def test_every_other_endpoint_refuses_anonymous_requests(app, client) -> None:
    found = set(operations(app))
    assert found >= PUBLIC, "the walk above must see every route"
    private = found - PUBLIC
    assert ("GET", "/api/case") in private
    for method, path in private:
        address = re.sub(r"\{.*?\}", "00000000-0000-4000-8000-000000000000", path)
        for cookies in ({}, {"__Host-tribunal_session": "forged"}):
            response = browser(app, cookies=cookies).request(method, address, json={})
            assert response.status_code == 401, f"{method} {path}"
            assert response.headers["cache-control"] == "no-store"
            assert "Synthetic" not in response.text


def test_signed_in_reviewer_reads_the_case(client, store, reviewer) -> None:
    sign_in(client, store, reviewer)
    response = client.get("/api/case")
    assert response.status_code == 200
    assert response.json()["question"] == "Was the kettle moved?"


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/api/models", "/api/storage"])
def test_public_pages_hold_no_case_text(client, path) -> None:
    text = client.get(path).text
    assert "kettle" not in text and "Synthetic guide" not in text


# Requests made by other websites


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": "https://testserver.evil.example"},
        {"Origin": ORIGIN, "Sec-Fetch-Site": "cross-site"},
        {"Origin": ORIGIN, "Sec-Fetch-Site": "same-site"},
    ],
)
@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_other_websites_cannot_act_for_a_reviewer(client, store, reviewer, headers, method) -> None:
    sign_in(client, store, reviewer)
    response = client.request(method, "/api/session", json={"code": "x"}, headers=headers)
    assert (response.status_code, error(response)) == (403, "cross_site_request")
    assert client.get("/api/session").json()["status"] == "signed_in"


def test_own_pages_are_accepted(client) -> None:
    headers = {"Sec-Fetch-Site": "same-origin"}
    assert client.delete("/api/session", headers=headers).status_code == 204


@pytest.mark.parametrize(("host", "status"), [("localhost:5173", 401), ("127.0.0.1:8000", 403)])
def test_sign_in_through_the_development_server_needs_the_browsers_host(
    client, host, status
) -> None:
    """dev-proxy.test.js checks that the proxy passes the browser's Host on. This is why."""
    headers = {"Host": host, "Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-origin"}
    response = client.post("/api/session", json={"code": "wrong"}, headers=headers)
    assert response.status_code == status


# Without usable storage


@pytest.mark.parametrize("state", ["none", "unreachable", "unmigrated"])
def test_without_storage_nothing_private_opens(
    state, empty_database, tmp_path, caplog, reviewer
) -> None:
    database_url: Callable[[], str | None] = {
        "none": lambda: None,
        "unreachable": lambda: "postgresql://u:canary@127.0.0.1:1/none",
        "unmigrated": lambda: url(empty_database),
    }[state]
    manifest = write_case(tmp_path / "private")
    app = create_app(
        asset_dir=tmp_path / "private", manifest_path=manifest, database_url=database_url()
    )
    client = browser(app)
    assert client.get("/api/session").json()["status"] == "unavailable"
    assert client.get("/api/case").status_code == 401
    response = client.post("/api/session", json={"code": "AAAAAA-AAAAA-AAAAA-AAAAA-AAAAA"})
    assert (response.status_code, error(response)) == (503, "storage_unavailable")
    held = browser(app, cookies={"__Host-tribunal_session": "token"})
    assert held.get("/api/case").status_code == 503
    assert held.delete("/api/session").status_code == 503, "never claim a sign-out that failed"
    assert "canary" not in caplog.text + response.text
    assert client.get("/api/health").status_code == 200


def test_session_check_survives_a_database_that_stops(client, store, reviewer) -> None:
    sign_in(client, store, reviewer)
    with store.engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE sessions RENAME TO gone")
    assert client.get("/api/session").json()["status"] == "unavailable"
    assert client.get("/api/case").status_code == 503
