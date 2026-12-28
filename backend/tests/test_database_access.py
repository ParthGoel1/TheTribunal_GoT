"""NFR-02, NFR-03; AC-11, AC-20, AC-26: the running app has only the rights that it needs.

The administrator here is no superuser, like the account of a hosted database.
"""

import asyncio
from collections.abc import Iterator
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import DBAPIError

from app import database_access
from app.access import ReviewerAccess
from app.budget import read_budget, set_budget
from app.database import connect, storage_status
from app.execution import run_stored_trial
from app.main import create_app
from app.sample import SampleModel
from app.store import BudgetRefused, TrialEnded, TrialStore
from tests.clients import browser, sign_in, url
from tests.conftest import DISTINCT, _new_database, allowlist
from tests.synthetic_case import write_case
from tests.test_crash import wait_until
from tests.test_pipeline import RecordingClient
from tests.test_store import count, reply
from tests.test_store_recovery import PAID_SETUP, age

SETUP = {"mode": "seven_models"} | PAID_SETUP


@pytest.fixture
def superuser(postgres_server: Engine) -> Iterator[Engine]:
    """An empty database that belongs to an administrator without superuser rights."""
    with _new_database(postgres_server) as name:
        with postgres_server.connect() as connection:
            connection.execute(
                text(
                    f"CREATE ROLE admin_{name} LOGIN CREATEROLE;"
                    f"ALTER DATABASE {name} OWNER TO admin_{name}"
                )
            )
        engine = connect(
            postgres_server.url.set(database=name).render_as_string(hide_password=False)
        )
        yield engine
        engine.dispose()


@pytest.fixture
def admin(superuser: Engine) -> Iterator[Engine]:
    engine = connect(
        superuser.url.set(username=f"admin_{superuser.url.database}").render_as_string(
            hide_password=False
        )
    )
    yield engine
    engine.dispose()


@pytest.fixture
def role(admin: Engine, monkeypatch) -> str:
    """Roles belong to the whole server, so each test uses its own."""
    name = f"app_{uuid4().hex[:12]}"
    monkeypatch.setattr(database_access, "APP_ROLE", name)
    return name


@pytest.fixture
def app_engine(admin: Engine, role: str) -> Iterator[Engine]:
    database_access.prepare(admin)
    password = database_access.set_app_password(admin)
    engine = connect(
        admin.url.set(username=role, password=password).render_as_string(hide_password=False)
    )
    yield engine
    engine.dispose()


@pytest.fixture
def site(app_engine: Engine, tmp_path) -> Iterator[TestClient]:
    manifest = write_case(tmp_path / "case")
    app = create_app(
        asset_dir=tmp_path / "case",
        manifest_path=manifest,
        database_url=url(app_engine),
        reconcile_seconds=0.2,
        model_factory=SampleModel,
    )
    with browser(app) as client:
        yield client


def finish(client: TestClient, behavior: str, **changes) -> dict:
    body = {
        "request_id": str(uuid4()),
        "mode": "seven_models",
        "assignments": DISTINCT,
        "behavior": behavior,
    } | changes
    answer = client.post("/api/trials", json=body)
    assert answer.status_code == 202, answer.text
    path = f"/api/trials/{answer.json()['trial_id']}"
    wait_until(lambda: client.get(path).json()["finished_at"] is not None, 30)
    return client.get(path).json()


# What the app can still do


def test_every_kind_of_trial_works_with_limited_rights(site, admin) -> None:
    store = TrialStore(admin)
    sign_in(site, store, store.add_reviewer("Reviewer"))
    trial = finish(site, "completed")
    assert trial["status"] == "completed"
    assert finish(site, "advocate_failed")["status"] == "failed"
    assert finish(site, "advocate_failed", recovery_allowed=True)["status"] == "completed_recovered"
    assert finish(site, "outcome_unknown")["status"] == "failed"
    path = f"/api/trials/{trial['id']}"
    for verdict in ("UNDECIDED", "JUSTIFIED"):
        saved = site.put(f"{path}/human-judgment", json={"verdict": verdict})
        assert saved.status_code == 200, saved.text
    assert site.get(f"{path}/case").status_code == 200
    assert len(site.get("/api/trials").json()["trials"]) == 4
    assert site.delete("/api/session").status_code == 204
    assert site.get("/api/storage").json() == {"status": "ready"}


def test_an_interrupted_trial_is_settled_with_limited_rights(
    superuser, admin, app_engine, case, tmp_path
) -> None:
    store = TrialStore(app_engine)
    reviewer = TrialStore(admin).add_reviewer("Reviewer")
    trial = store.start_trial(reviewer, case, "seven_models", DISTINCT, allowlist())
    store.advance_trial(trial, "running_advocates")
    attempt = uuid4()
    store.begin_attempt(trial, "jon_snow", attempt)
    age(TrialStore(superuser), 1000)
    with TestClient(create_app(database_url=url(app_engine), reconcile_seconds=0.1)):
        wait_until(lambda: store.get_trial(trial, reviewer).status == "failed")
    assert store.get_trial(trial, reviewer).error_category == "interrupted"
    with pytest.raises(TrialEnded, match="kept apart"):
        store.record_reply(attempt, reply("late"))
    assert count(store, "call_addenda") == 1


