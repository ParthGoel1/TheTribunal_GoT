"""Manage the hosted database from the owner's computer. The free hosting plan has no terminal.

    uv run python -m tools.hosted connect              save the database's address, asked secretly
    uv run python -m tools.hosted prepare              migrations, limited account, budget of $0
    uv run python -m tools.hosted allow-previous-app   go back to the app of Turn 11
    uv run python -m tools.hosted app-url              copy the app's own address, for Render
    uv run python -m tools.hosted case FOLDER          copy the verified case, for Render
    uv run python -m tools.hosted add "Professor"      create a reviewer and copy their code
    uv run python -m tools.hosted new-code "Professor" replace a lost code
    uv run python -m tools.hosted revoke "Professor"   stop a reviewer from signing in
    uv run python -m tools.hosted list                 reviewers, without codes
    uv run python -m tools.hosted status               database, budget and trials
    uv run python -m tools.hosted budget 0 --note STOP change the limit for paid calls
    uv run python -m tools.hosted settle ATTEMPT COST  record what a call really cost
    uv run python -m tools.hosted backup               save a backup and test it
    uv run python -m tools.hosted restore FILE         fill a new, empty database

Secrets are never printed. The administrator's address stays in the macOS keychain; codes and
other secrets go to the clipboard. The local databases can't be reached with this tool.
"""

import argparse
import getpass
import hashlib
import os
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import certifi
from sqlalchemy import URL, Engine, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from app import database_access
from app.access import ReviewerAccess
from app.budget import read_budget, set_budget
from app.case_assets import CaseAssetsError, bundle_case, load_case
from app.database import connect, storage_status
from app.journal import CallDetails
from app.main import CASE_MANIFEST
from app.manage_budget import _count, _dollars, _show
from app.store import StoreError, TrialStore, run, transaction

HOST = ".render.com"
# The certificate proves that this really is the hosting provider's server.
TLS: Mapping[str, str] = {"sslmode": "verify-full", "sslrootcert": certifi.where()}
KEYCHAIN = "tribunal-hosted-database"
# DEC-70: what the owner allows for hosted trials, out of the shared key's $5.
HOSTED_CEILING = Decimal("3.00")
BACKUPS = Path.home() / "Tribunal-private-backups"
NETWORK: tuple[str, ...] = ()
RECORDS = tuple(
    name
    for name in database_access.RIGHTS
    if name not in {"sessions", "call_costs", "trial_commitments"}  # Sign-ins aren't backed up.
)


class Problem(Exception):
    """Something the owner can act on. The message holds no secret."""


# The owner's computer


def ask_secretly(question: str) -> str:
    return getpass.getpass(question)


def save_secret(value: str) -> None:
    if set(value) & set("\"'\\\n "):
        raise Problem("The address has unexpected characters.")
    # Sent as input, because other programs can read the arguments of a command.
    command = f'add-generic-password -U -a owner -s {KEYCHAIN} -w "{value}"\n'
    subprocess.run(["security", "-i"], input=command, text=True, check=True, capture_output=True)
    if read_secret() != value:
        raise Problem("The keychain didn't save the address.")


def read_secret() -> str | None:
    found = subprocess.run(
        ["security", "find-generic-password", "-a", "owner", "-s", KEYCHAIN, "-w"],
        capture_output=True,
        text=True,
    )
    return found.stdout.strip() if found.returncode == 0 else None


def copy(value: str) -> None:
    subprocess.run(["pbcopy"], input=value, text=True, check=True)


# Addresses


def administrator_address(typed: str) -> URL:
    try:
        url = make_url(typed.strip())
    except ArgumentError:
        raise Problem("That isn't a database address.") from None
    if url.drivername not in {"postgres", "postgresql"} or not url.password or not url.database:
        raise Problem("Copy the External Database URL, which starts with postgresql://.")
    if not (url.host or "").endswith(HOST):
        raise Problem(f"Only a database at *{HOST} is accepted. Use its external address.")
    return url.set(query=dict(TLS))


def internal_address(external: str, role: str, password: str) -> str:
    """Render services in the same region reach the database by the first part of its name."""
    url = make_url(external)
    private = (url.host or "").split(".")[0]
    address = URL.create(
        "postgresql", role, password, private, 5432, url.database, {"sslmode": "require"}
    )
    return address.render_as_string(hide_password=False)


