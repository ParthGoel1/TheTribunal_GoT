"""FR-15, FR-12, FR-18, FR-19, NFR-07; AC-15: the reviewer's own judgment, and the case it is about.

Real PostgreSQL, fake model.
"""

import hashlib
import json
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.case_assets import load_case
from app.database import _alembic_config, upgrade
from app.roles import ROLES
from app.snapshots import snapshot_case
from app.store import TrialStore
from tests.clients import browser, sign_in
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_pipeline import RecordingClient, provider_failure
from tests.test_schema import (
    ADVOCATES,
    ALL,
    IMMUTABLE,
    INVALID_TRANSITION,
    JUDGES,
    Records,
    rejected,
)
from tests.test_store import count
from tests.test_trial_api import Gate, Site, begin, error, finish

REASON = "He knew of no court left — “none” – and said so. <b>é</b>"


@pytest.fixture
def site(store: TrialStore, tmp_path) -> Site:
    return Site(store, tmp_path)


@pytest.fixture
def client(site: Site, store: TrialStore, reviewer: UUID) -> Iterator[TestClient]:
    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


@pytest.fixture
def completed(client: TestClient) -> str:
    trial = begin(client)
    assert finish(client, trial)["status"] == "completed"
    return trial


def judge(client: TestClient, trial: str, verdict: str = "UNDECIDED", **changes: Any) -> Any:
    return client.put(f"/api/trials/{trial}/human-judgment", json={"verdict": verdict} | changes)


def shown(client: TestClient, trial: str) -> Any:
    return client.get(f"/api/trials/{trial}").json()["human_judgment"]


def everything_else(store: TrialStore) -> dict[str, str]:
    """A fingerprint of every record that a judgment must not touch."""
    fingerprint = "md5(coalesce(string_agg(r::text, '|' ORDER BY r::text), ''))"
    tables = ("snapshots", "trials", "role_executions", "model_calls", "call_addenda")
    with store.engine.connect() as connection:
        return {
            table: connection.execute(text(f"SELECT {fingerprint} FROM {table} r")).scalar_one()
            for table in tables
        }


# Saving


@pytest.mark.parametrize("verdict", ["JUSTIFIED", "NOT JUSTIFIED", "UNDECIDED"])
def test_each_verdict_can_be_saved_against_the_judges(client, completed, verdict) -> None:
    assert shown(client, completed) is None, "nothing is preselected or saved by itself"
    answer = judge(client, completed, verdict, reasoning=REASON)
    assert answer.status_code == 200, answer.text
    saved = answer.json()
    assert (saved["verdict"], saved["reasoning"]) == (verdict, REASON)
    assert saved["created_at"] == saved["updated_at"]
    assert shown(client, completed) == saved


@pytest.mark.parametrize(
    "nothing", [{}, {"reasoning": None}, {"reasoning": ""}, {"reasoning": " \n"}]
)
def test_reasoning_is_optional(client, completed, nothing) -> None:
    assert judge(client, completed, **nothing).json()["reasoning"] is None


def test_a_skipped_judgment_is_not_an_undecided_one(client, completed) -> None:
    [entry] = client.get("/api/trials").json()["trials"]
    assert (entry["judged"], shown(client, completed)) == (False, None)
    judge(client, completed, "UNDECIDED")
    [entry] = client.get("/api/trials").json()["trials"]
    assert (entry["judged"], shown(client, completed)["verdict"]) == (True, "UNDECIDED")


@pytest.mark.parametrize(
    "wrong",
    [
        {"verdict": "MAYBE"},
        {"verdict": "justified"},
        {"verdict": None},
        {"verdict": "JUSTIFIED", "reasoning": "x" * 5001},
        {"verdict": "JUSTIFIED", "reasoning": "a\x00b"},
        {"verdict": "JUSTIFIED", "reasoning": 5},
        {"verdict": "JUSTIFIED", "reviewer_id": str(uuid4())},
        {"reasoning": "No verdict"},
    ],
)
def test_an_invalid_judgment_is_refused_and_changes_nothing(client, completed, wrong) -> None:
    before = judge(client, completed, "UNDECIDED", reasoning="First").json()
    answer = client.put(f"/api/trials/{completed}/human-judgment", json=wrong)
    assert error(answer) == (422, "request_invalid")
    assert "No verdict" not in answer.text
    assert shown(client, completed) == before


