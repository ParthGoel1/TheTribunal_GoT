"""NFR-01 to NFR-03; AC-20, AC-26: managing the hosted database from the owner's computer.

A disposable PostgreSQL stands in for the hosted one. No keychain or clipboard is touched.
"""

import asyncio
import subprocess
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, make_url, text

from app import database_access
from app.access import ReviewerAccess
from app.budget import read_budget
from app.case_assets import BUNDLE, load_case
from app.database import connect, storage_status
from app.execution import run_stored_trial
from app.store import TrialStore
from tests.conftest import DISTINCT, IMAGE, _docker, _wait_until_ready, allowlist
from tests.synthetic_case import write_case
from tests.test_execution import QUICK
from tests.test_pipeline import RecordingClient
from tools import hosted


class Desk:
    """The owner's keychain and clipboard."""

    def __init__(self) -> None:
        self.secret: str | None = None
        self.clipboard = ""


@pytest.fixture
def desk(monkeypatch) -> Desk:
    desk = Desk()
    monkeypatch.setattr(hosted, "save_secret", lambda value: setattr(desk, "secret", value))
    monkeypatch.setattr(hosted, "read_secret", lambda: desk.secret)
    monkeypatch.setattr(hosted, "copy", lambda value: setattr(desk, "clipboard", value))
    return desk


@pytest.fixture(scope="module")
def container() -> Iterator[str]:
    """A server of its own, because the PostgreSQL tools must reach it from another container."""
    container = _docker(
        *("run", "--detach", "--rm", "--publish", "127.0.0.1::5432"),
        *("--env", "POSTGRES_PASSWORD=super-only", "--tmpfs", "/var/lib/postgresql/data"),
        *(IMAGE, "-c", "fsync=off"),
    )
    try:
        yield container
    finally:
        _docker("stop", "--time", "1", container)


@pytest.fixture
def server(container: str, monkeypatch) -> Iterator[Callable[[str], str]]:
    """Creates databases with an administrator who is no superuser, as on Render."""
    address = _docker("port", container, "5432/tcp").splitlines()[0]
    root = connect(f"postgresql://postgres:super-only@{address}/postgres", limited=False)
    _wait_until_ready(root)
    names = []

    def create(name: str) -> str:
        for earlier in names:  # A new hosted database is a new server, without the old account.
            old = connect(root.url.set(database=earlier).render_as_string(hide_password=False))
            with old.begin() as connection:
                connection.execute(text("DROP OWNED BY tribunal_app"))
            old.dispose()
        with root.execution_options(isolation_level="AUTOCOMMIT").connect() as connection:
            connection.execute(text("DROP ROLE IF EXISTS tribunal_app"))
            connection.execute(text(f"CREATE ROLE boss_{name} LOGIN CREATEROLE PASSWORD 'boss'"))
            connection.execute(text(f"CREATE DATABASE {name} OWNER boss_{name}"))
        names.append(name)
        return f"postgresql://boss_{name}:boss@{address}/{name}"

    monkeypatch.setattr(hosted, "HOST", "127.0.0.1")
    monkeypatch.setattr(hosted, "TLS", {})
    # The tools reach the server from inside its own network.
    monkeypatch.setattr(hosted, "NETWORK", ("--network", f"container:{container}"))
    monkeypatch.setattr(hosted, "tool_address", lambda url: ("127.0.0.1", 5432))
    yield create
    with root.execution_options(isolation_level="AUTOCOMMIT").connect() as connection:
        for name in names:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        for role in ("tribunal_app", *(f"boss_{name}" for name in names)):
            connection.execute(text(f"DROP ROLE IF EXISTS {role}"))
    root.dispose()


@pytest.fixture
def run(desk: Desk, capsys, monkeypatch) -> Callable[..., tuple[int, str]]:
    def command(*arguments: str, typed: str = "", expect_usage: bool = False) -> tuple[int, str]:
        monkeypatch.setattr(hosted, "ask_secretly", lambda _: typed)
        try:
            status = hosted.main(list(arguments))
        except SystemExit as error:
            assert expect_usage
            status = int(str(error.code))
        printed = capsys.readouterr()
        return status, printed.out + printed.err

    return command