def tool_address(url: URL) -> tuple[str, int]:
    return url.host or "", url.port or 5432


@contextmanager
def administrator(secret: str | None = None) -> Iterator[Engine]:
    saved = secret or read_secret()
    if not saved:
        raise Problem("Run `connect` first.")
    engine = connect(administrator_address(saved).render_as_string(hide_password=False))
    try:
        yield engine
    finally:
        engine.dispose()


# Commands


def save_connection() -> None:
    typed = ask_secretly("External Database URL (it stays hidden): ")
    address = administrator_address(typed)
    with administrator(address.render_as_string(hide_password=False)) as engine:
        with engine.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
    save_secret(address.set(query={}).render_as_string(hide_password=False))
    print(f"Connected to PostgreSQL {version}. The address is saved in your keychain.")


def prepare(engine: Engine) -> None:
    database_access.prepare(engine)
    if read_budget(engine) is None:
        set_budget(engine, Decimal(0), 5, "No paid calls approved")
    print("The database is up to date, and the app's account has only the rights it needs.")
    _show(engine)


def allow_previous_app(engine: Engine) -> None:
    """Migration 0009 only adds things that the app of Turn 11 ignores. But that app accepts new
    trials and judgments only if the database names the version it knows."""
    with transaction(engine) as connection:
        changed = run(
            connection,
            "UPDATE alembic_version SET version_num = '0008' WHERE version_num = '0009'",
        ).rowcount
    if not changed:
        raise Problem("Nothing was changed. This works only if the database is at 0009.")
    print("The app of Turn 11 can work with this database again. No record was changed.")
    print("Run `prepare` before you deploy the newer app again.")


def copy_app_address(engine: Engine) -> None:
    password = database_access.set_app_password(engine)
    external = engine.url.render_as_string(hide_password=False)
    copy(internal_address(external, database_access.APP_ROLE, password))
    print("Copied. Paste it at Render as the value of TRIBUNAL_DATABASE_URL.")
    print("An earlier address stops working, so the app needs this one from now on.")


def copy_case(folder: Path) -> None:
    load_case(folder, CASE_MANIFEST)  # Refuses anything but the approved text.
    copy(bundle_case(folder))
    print("Copied. Paste it at Render as the secret file case-bundle.json. It is private.")


def add_reviewer(engine: Engine, label: str, owner: bool) -> None:
    label = label.strip()
    if not label:
        raise Problem("Give the reviewer a label.")
    if _matching(engine, label):
        raise Problem("This label is taken. Use new-code to replace a lost code.")
    store = TrialStore(engine)
    reviewer = store.add_reviewer(label, "owner" if owner else "reviewer")
    _copy_code(engine, reviewer, label)


def _copy_code(engine: Engine, reviewer: UUID, label: str) -> None:
    copy(ReviewerAccess(TrialStore(engine)).issue_code(reviewer))
    print(f"The access code for {label} is in the clipboard. It can't be shown again.")
    print("Send it privately, then copy something else.")


def _matching(engine: Engine, label: str) -> list[UUID]:
    with transaction(engine) as connection:
        found = run(
            connection,
            "SELECT id FROM reviewers WHERE lower(label) = lower(:label) AND revoked_at IS NULL",
            label=label.strip(),
        ).all()
    return [row.id for row in found]


def _reviewer(engine: Engine, label: str) -> UUID:
    found = _matching(engine, label)
    if len(found) != 1:
        raise Problem("No single active reviewer has this label. See `list`.")
    return found[0]


def list_reviewers(engine: Engine) -> None:
    with transaction(engine) as connection:
        found = run(
            connection,
            "SELECT label, role, revoked_at, (SELECT count(*) FROM trials"
            " WHERE reviewer_id = reviewers.id) AS trials FROM reviewers ORDER BY created_at",
        ).all()
    for row in found:
        state = "revoked" if row.revoked_at else "active"
        print(f"{state:8}  {row.role:8}  {row.trials:3} trials  {row.label}")