def test_a_lone_surrogate_is_refused(client, completed) -> None:
    answer = client.put(
        f"/api/trials/{completed}/human-judgment",
        content=rb'{"verdict": "JUSTIFIED", "reasoning": "\ud800"}',
        headers={"Content-Type": "application/json"},
    )
    assert error(answer) == (422, "request_invalid")


def test_the_longest_reasoning_fits(client, completed) -> None:
    longest = "é" * 5000
    assert judge(client, completed, reasoning=longest).json()["reasoning"] == longest


# Changing


def test_an_edit_replaces_the_judgment_and_keeps_its_first_date(client, store, completed) -> None:
    first = judge(client, completed, "JUSTIFIED", reasoning="First").json()
    second = judge(client, completed, "NOT JUSTIFIED").json()
    assert (second["verdict"], second["reasoning"]) == ("NOT JUSTIFIED", None)
    assert second["created_at"] == first["created_at"]
    assert second["updated_at"] > first["updated_at"]
    assert shown(client, completed) == second
    assert count(store, "human_judgments") == 1


def test_repeating_a_save_whose_answer_was_lost_changes_nothing(client, completed) -> None:
    first = judge(client, completed, "JUSTIFIED", reasoning="Same").json()
    assert judge(client, completed, "JUSTIFIED", reasoning="Same").json() == first


# Who may


def test_other_reviewers_can_neither_read_nor_write_it(client, store, completed) -> None:
    mine = judge(client, completed, "JUSTIFIED", reasoning=REASON).json()
    stranger = browser(client.app)
    stranger.portal = client.portal
    sign_in(stranger, store, store.add_reviewer("Second reviewer"))
    missing = judge(stranger, str(uuid4()))
    for answer in (judge(stranger, completed), judge(stranger, "1 OR 1=1"), missing):
        assert error(answer) == (404, "trial_not_found")
        assert answer.json() == missing.json()
    assert error(stranger.get(f"/api/trials/{completed}")) == (404, "trial_not_found")
    assert error(stranger.get(f"/api/trials/{completed}/case")) == (404, "trial_not_found")
    assert shown(client, completed) == mine


def test_the_owner_role_gives_no_access_to_someone_elses_judgment(client, store, completed) -> None:
    owner = browser(client.app)
    owner.portal = client.portal
    sign_in(owner, store, store.add_reviewer("Project owner", "owner"))
    assert error(judge(owner, completed)) == (404, "trial_not_found")


def test_visitors_and_other_websites_can_not_save(client, store, completed) -> None:
    elsewhere = {"Origin": "https://elsewhere.example"}
    path = f"/api/trials/{completed}/human-judgment"
    crossed = client.put(path, json={"verdict": "JUSTIFIED"}, headers=elsewhere)
    assert error(crossed) == (403, "cross_site_request")
    client.cookies.clear()
    assert error(judge(client, completed)) == (401, "sign_in_required")
    assert count(store, "human_judgments") == 0


# Which trials


def test_an_unfinished_trial_can_not_be_judged(client, site, store) -> None:
    site.model = Gate()
    trial = begin(client)
    assert error(judge(client, trial)) == (409, "trial_not_completed")
    site.model.opened.set()
    finish(client, trial)
    assert judge(client, trial).status_code == 200


@pytest.mark.parametrize("role", ["jon_snow", "judge_c"])
def test_a_failed_trial_can_not_be_judged(client, site, store, role) -> None:
    site.model = RecordingClient(**{role: provider_failure})
    trial = begin(client)
    assert finish(client, trial)["status"] == "failed"
    assert error(judge(client, trial)) == (409, "trial_not_completed")
    assert count(store, "human_judgments") == 0


