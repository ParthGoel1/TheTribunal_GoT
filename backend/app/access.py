"""Reviewer access codes, sessions and sign-in limits.

A code proves who a reviewer is; a session remembers that for a while. Trials belong to the
reviewer, so replacing a code or losing a session never affects history.
"""

import hashlib
import hmac
import math
import re
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Connection

from app.store import ReviewerNotAllowed, TrialStore, run, transaction

SESSION_LIFETIME = timedelta(hours=12)

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Without I, L, O and U, which are easily misread.
LOOKUP_LENGTH, SECRET_LENGTH = 6, 20
CODE = re.compile(f"[{ALPHABET}]{{{LOOKUP_LENGTH + SECRET_LENGTH}}}")

# One of OWASP's recommended scrypt settings: about 16 MB for each check.
SCRYPT = {"n": 2**14, "r": 8, "p": 5}
# Checked when no code matches. No secret has this hash.
DECOY = f"scrypt${'00' * 16}${'00' * 32}"
CODE_IS_ACTIVE = (
    "access_codes.revoked_at IS NULL AND EXISTS (SELECT FROM reviewers"
    " WHERE reviewers.id = access_codes.reviewer_id AND reviewers.revoked_at IS NULL)"
)


class CodeRejected(Exception):
    """The access code is unknown, replaced or revoked. Callers must not say which."""


@dataclass(frozen=True)
class Reviewer:
    id: UUID
    label: str
    role: Literal["owner", "reviewer"]


@dataclass(frozen=True)
class Session:
    reviewer: Reviewer
    expires_at: datetime


class ReviewerAccess:
    def __init__(self, store: TrialStore) -> None:
        self.engine = store.engine
        self._checks = BoundedSemaphore(2)  # Limits the memory that sign-ins can use together.

    # Codes

    def issue_code(self, reviewer_id: UUID) -> str:
        """Create a reviewer's code and return it, once. An earlier code stops working."""
        secret = _random(SECRET_LENGTH)
        code_hash = self._new_hash(secret)
        with transaction(self.engine) as connection:
            allowed = run(
                connection,
                "SELECT 1 FROM reviewers WHERE id = :id AND revoked_at IS NULL FOR UPDATE",
                id=reviewer_id,
            ).first()
            if allowed is None:
                raise ReviewerNotAllowed("Unknown or revoked reviewer")
            _end_codes(connection, reviewer_id)
            lookup = None
            while lookup is None:  # Repeats only if another code has the same first group.
                lookup = run(
                    connection,
                    "INSERT INTO access_codes (id, reviewer_id, lookup, code_hash)"
                    " VALUES (:id, :reviewer, :lookup, :hash)"
                    " ON CONFLICT (lookup) DO NOTHING RETURNING lookup",
                    id=uuid4(),
                    reviewer=reviewer_id,
                    lookup=_random(LOOKUP_LENGTH),
                    hash=code_hash,
                ).scalar_one_or_none()
        groups = [secret[start : start + 5] for start in range(0, SECRET_LENGTH, 5)]
        return "-".join([lookup, *groups])

    def revoke(self, reviewer_id: UUID) -> None:
        """Stop a reviewer from signing in, at once. Their trials are kept."""
        with transaction(self.engine) as connection:
            found = run(
                connection,
                "UPDATE reviewers SET revoked_at = coalesce(revoked_at, now())"
                " WHERE id = :id RETURNING id",
                id=reviewer_id,
            ).first()
            if found is None:
                raise ReviewerNotAllowed("Unknown reviewer")
            _end_codes(connection, reviewer_id)

    # Sessions

    def sign_in(self, code: str) -> tuple[str, Session]:
        """Exchange a code for a new session token. Only the token's hash is stored."""
        typed = re.sub(r"[\s-]", "", code).upper()
        found = None
        if CODE.fullmatch(typed):
            with transaction(self.engine) as connection:
                found = run(
                    connection,
                    "SELECT id, code_hash FROM access_codes"
                    f" WHERE lookup = :lookup AND {CODE_IS_ACTIVE}",
                    lookup=typed[:LOOKUP_LENGTH],
                ).first()
        # Always do the same work, so that the time taken doesn't show which codes exist.
        matches = self._matches(typed[LOOKUP_LENGTH:], found.code_hash if found else DECOY)
        if not found or not matches:
            raise CodeRejected
        token = secrets.token_urlsafe(32)
        with transaction(self.engine) as connection:
            run(connection, "DELETE FROM sessions WHERE expires_at <= now()")
            # The code is checked again, because it may have been revoked in the meantime.
            run(
                connection,
                "INSERT INTO sessions (token_hash, access_code_id, expires_at)"
                " SELECT :token, id, now() + CAST(:lifetime AS interval)"
                f" FROM access_codes WHERE id = :code AND {CODE_IS_ACTIVE}",
                token=_token_hash(token),
                lifetime=SESSION_LIFETIME,
                code=found.id,
            )
        session = self.session(token)
        if session is None:
            raise CodeRejected
        return token, session

    def session(self, token: str) -> Session | None:
        """The session, unless it is unknown, expired, signed out or revoked."""
        with transaction(self.engine) as connection:
            found = run(
                connection,
                "SELECT reviewers.id, label, role, expires_at FROM sessions"
                " JOIN access_codes ON access_codes.id = access_code_id"
                " JOIN reviewers ON reviewers.id = reviewer_id"
                f" WHERE token_hash = :token AND expires_at > now() AND {CODE_IS_ACTIVE}",
                token=_token_hash(token),
            ).first()
        if found is None:
            return None
        return Session(Reviewer(found.id, found.label, found.role), found.expires_at)

    def sign_out(self, token: str) -> None:
        with transaction(self.engine) as connection:
            run(
                connection,
                "DELETE FROM sessions WHERE token_hash = :token",
                token=_token_hash(token),
            )

    # Hashing

    def _new_hash(self, secret: str) -> str:
        salt = secrets.token_bytes(16)
        return f"scrypt${salt.hex()}${self._hash(secret, salt).hex()}"

    def _matches(self, secret: str, stored: str) -> bool:
        _, salt, expected = stored.split("$")
        found = self._hash(secret, bytes.fromhex(salt))
        return hmac.compare_digest(found, bytes.fromhex(expected))

    def _hash(self, secret: str, salt: bytes) -> bytes:
        with self._checks:
            data = secret.encode("utf-8", "surrogatepass")
            return hashlib.scrypt(data, salt=salt, maxmem=2**26, dklen=32, **SCRYPT)