def test_paid_trials_run_only_within_the_administrators_budget(app_engine, admin, case) -> None:
    store = TrialStore(app_engine)
    reviewer = TrialStore(admin).add_reviewer("Reviewer")
    with pytest.raises(BudgetRefused):
        store.start_trial(reviewer, case, **SETUP)
    set_budget(admin, Decimal(0), 5, "Not approved")
    with pytest.raises(BudgetRefused):
        store.start_trial(reviewer, case, **SETUP)
    set_budget(admin, Decimal(3), 5, "Approved")
    trial = store.start_trial(reviewer, case, **SETUP)
    asyncio.run(run_stored_trial(store, trial, case, RecordingClient()))
    assert store.get_trial(trial, reviewer).status == "completed"
    assert read_budget(app_engine).committed_usd is not None


# What it can't do, even if it were taken over


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note)"
        " VALUES (100, 100, 'mine')",
        "INSERT INTO reviewers (id, label, role) VALUES (gen_random_uuid(), 'me', 'owner')",
        "UPDATE reviewers SET role = 'owner'",
        "UPDATE reviewers SET revoked_at = NULL",
        "INSERT INTO access_codes (id, reviewer_id, lookup, code_hash)"
        " SELECT gen_random_uuid(), id, 'AAAAAA', 'x' FROM reviewers",
        "UPDATE access_codes SET revoked_at = NULL",
        "UPDATE sessions SET expires_at = now() + interval '1 year'",
        "DELETE FROM reviewers",
        "DELETE FROM trials",
        "DELETE FROM human_judgments",
        "UPDATE snapshots SET content = NULL",
        "UPDATE call_addenda SET actual_cost_usd = 0",
        "TRUNCATE sessions",
        "ALTER TABLE inference_budgets DISABLE TRIGGER ALL",
        "ALTER TABLE trials DISABLE TRIGGER ALL",
        "SET session_replication_role = replica",
        "CREATE TABLE mine (id int)",
        "CREATE TEMP TABLE mine (id int)",
        "CREATE ROLE mine",
        "UPDATE alembic_version SET version_num = '0001'",
    ],
)
def test_the_app_cannot_change_rules_people_or_the_budget(app_engine, admin, statement) -> None:
    TrialStore(admin).add_reviewer("Reviewer")
    with pytest.raises(DBAPIError) as error, app_engine.begin() as connection:
        connection.execute(text(statement))
    assert error.value.orig.sqlstate == "42501"  # Insufficient privilege, not another mistake.


# Setting it up


def test_preparing_repeatedly_is_harmless_and_keeps_the_password(app_engine, admin) -> None:
    database_access.prepare(admin)
    app_engine.dispose()
    assert storage_status(app_engine) == "ready"


def test_rights_added_by_hand_are_taken_back(app_engine, admin, role) -> None:
    with admin.begin() as connection:
        connection.execute(text(f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {role}"))
    database_access.prepare(admin)
    with pytest.raises(DBAPIError), app_engine.begin() as connection:
        connection.execute(text("DELETE FROM human_judgments"))


def test_a_new_password_replaces_the_old_one_and_is_sent_only_as_a_hash(
    superuser, admin, role
) -> None:
    database_access.prepare(admin)
    sent = []
    event.listen(admin, "before_cursor_execute", lambda *call: sent.append(call[2]))

    def stored() -> str:
        with superuser.connect() as connection:
            query = text("SELECT rolpassword FROM pg_authid WHERE rolname = :role")
            return connection.execute(query, {"role": role}).scalar_one()

    first, before = database_access.set_app_password(admin), stored()
    second = database_access.set_app_password(admin)
    assert first != second and before != stored() and before.startswith("SCRAM-SHA-256$")
    assert any("ALTER ROLE" in statement for statement in sent)
    assert not any(password in statement for password in (first, second) for statement in sent)


def test_every_table_has_a_deliberate_rule(app_engine, admin) -> None:
    with admin.connect() as connection:
        names = connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        ).scalars()
        assert set(names) == set(database_access.RIGHTS)


def test_signing_in_works_with_a_code_from_the_administrator(site, admin) -> None:
    store = TrialStore(admin)
    code = ReviewerAccess(store).issue_code(store.add_reviewer("Professor"))
    assert site.post("/api/session", json={"code": code}).status_code == 200
    assert site.get("/api/session").json()["reviewer"]["label"] == "Professor"