@pytest.fixture
def database_url(server, run) -> str:
    address = server("first")
    assert run("connect", typed=f"  {address}\n")[0] == 0
    assert run("prepare")[0] == 0
    return address


def engine(address: str) -> Engine:
    return connect(address)


# The connection


def test_nothing_works_before_connecting(run) -> None:
    status, output = run("status")
    assert status == 1 and "connect" in output


@pytest.mark.parametrize(
    "typed",
    ["", "hello", "postgresql://u:SECRET@localhost/db", "https://u:SECRET@x.render.com/db"],
)
def test_only_a_hosted_database_is_accepted_and_nothing_is_repeated(run, desk, typed) -> None:
    status, output = run("connect", typed=typed)
    assert status == 1 and desk.secret is None
    assert "SECRET" not in output


def test_a_failed_connection_is_not_saved_and_shows_no_password(server, run, desk) -> None:
    address = server("wrong").replace(":boss@", ":SECRET@")
    status, output = run("connect", typed=address)
    assert status == 1 and desk.secret is None
    assert "SECRET" not in output


def test_the_real_connection_checks_the_servers_certificate() -> None:
    assert hosted.TLS["sslmode"] == "verify-full"
    assert Path(hosted.TLS["sslrootcert"]).is_file()
    assert hosted.HOST == ".render.com"


# Setting up


def test_preparing_migrates_and_allows_no_spending(run, database_url) -> None:
    administrator = engine(database_url)
    assert storage_status(administrator) == "ready"
    assert read_budget(administrator).limit_usd == 0
    run("budget", "1.5", "--note", "Approved")
    run("prepare")
    assert read_budget(administrator).limit_usd == Decimal("1.5"), "a later repeat keeps it"


def test_the_app_address_goes_to_the_clipboard_only(run, database_url, desk) -> None:
    status, output = run("app-url")
    address = make_url(desk.clipboard)
    assert status == 0 and address.username == database_access.APP_ROLE
    assert address.password and address.password not in output
    account = f"tribunal_app:{address.password}"
    assert storage_status(engine(database_url.replace("boss_first:boss", account))) == "ready"
    run("app-url")
    assert make_url(desk.clipboard).password != address.password


def test_the_app_uses_renders_private_network() -> None:
    external = "postgresql://boss:pw@dpg-abc-a.singapore-postgres.render.com/tribunal"
    internal = make_url(hosted.internal_address(external, "tribunal_app", "secret"))
    assert (internal.host, internal.database) == ("dpg-abc-a", "tribunal")
    assert internal.query["sslmode"] == "require"


def test_the_case_is_verified_before_it_is_copied(run, desk, tmp_path, monkeypatch) -> None:
    manifest = write_case(tmp_path / "case")
    monkeypatch.setattr(hosted, "CASE_MANIFEST", manifest)
    status, output = run("case", str(tmp_path / "case"))
    assert status == 0 and "kettle" not in output
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / BUNDLE).write_text(desk.clipboard)
    assert load_case(tmp_path / "secrets", manifest).case_id == "SYNTHETIC-1"
    desk.clipboard = ""
    (tmp_path / "case" / "judge_a.json").write_text("{}")
    assert run("case", str(tmp_path / "case"))[0] == 1 and desk.clipboard == ""


# Reviewers


def test_codes_reach_only_the_clipboard_and_work(run, database_url, desk) -> None:
    status, output = run("add", "Project owner", "--owner")
    code = desk.clipboard
    assert status == 0 and code.count("-") == 4 and code not in output
    access = ReviewerAccess(TrialStore(engine(database_url)))
    _, session = access.sign_in(code)
    assert (session.reviewer.label, session.reviewer.role) == ("Project owner", "owner")
    run("add", "Professor")
    status, output = run("list")
    assert "Professor" in output and "Project owner" in output and desk.clipboard not in output


def test_a_second_reviewer_with_the_same_label_is_refused(run, database_url) -> None:
    run("add", "Professor")
    status, output = run("add", "Professor")
    assert status == 1 and "new-code" in output
    assert len(run("list")[1].splitlines()) == 1


def test_replacing_and_revoking_by_label(run, database_url, desk) -> None:
    run("add", "Professor")
    first = desk.clipboard
    assert run("new-code", "professor")[0] == 0
    access = ReviewerAccess(TrialStore(engine(database_url)))
    assert desk.clipboard != first
    access.sign_in(desk.clipboard)
    assert run("revoke", "Professor")[0] == 0
    for code in (first, desk.clipboard):
        with pytest.raises(Exception, match="^$"):
            access.sign_in(code)
    assert run("new-code", "Nobody")[0] == 1