def test_a_recovered_trial_can_be_judged_and_stays_recovered(client, site, completed) -> None:
    site.model = RecordingClient(grey_worm=provider_failure)
    trial = begin(client, recovery_allowed=True)
    assert finish(client, trial)["status"] == "completed_recovered"
    judge(client, trial, "JUSTIFIED")
    result = client.get(f"/api/trials/{trial}").json()
    assert (result["status"], result["human_judgment"]["verdict"]) == (
        "completed_recovered",
        "JUSTIFIED",
    )
    assert result["roles"][3]["recovered_from"]["trial_id"] == completed
    assert shown(client, completed) is None, "the source trial has a judgment of its own"


# Apart from the AI


def test_judging_and_reading_ask_no_model_and_change_no_result(
    client, site, store, completed
) -> None:
    before, calls = everything_else(store), len(site.model.requests)
    result = client.get(f"/api/trials/{completed}").json()
    judge(client, completed, "JUSTIFIED", reasoning=REASON)
    judge(client, completed, "UNDECIDED")
    client.get(f"/api/trials/{completed}/case")
    after = client.get(f"/api/trials/{completed}").json()
    assert after.pop("human_judgment")["verdict"] == "UNDECIDED"
    assert result.pop("human_judgment") is None
    assert after == result
    assert everything_else(store) == before
    assert len(site.model.requests) == calls == 7


def test_a_judgment_never_reaches_a_prompt_or_a_public_page(client, site, completed) -> None:
    judge(client, completed, "NOT JUSTIFIED", reasoning="MARKER-7731")
    finish(client, begin(client))
    assert len(site.model.requests) == 14
    assert "MARKER-7731" not in repr(site.model.requests)
    assert "MARKER-7731" not in client.get("/api/trials").text
    visitor = browser(client.app)
    assignments = {role.id: "synthetic/model-1" for role in ROLES}
    sample = visitor.post(
        "/api/sample-trials", json={"mode": "single_model", "assignments": assignments}
    )
    assert sample.status_code == 200
    assert "judgment" not in sample.json()["trial"] and "MARKER-7731" not in sample.text


def test_it_survives_a_new_session_and_a_restart(site, store, reviewer) -> None:
    with site.running() as client:
        code = sign_in(client, store, reviewer)
        trial = begin(client)
        finish(client, trial)
        saved = judge(client, trial, "JUSTIFIED", reasoning=REASON).json()
    with site.running() as client:
        assert client.post("/api/session", json={"code": code}).status_code == 200
        assert shown(client, trial) == saved


def test_an_outdated_database_saves_no_judgment(client, store, completed) -> None:
    with store.engine.begin() as connection:
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '0007'")
    assert error(judge(client, completed)) == (503, "storage_unavailable")
    assert client.get(f"/api/trials/{completed}").status_code == 200, "replay still works"
    assert count(store, "human_judgments") == 0


# The case of a historical trial


def test_a_trial_shows_its_own_case_after_the_installed_case_changed(
    site, store, reviewer, tmp_path
) -> None:
    with site.running() as client:
        code = sign_in(client, store, reviewer)
        trial = begin(client)
        finish(client, trial)
        original = client.get("/api/case").json()
        del original["background"]  # For readers only, never in the case of a trial (DEC-89).
        assert client.get(f"/api/trials/{trial}/case").json() == original
    changed = synthetic_assets()
    changed["charge_sheet"]["title"] = "The stolen lamp"
    changed["charge_sheet"]["sections"][0]["rows"][1][1] = "Was the lamp stolen?"
    with site.running(
        asset_dir=tmp_path / "new", manifest_path=write_case(tmp_path / "new", changed)
    ) as client:
        client.post("/api/session", json={"code": code})
        assert client.get("/api/case").json()["question"] == "Was the lamp stolen?"
        assert client.get(f"/api/trials/{trial}/case").json() == original
        result = client.get(f"/api/trials/{trial}").json()
        assert (result["case_title"], result["question"]) == (
            "The missing kettle",
            "Was the kettle moved?",
        )
        [entry] = client.get("/api/trials").json()["trials"]
        assert entry["case_title"] == "The missing kettle"


