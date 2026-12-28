"""FR-19, NFR-02, NFR-07; AC-17, AC-26: codes, sessions and sign-in limits, on real PostgreSQL."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from app.access import CodeRejected, ReviewerAccess, SignInLimiter
from app.manage_reviewers import main
from app.store import ReviewerNotAllowed, StorageUnavailable, TrialStore
from tests.test_store import count, execute


@pytest.fixture
def access(store: TrialStore) -> ReviewerAccess:
    return ReviewerAccess(store)


def everything_stored(store: TrialStore) -> str:
    with store.engine.connect() as connection:
        rows = [
            connection.execute(text(f"SELECT * FROM {table}")).all()
            for table in ("reviewers", "access_codes", "sessions")
        ]
    return repr(rows)


def expire_sessions(store: TrialStore) -> None:
    execute(
        store,
        "UPDATE sessions SET created_at = now() - interval '12 hours', expires_at = now()",
    )


# Codes


def test_code_opens_a_session_for_its_reviewer(access, reviewer) -> None:
    token, session = access.sign_in(access.issue_code(reviewer))
    assert (session.reviewer.id, session.reviewer.label) == (reviewer, "First reviewer")
    assert access.session(token) == session


def test_code_can_be_typed_loosely(access, reviewer) -> None:
    code = access.issue_code(reviewer)
    typed = f" {code.lower().replace('-', ' ')} "
    assert access.sign_in(typed)[1].reviewer.id == reviewer


def test_codes_are_long_random_and_different(access, store) -> None:
    codes = {access.issue_code(store.add_reviewer(f"Reviewer {n}")) for n in range(5)}
    assert len(codes) == 5
    # The first group finds the record. The other twenty characters are the secret (100 bits).
    assert all(len("".join(code.split("-")[1:])) == 20 for code in codes)


@pytest.mark.parametrize(
    "change",
    [
        lambda code: "",
        lambda code: "not a code",
        lambda code: code[:-1],
        lambda code: code[:-1] + ("0" if code[-1] != "0" else "1"),
        lambda code: "ZZZZZZ" + code[6:],
        lambda code: code + "0",
        lambda code: code.replace("-", "\x00"),
        lambda code: "\ud800" + code,
    ],
)
def test_wrong_codes_are_rejected(access, reviewer, change: Callable[[str], str]) -> None:
    code = access.issue_code(reviewer)
    with pytest.raises(CodeRejected):
        access.sign_in(change(code))
    assert access.sign_in(code)


def test_unknown_codes_cost_as_much_work_as_wrong_ones(access, reviewer, monkeypatch) -> None:
    """Otherwise the time taken would show which codes exist."""
    code = access.issue_code(reviewer)
    hashed = []
    original = access._hash
    monkeypatch.setattr(access, "_hash", lambda *a: hashed.append(a) or original(*a))
    for attempt in (code[:-2] + "00", "ZZZZZZ" + code[6:], "nonsense"):
        with pytest.raises(CodeRejected):
            access.sign_in(attempt)
    assert len(hashed) == 3


def test_no_code_or_token_is_stored_or_logged(access, store, reviewer, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    code = access.issue_code(reviewer)
    token, _ = access.sign_in(code)
    with pytest.raises(CodeRejected):
        access.sign_in(code + "0")
    secret = "".join(code.split("-")[1:])
    for place in (everything_stored(store), caplog.text):
        for value in (code, secret, token):
            assert value not in place
    assert "scrypt$" in everything_stored(store)


def test_same_secret_would_be_stored_differently(access) -> None:
    assert access._new_hash("SAME") != access._new_hash("SAME")


def test_database_refuses_a_plaintext_code(store, reviewer) -> None:
    with pytest.raises(IntegrityError):
        execute(
            store,
            "INSERT INTO access_codes (id, reviewer_id, lookup, code_hash)"
            f" VALUES ('{uuid4()}', '{reviewer}', 'AAAAAA', 'plain-code')",
        )


# Replacing and revoking


def test_new_code_replaces_the_old_one_and_ends_its_sessions(access, reviewer) -> None:
    old = access.issue_code(reviewer)
    token, _ = access.sign_in(old)
    new = access.issue_code(reviewer)
    assert access.session(token) is None
    with pytest.raises(CodeRejected):
        access.sign_in(old)
    assert access.sign_in(new)[1].reviewer.id == reviewer


def test_revoking_ends_sessions_and_codes_but_keeps_history(access, store, reviewer, start) -> None:
    code = access.issue_code(reviewer)
    token, _ = access.sign_in(code)
    trial = start(reviewer)
    access.revoke(reviewer)
    assert access.session(token) is None
    with pytest.raises(CodeRejected):
        access.sign_in(code)
    with pytest.raises(ReviewerNotAllowed):
        access.issue_code(reviewer)
    assert store.get_trial(trial, reviewer).id == trial


@pytest.mark.parametrize("action", ["issue_code", "revoke"])
def test_unknown_reviewers_are_refused(access, action) -> None:
    with pytest.raises(ReviewerNotAllowed):
        getattr(access, action)(uuid4())


def test_codes_issued_together_leave_one_working(access, store, reviewer) -> None:
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: access.issue_code(reviewer), range(4)))
    working = 0
    for code in codes:
        try:
            access.sign_in(code)
            working += 1
        except CodeRejected:
            pass
    assert working == 1


# Sessions


def test_unknown_token_has_no_session(access) -> None:
    assert access.session("nonsense") is None
    assert access.session("") is None


def test_session_expires(access, store, reviewer) -> None:
    code = access.issue_code(reviewer)
    token, _ = access.sign_in(code)
    expire_sessions(store)
    assert access.session(token) is None
    # The identity outlives the session.
    assert access.sign_in(code)[1].reviewer.id == reviewer
    assert count(store, "sessions") == 1, "expired sessions are cleared at the next sign-in"


def test_signing_out_ends_only_that_session(access, reviewer) -> None:
    code = access.issue_code(reviewer)
    (first, _), (second, _) = access.sign_in(code), access.sign_in(code)
    assert first != second
    access.sign_out(first)
    access.sign_out(first)
    assert access.session(first) is None
    assert access.session(second) is not None


def test_unmigrated_database_counts_as_unavailable(empty_database: Engine) -> None:
    with pytest.raises(StorageUnavailable):
        ReviewerAccess(TrialStore(empty_database)).session("token")


# Limits on failed attempts


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_client_is_blocked_after_ten_failures_until_time_passes() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    assert [limiter.reserve("a") for _ in range(10)] == [None] * 10
    clock.now = 60
    assert limiter.reserve("a") == 840
    assert limiter.reserve("b") is None
    clock.now = 901
    assert limiter.reserve("a") is None


def test_successful_attempts_do_not_count_and_do_not_reset_failures() -> None:
    limiter = SignInLimiter(Clock())
    for _ in range(9):
        limiter.reserve("a")
    for _ in range(20):
        assert limiter.reserve("a") is None
        limiter.release("a")
    assert limiter.reserve("a") is None
    assert limiter.reserve("a") is not None


def test_many_addresses_together_are_limited_too() -> None:
    limiter = SignInLimiter(Clock())
    assert all(limiter.reserve(f"client-{n}") is None for n in range(100))
    assert limiter.reserve("another") is not None


def test_simultaneous_attempts_cannot_pass_the_limit() -> None:
    limiter = SignInLimiter(Clock())
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: limiter.reserve("a"), range(200)))
    assert results.count(None) == 10


# The administrator's tool


@pytest.fixture
def manage(database: Engine, monkeypatch, capsys) -> Callable[..., tuple[int, str]]:
    monkeypatch.setenv("TRIBUNAL_DATABASE_URL", database.url.render_as_string(hide_password=False))

    def run(*arguments: str) -> tuple[int, str]:
        status = main(list(arguments))
        return status, capsys.readouterr().out

    return run


def code_in(output: str) -> str:
    [code] = [word for word in output.split() if word.count("-") == 4 and word.isupper()]
    return code


def reviewer_in(output: str) -> UUID:
    return UUID(next(word for word in output.split() if len(word) == 36))


def test_administrator_adds_lists_replaces_and_revokes(manage, access) -> None:
    status, output = manage("add", "Course reviewer")
    code = code_in(output)
    person = access.sign_in(code)[1].reviewer
    assert (status, person.label, person.role) == (0, "Course reviewer", "reviewer")

    _, listing = manage("list")
    assert "Course reviewer" in listing and "active" in listing
    assert code not in listing

    _, output = manage("new-code", str(person.id))
    with pytest.raises(CodeRejected):
        access.sign_in(code)
    assert access.sign_in(code_in(output))[1].reviewer.id == person.id

    assert manage("revoke", str(person.id))[0] == 0
    with pytest.raises(CodeRejected):
        access.sign_in(code_in(output))
    assert "revoked" in manage("list")[1]


def test_administrator_can_add_the_owner(manage, access) -> None:
    _, output = manage("add", "Project owner", "--owner")
    assert access.sign_in(code_in(output))[1].reviewer.role == "owner"


def test_administrator_is_told_about_mistakes(manage, monkeypatch) -> None:
    assert manage("revoke", str(uuid4()))[0] == 1
    assert manage("add", "  ")[0] == 1
    monkeypatch.delenv("TRIBUNAL_DATABASE_URL")
    assert manage("list")[0] == 1
