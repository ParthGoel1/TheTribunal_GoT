"""A real, disposable PostgreSQL for persistence tests.

Set TRIBUNAL_TEST_DATABASE_URL to use an existing server; otherwise a container is started and
removed. Every test gets its own new database, and only databases created here are dropped.
"""

import os
import socket
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from app.budget import set_budget
from app.case_assets import Case, load_case
from app.database import connect, upgrade
from app.main import MODEL_ALLOWLIST
from app.model_config import Allowlist, load_allowlist
from app.roles import ROLES
from app.store import TrialStore
from tests.synthetic_case import write_case

IMAGE = "postgres:17-alpine"
DISTINCT = {role.id: f"synthetic/model-{n}" for n, role in enumerate(ROLES, start=1)}


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that would contact another machine, such as a model provider."""
    look_up, connect_socket = socket.getaddrinfo, socket.socket.connect

    def check(host: Any) -> None:
        if host not in {None, "", "localhost", "127.0.0.1", "::1"}:
            raise AssertionError(f"A test tried to use the network: {host!r}")

    def guarded_look_up(host: Any, *arguments: Any, **options: Any) -> Any:
        check(host)
        return look_up(host, *arguments, **options)

    def guarded_connect(self: socket.socket, address: Any) -> None:
        if self.family in {socket.AF_INET, socket.AF_INET6}:
            check(address[0])
        connect_socket(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_look_up)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture(scope="session")
def postgres_server() -> Iterator[Engine]:
    if url := os.environ.get("TRIBUNAL_TEST_DATABASE_URL"):
        yield connect(url, limited=False).execution_options(isolation_level="AUTOCOMMIT")
        return
    try:
        container = _docker(
            *("run", "--detach", "--rm", "--publish", "127.0.0.1::5432"),
            *("--env", "POSTGRES_HOST_AUTH_METHOD=trust", "--tmpfs", "/var/lib/postgresql/data"),
            *(IMAGE, "-c", "fsync=off"),
        )
    except (OSError, subprocess.CalledProcessError) as error:
        pytest.fail(f"Start Docker or set TRIBUNAL_TEST_DATABASE_URL to run these tests: {error}")
    try:
        address = _docker("port", container, "5432/tcp").splitlines()[0]
        server = connect(f"postgresql://postgres@{address}/postgres", limited=False)
        _wait_until_ready(server)
        yield server.execution_options(isolation_level="AUTOCOMMIT")
        server.dispose()
    finally:
        _docker("stop", "--time", "1", container)


@pytest.fixture(scope="session")
def migrated_template(postgres_server: Engine) -> Iterator[str]:
    with _new_database(postgres_server) as name:
        engine = _open(postgres_server, name)
        upgrade(engine)
        engine.dispose()
        yield name


@pytest.fixture
def empty_database(postgres_server: Engine) -> Iterator[Engine]:
    with _new_database(postgres_server) as name:
        engine = _open(postgres_server, name)
        yield engine
        engine.dispose()


@pytest.fixture
def database(postgres_server: Engine, migrated_template: str) -> Iterator[Engine]:
    with _new_database(postgres_server, template=migrated_template) as name:
        engine = _open(postgres_server, name)
        yield engine
        engine.dispose()


@pytest.fixture
def case(tmp_path: Path) -> Case:
    return load_case(tmp_path / "case", write_case(tmp_path / "case"))


@pytest.fixture
def store(database: Engine) -> TrialStore:
    return TrialStore(database)


@pytest.fixture
def reviewer(store: TrialStore) -> UUID:
    return store.add_reviewer("First reviewer")


@pytest.fixture
def start(store: TrialStore, case: Case) -> Callable[..., UUID]:
    def start_trial(reviewer: UUID, **changes: Any) -> UUID:
        options = {"mode": "seven_models", "assignments": DISTINCT, "allowlist": allowlist()}
        return store.start_trial(reviewer, case, **(options | changes))

    return start_trial


@pytest.fixture
def budget(store: TrialStore) -> None:
    """More than enough for any paid trial of a test."""
    set_budget(store.engine, Decimal(100), 100, "Test")


def allowlist() -> Allowlist:
    return load_allowlist(MODEL_ALLOWLIST)


class _new_database:
    def __init__(self, server: Engine, template: str = "template1") -> None:
        self.server, self.template = server, template
        self.name = f"tribunal_test_{uuid.uuid4().hex}"

    def __enter__(self) -> str:
        with self.server.connect() as connection:
            connection.execute(text(f"CREATE DATABASE {self.name} TEMPLATE {self.template}"))
        return self.name

    def __exit__(self, *_: object) -> None:
        with self.server.connect() as connection:
            connection.execute(text(f"DROP DATABASE {self.name} WITH (FORCE)"))


def _open(server: Engine, name: str) -> Engine:
    return connect(server.url.set(database=name).render_as_string(hide_password=False))


def _wait_until_ready(server: Engine) -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            with server.connect():
                return
        except OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def _docker(*arguments: str) -> str:
    result = subprocess.run(["docker", *arguments], check=True, capture_output=True, text=True)
    return result.stdout.strip()