def show_status(engine: Engine) -> None:
    print(f"Database   {storage_status(engine)}")
    with transaction(engine) as connection:
        facts = run(
            connection,
            "SELECT pg_size_pretty(pg_database_size(current_database())) AS size,"
            " (SELECT count(*) FROM trials) AS trials,"
            " (SELECT count(*) FROM trials WHERE finished_at IS NULL) AS running",
        ).one()
    print(f"Size       {facts.size} of 1 GB")
    print(f"Trials     {facts.trials}, of which {facts.running} unfinished")
    _show(engine)


def change_budget(engine: Engine, limit: Decimal, daily: int, note: str) -> None:
    if limit > HOSTED_CEILING:
        raise Problem(f"The owner allows at most ${HOSTED_CEILING} for hosted trials.")
    set_budget(engine, limit, daily, note)
    _show(engine)


# Backups


def _sum(table: str) -> str:
    return (
        f"SELECT '{table} ' || count(*) || ' ' || coalesce(md5(string_agg(line, '|' ORDER BY line"
        f" COLLATE \"C\")), '-') FROM (SELECT t::text AS line FROM {table} t) lines"
    )


FINGERPRINTS = " UNION ALL ".join(_sum(table) for table in RECORDS)


def fingerprints(engine: Engine) -> set[str]:
    """The number of rows and a checksum of every table."""
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL TimeZone = 'UTC'"))
        return set(connection.execute(text(FINGERPRINTS)).scalars())


def back_up(engine: Engine, folder: Path) -> None:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    before = fingerprints(engine)
    dump = _tool(
        engine,
        *("pg_dump", "--format=custom", "--no-owner", "--no-privileges"),
        "--exclude-table-data=sessions",
    )
    file = folder / f"tribunal-hosted-{datetime.now():%Y%m%d-%H%M%S}.dump"
    descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as target:
        target.write(dump)
    print(f"Saved {file}")
    print(f"SHA-256 {hashlib.sha256(dump).hexdigest()}")
    restored = _restored_fingerprints(engine, dump)
    if restored == before:
        print("Restored it into a disposable database: all records are identical.")
    elif fingerprints(engine) != before:
        raise Problem("Records changed meanwhile, so it couldn't be compared. Repeat it.")
    else:
        raise Problem("The restored copy differs. Don't rely on this backup.")


def restore(engine: Engine, file: Path) -> None:
    with engine.connect() as connection:
        tables = connection.execute(
            text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
        ).scalar_one()
    if tables:
        raise Problem("This database isn't empty. Restore only into a new one.")
    _tool(
        engine,
        *("pg_restore", "--no-owner", "--no-privileges", "--exit-on-error"),
        *("--single-transaction", f"--dbname={engine.url.database}"),
        data=file.read_bytes(),
    )
    print("Restored. Everyone has to sign in again; their codes still work.")
    prepare(engine)


def _image(engine: Engine) -> str:
    with engine.connect() as connection:
        number = connection.execute(text("SHOW server_version_num")).scalar_one()
    return f"postgres:{int(number) // 10000}-alpine"  # The tools must be as new as the server.


def _tool(engine: Engine, *command: str, data: bytes | None = None) -> bytes:
    """Run a PostgreSQL program in a container. It gets the password only by its environment."""
    host, port = tool_address(engine.url)
    settings = {
        "PGHOST": host,
        "PGPORT": str(port),
        "PGUSER": engine.url.username or "",
        "PGPASSWORD": str(engine.url.password),
        "PGDATABASE": engine.url.database or "",
        "PGCONNECT_TIMEOUT": "20",
    }
    files: tuple[str, ...] = ()
    if TLS:
        settings |= {"PGSSLMODE": TLS["sslmode"], "PGSSLROOTCERT": "/certificates.pem"}
        files = ("--volume", f"{TLS['sslrootcert']}:/certificates.pem:ro")
    names = [part for name in settings for part in ("--env", name)]
    return _docker(
        *("run", "--rm", "--interactive", *NETWORK, *files, *names, _image(engine), *command),
        data=data,
        settings=settings,
    )