# Budget


def test_the_budget_never_exceeds_what_was_approved_for_hosting(run, database_url) -> None:
    status, output = run("budget", "3.01", "--note", "Too much")
    assert status == 1 and "3.00" in output
    assert read_budget(engine(database_url)).limit_usd == 0
    assert run("budget", "3", "--note", "Approved")[0] == 0
    assert read_budget(engine(database_url)).limit_usd == 3


def test_the_real_cost_of_a_call_can_be_recorded(run, filled) -> None:
    with engine(filled).connect() as connection:
        attempt = connection.execute(text("SELECT id FROM model_calls LIMIT 1")).scalar_one()
    assert run("settle", str(attempt), "0.01")[0] == 0
    with engine(filled).connect() as connection:
        query = text("SELECT latest_cost_usd FROM call_costs WHERE attempt_id = :id")
        assert connection.execute(query, {"id": attempt}).scalar_one() == Decimal("0.01")
    assert run("settle", "not-an-id-in-use", "0.01", expect_usage=True)[0] == 2


# Backups


@pytest.fixture
def filled(database_url, tmp_path) -> str:
    store = TrialStore(engine(database_url))
    case = load_case(tmp_path / "case", write_case(tmp_path / "case"))
    reviewer = store.add_reviewer("Reviewer")
    trial = store.start_trial(reviewer, case, "seven_models", DISTINCT, allowlist(), settings=QUICK)
    asyncio.run(run_stored_trial(store, trial, case, RecordingClient()))
    store.save_judgment(trial, reviewer, "UNDECIDED", "Because")
    return database_url


def test_a_backup_is_private_and_proved_by_restoring_it(run, filled, tmp_path) -> None:
    status, output = run("backup", "--folder", str(tmp_path / "backups"))
    assert status == 0 and "identical" in output, output
    [dump] = (tmp_path / "backups").glob("*.dump")
    assert dump.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "backups").stat().st_mode & 0o777 == 0o700
    assert "boss" not in output


def test_a_backup_restores_into_a_new_database(run, filled, server, tmp_path) -> None:
    run("backup", "--folder", str(tmp_path / "backups"))
    [dump] = (tmp_path / "backups").glob("*.dump")
    before = hosted.fingerprints(engine(filled))
    status, output = run("restore", str(dump))
    assert status == 1 and "empty" in output, "never over existing records"

    second = server("second")
    run("connect", typed=second)
    status, output = run("restore", str(dump))
    assert status == 0, output
    assert hosted.fingerprints(engine(second)) == before
    assert storage_status(engine(second)) == "ready"
    assert run("app-url")[0] == 0


def test_a_failing_tool_shows_no_password(run, filled, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(hosted, "tool_address", lambda url: ("127.0.0.1", 1))
    status, output = run("backup", "--folder", str(tmp_path / "backups"))
    assert status == 1 and "boss@" not in output
    assert not list((tmp_path / "backups").glob("*.dump"))


def test_secrets_never_appear_in_a_process_list(filled, run, tmp_path, monkeypatch) -> None:
    calls = []
    real = subprocess.run

    def record(arguments, **options):
        calls.append(" ".join(map(str, arguments)))
        return real(arguments, **options)

    monkeypatch.setattr(hosted.subprocess, "run", record)
    run("backup", "--folder", str(tmp_path / "backups"))
    assert calls and not any("PGPASSWORD=" in call or ":boss" in call for call in calls)


def test_the_previous_app_can_be_let_back_in_without_losing_records(run, filled) -> None:
    before = hosted.fingerprints(engine(filled))
    code, shown = run("allow-previous-app")
    assert (code, storage_status(engine(filled))) == (0, "needs_migration")
    assert "No record was changed" in shown
    assert run("allow-previous-app")[0] == 1, "there is only one step back"
    assert run("prepare")[0] == 0
    assert storage_status(engine(filled)) == "ready"
    after = hosted.fingerprints(engine(filled))
    changed = {line.split()[0] for line in before ^ after}
    assert not changed