class SignInLimiter:
    """Limits failed sign-ins for each client address and for all of them together.

    It is kept in memory: addresses are never stored, and a restart clears the counts. That is
    enough for one process, because the codes are far too long to guess.
    """

    WINDOW = 15 * 60
    PER_CLIENT = 10
    TOTAL = 100

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def reserve(self, client: str) -> int | None:
        """Count an attempt as failed before it is checked, so that simultaneous attempts can't
        pass the limit. Returns the seconds to wait if the attempt is refused."""
        now = self._clock()
        with self._lock:
            for address in list(self._failures):
                times = self._failures[address]
                while times and times[0] <= now - self.WINDOW:
                    times.popleft()
                if not times:
                    del self._failures[address]
            recent = sorted(time for times in self._failures.values() for time in times)
            own = self._failures.get(client, ())
            waits = []
            if len(own) >= self.PER_CLIENT:
                waits.append(own[0])
            if len(recent) >= self.TOTAL:
                waits.append(recent[0])
            if waits:
                return math.ceil(max(waits) + self.WINDOW - now)
            self._failures[client].append(now)
            return None

    def release(self, client: str) -> None:
        """Forget an attempt that turned out to be successful. Earlier failures still count."""
        with self._lock:
            if self._failures.get(client):
                self._failures[client].pop()


def _random(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def _token_hash(token: str) -> str:
    # A token is long and random, so it needs no salt or slow hash.
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def _end_codes(connection: Connection, reviewer_id: UUID) -> None:
    run(
        connection,
        "DELETE FROM sessions USING access_codes"
        " WHERE access_code_id = access_codes.id AND reviewer_id = :id",
        id=reviewer_id,
    )
    run(
        connection,
        "UPDATE access_codes SET revoked_at = now() WHERE reviewer_id = :id AND revoked_at IS NULL",
        id=reviewer_id,
    )