def _restored_fingerprints(engine: Engine, dump: bytes) -> set[str]:
    name = f"tribunal-restore-check-{os.getpid()}"
    psql = ("exec", "--interactive", name, "psql", "-h", "127.0.0.1", "-U", "postgres")
    _docker(
        *("run", "--detach", "--rm", "--name", name, "--network", "none"),
        *("--tmpfs", "/var/lib/postgresql", "--env", "PGDATA=/var/lib/postgresql/data"),
        *("--env", "POSTGRES_HOST_AUTH_METHOD=trust", _image(engine)),
    )
    try:
        for _ in range(60):
            try:
                _docker(*psql, "-c", "SELECT 1")
                break
            except Problem:
                time.sleep(0.5)
        _docker(
            *("exec", "--interactive", name, "pg_restore", "-U", "postgres", "--dbname=postgres"),
            *("--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction"),
            data=dump,
        )
        query = f"SET TimeZone = 'UTC'; {FINGERPRINTS}"
        return set(_docker(*psql, "-qAt", "-c", query).decode().split("\n")) - {""}
    finally:
        _docker("stop", "--time", "1", name)


def _docker(
    *arguments: str, data: bytes | None = None, settings: Mapping[str, str] | None = None
) -> bytes:
    try:
        return subprocess.run(
            ["docker", *arguments],
            input=data,
            check=True,
            capture_output=True,
            env={**os.environ, **(settings or {})},
        ).stdout
    except FileNotFoundError:
        raise Problem("Docker isn't installed.") from None
    except subprocess.CalledProcessError as error:
        lines = error.stderr.decode(errors="replace").strip().splitlines()
        reason = lines[-1] if lines else "no message"
        if password := (settings or {}).get("PGPASSWORD"):
            reason = reason.replace(password, "***")
        raise Problem(f"Docker or a PostgreSQL tool failed: {reason}") from None


# Command line


def main(arguments: list[str]) -> int:
    options = _parser().parse_args(arguments)
    try:
        if options.action == "connect":
            save_connection()
        elif options.action == "case":
            copy_case(options.folder)
        else:
            with administrator() as engine:
                _manage(engine, options)
    except (Problem, StoreError, CaseAssetsError) as error:
        print(error, file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        # The driver's message can name the address, but never the password.
        cause = getattr(error, "orig", None) or error
        print(f"The database refused or didn't answer: {type(cause).__name__}", file=sys.stderr)
        print("Check that it is available and allows connections from here.", file=sys.stderr)
        return 1
    return 0


def _manage(engine: Engine, options: argparse.Namespace) -> None:
    match options.action:
        case "prepare":
            prepare(engine)
        case "allow-previous-app":
            allow_previous_app(engine)
        case "app-url":
            copy_app_address(engine)
        case "add":
            add_reviewer(engine, options.label, options.owner)
        case "new-code":
            _copy_code(engine, _reviewer(engine, options.label), options.label)
        case "revoke":
            ReviewerAccess(TrialStore(engine)).revoke(_reviewer(engine, options.label))
            print("Revoked. The reviewer is signed out, and their trials are kept.")
        case "list":
            list_reviewers(engine)
        case "status":
            show_status(engine)
        case "budget":
            change_budget(engine, options.limit, options.daily_trials, options.note)
        case "settle":
            details = CallDetails(actual_cost_usd=options.cost)
            TrialStore(engine).record_correction(uuid4(), options.attempt, details)
            print("Recorded. The original record is kept.")
        case "backup":
            back_up(engine, options.folder)
        case "restore":
            restore(engine, options.file)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.hosted",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    actions = parser.add_subparsers(dest="action", required=True, metavar="COMMAND")
    for name in ("connect", "prepare", "allow-previous-app", "app-url", "list", "status"):
        actions.add_parser(name)
    actions.add_parser("case").add_argument("folder", type=Path)
    add = actions.add_parser("add")
    add.add_argument("label", help="a role such as Professor; avoid personal details")
    add.add_argument("--owner", action="store_true", help="the project owner")
    for name in ("new-code", "revoke"):
        actions.add_parser(name).add_argument("label")
    budget = actions.add_parser("budget")
    budget.add_argument("limit", type=_dollars, help="total for the hosted database, in dollars")
    budget.add_argument("--daily-trials", type=_count, default=5, help="paid trials per reviewer")
    budget.add_argument("--note", required=True)
    settle = actions.add_parser("settle")
    settle.add_argument("attempt", type=UUID)
    settle.add_argument("cost", type=_dollars, help="the whole cost of the call, in dollars")
    actions.add_parser("backup").add_argument("--folder", type=Path, default=BACKUPS)
    actions.add_parser("restore").add_argument("file", type=Path)
    return parser


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