def test_a_trials_case_needs_no_installed_files_and_holds_no_prompts(site, store, reviewer) -> None:
    with site.running() as client:
        code = sign_in(client, store, reviewer)
        trial = begin(client)
        finish(client, trial)
    case = load_case(site.assets, site.manifest)
    with site.running(asset_dir=None) as client:
        client.post("/api/session", json={"code": code})
        answer = client.get(f"/api/trials/{trial}/case")
    assert answer.status_code == 200
    assert answer.json()["snapshot_hash"] == snapshot_case(case).content_hash
    assert set(answer.json()) == {
        "case_id",
        "snapshot_hash",
        "question",
        "charge_sheet",
        "profiles",
    }


def test_history_names_the_models_of_each_trial(client, completed) -> None:
    models = {role.id: "synthetic/model-2" for role in ROLES}
    finish(client, begin(client, mode="single_model", assignments=models))
    one, seven = client.get("/api/trials").json()["trials"]
    assert one["models"] == ["synthetic/model-2"]
    assert len(set(seven["models"])) == 7


# What PostgreSQL refuses by itself

INSERT = (
    "INSERT INTO human_judgments (trial_id, reviewer_id, verdict, reasoning)"
    " VALUES (:t, :r, :v, :why)"
)


@pytest.fixture
def records(database: Engine) -> Records:
    return Records(database)


def complete(records: Records, trial: UUID) -> None:
    records.advance(trial, "running_advocates")
    records.succeed(trial, *ADVOCATES)
    records.advance(trial, "running_judges")
    records.succeed(trial, *JUDGES)
    records.advance(trial, "completed")


def test_postgresql_accepts_judgments_only_on_completed_trials(records: Records) -> None:
    owner = records.reviewer()
    trial = records.trial_with_roles(reviewer=owner)
    with rejected(INVALID_TRANSITION):
        records.run(INSERT, t=trial, r=owner, v="JUSTIFIED", why=None)
    records.advance(trial, "failed")
    with rejected(INVALID_TRANSITION):
        records.run(INSERT, t=trial, r=owner, v="JUSTIFIED", why=None)


def test_postgresql_keeps_a_judgment_with_its_trial_owner_and_first_date(records: Records) -> None:
    owner = records.reviewer()
    trial = records.trial_with_roles(reviewer=owner)
    complete(records, trial)
    with rejected("reasoning_says_something"):
        records.run(INSERT, t=trial, r=owner, v="JUSTIFIED", why="  ")
    records.run(INSERT, t=trial, r=owner, v="JUSTIFIED", why="Because")
    other = records.trial_with_roles(reviewer=owner)
    complete(records, other)
    for change in (f"trial_id = '{other}'", "created_at = created_at - interval '1 day'"):
        with rejected(IMMUTABLE):
            records.run(f"UPDATE human_judgments SET {change}")
    records.run("UPDATE human_judgments SET verdict = 'UNDECIDED', updated_at = now()")


def test_the_migration_preserves_every_earlier_record(empty_database: Engine) -> None:
    config = _alembic_config()
    config.attributes["engine"] = empty_database
    command.upgrade(config, "0007")
    records = Records(empty_database)
    owner = records.reviewer()
    configuration = json.dumps(
        {"allowlist_version": "synthetic-1", "assignments": dict.fromkeys(ALL, "synthetic/model-1")}
    )
    trial = records.trial_with_roles(reviewer=owner, model_configuration=configuration)
    complete(records, trial)
    records.run(INSERT, t=trial, r=owner, v="NOT JUSTIFIED", why="Earlier")
    # A later migration may add columns, but every value that was there must stay.
    tables = records.run(
        "SELECT c.table_name, string_agg(quote_ident(c.column_name), ', '"
        " ORDER BY ordinal_position) FROM information_schema.columns c"
        " JOIN pg_tables t ON t.tablename = c.table_name"
        " AND t.schemaname = c.table_schema WHERE c.table_schema = 'public'"
        " AND c.table_name <> 'alembic_version' GROUP BY 1 ORDER BY 1"
    )
    assert {"trials", "role_executions", "model_calls", "snapshots"} <= {row[0] for row in tables}

    def content() -> str:
        rows = [
            sorted(map(repr, records.run(f"SELECT {columns} FROM {name}")))
            for name, columns in tables
        ]
        return hashlib.sha256(repr(rows).encode()).hexdigest()

    before = content()
    upgrade(empty_database)
    assert content() == before
