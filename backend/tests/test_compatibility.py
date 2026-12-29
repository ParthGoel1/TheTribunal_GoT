"""FR-08, FR-13, FR-14, FR-18; AC-13, AC-14, AC-22, AC-23: old trials after a new schedule.

How calls are scheduled doesn't change what the participants are asked. Everything else that a
snapshot holds does.
"""

# ruff: noqa: F811

import asyncio
import hashlib
import json
from contextlib import nullcontext

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import storage_status, upgrade
from app.execution import run_stored_trial
from app.journal import CallDetails
from app.model_config import Allowlist
from app.pipeline import ModelError, Settings
from app.snapshots import (
    SCHEDULING,
    Snapshot,
    snapshot_case,
    snapshot_trial,
    snapshot_versions,
    snapshots_agree,
)
from tests.models import paid_model
from tests.test_live import PAID
from tests.test_pipeline import RecordingClient, provider_failure, refusal
from tests.test_reruns import (  # noqa: F401
    client,
    finish,
    live,
    obstacles,
    original,
    plan,
    rerun,
    site,
)
from tests.test_scheduling import paid_v1
from tests.test_store import count
from tests.test_store_recovery import PAID_SETUP, complete, fail, role_of
from tests.test_store_recovery import begin as begin_attempt
from tests.test_trial_api import begin

OLD = {
    "concurrency": 2,
    "retry_delay_seconds": 1.0,
    "rate_limit_delay_seconds": 15.0,
    "max_retry_after_seconds": 45.0,
    "deadline_seconds": 500.0,
}
ASKED = {"temperature": 0.2, "max_output_tokens": 1500, "timeout_seconds": 60.0}


def test_every_setting_is_known_to_matter_or_not() -> None:
    """A new setting must be sorted into one of the two groups by a person."""
    assert set(OLD) == set(SCHEDULING)
    assert set(OLD) | set(ASKED) == set(Settings.model_fields)


@pytest.mark.parametrize("name", OLD)
def test_a_schedule_is_no_difference_in_the_experiment(case, name) -> None:
    before = snapshot_trial(case, Settings(**{name: OLD[name]}))
    now = snapshot_trial(case, Settings())
    assert before != now, "the complete setup stays on record"
    assert snapshots_agree(before, now)
    assert snapshot_versions(before) == snapshot_versions(now)


@pytest.mark.parametrize("name", ASKED)
def test_a_generation_setting_is_a_difference(case, name) -> None:
    before = snapshot_trial(case, Settings(**{name: ASKED[name]}))
    now = snapshot_trial(case, Settings())
    assert not snapshots_agree(before, now)
    assert snapshot_versions(before).settings != snapshot_versions(now).settings


def test_an_unknown_part_of_a_snapshot_is_a_difference(case) -> None:
    now = snapshot_trial(case, Settings())
    changed = json.loads(now.content) | {"format": 3}
    content = json.dumps(changed).encode()
    assert not snapshots_agree(Snapshot(hashlib.sha256(content).hexdigest(), content), now)
    assert not snapshots_agree(snapshot_case(case), now)


@pytest.mark.parametrize("name", [*OLD, *ASKED])
def test_postgresql_agrees_about_every_setting(store, reviewer, start, name) -> None:
    """Recovery is decided twice, in the app and by PostgreSQL itself."""
    changed = (OLD | ASKED)[name]
    earlier = start(reviewer, settings=Settings(**{name: changed}))
    complete(store, earlier)
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    found = store.recover_argument(trial, "jon_snow")
    assert (found is not None) == (name in OLD)
    if found:
        assert role_of(store, trial, reviewer).recovered_from.trial_id == earlier


def test_plain_sql_cannot_reuse_an_argument_of_another_experiment(store, reviewer, start) -> None:
    earlier = start(reviewer, settings=Settings(temperature=0.1))
    complete(store, earlier)
    trial = start(reviewer, recovery_allowed=True)
    store.advance_trial(trial, "running_advocates")
    fail(store, trial)
    with pytest.raises(Exception, match="does not match"), store.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE role_executions SET status = 'recovered', error_category = NULL,"
                " output = source.output, recovered_from_attempt_id = source.accepted_attempt_id"
                " FROM (SELECT output, accepted_attempt_id FROM role_executions"
                "  WHERE trial_id = :earlier AND role_id = 'jon_snow') source"
                " WHERE trial_id = :trial AND role_id = 'jon_snow'"
            ),
            {"earlier": earlier, "trial": trial},
        )


CHANGES = {
    "nothing": ({}, True),
    "price": ({"pricing": {"input_usd_per_million": "0.1", "output_usd_per_million": "0.2",
                           "verified_on": "2026-12-29"}}, True),
    "turns": ({"max_concurrent_calls": 1}, True),
    "provider": ({"provider": {"slug": "other", "name": "Other"}}, False),
    "output limit": ({"output_limit": 3000}, False),
    "really another model": ({"underlying_model": "paid/other"}, False),
}  # fmt: skip


@pytest.mark.parametrize(("changes", "reused"), CHANGES.values(), ids=CHANGES)
def test_an_argument_is_reused_only_if_its_model_was_asked_the_same_way(
    store, reviewer, start, case, budget, changes, reused
) -> None:
    complete_paid = start(reviewer, **PAID_SETUP)
    assert asyncio.run(run_stored_trial(store, complete_paid, case, RecordingClient())) == (
        "completed"
    )
    models = tuple(
        paid_model(model.id, **(changes if model.id == "paid/jon_snow" else {}))
        for model in PAID_SETUP["allowlist"].models
    )
    listed = Allowlist(version="later", synthetic=False, models=models)
    trial = start(reviewer, **PAID_SETUP | {"allowlist": listed}, recovery_allowed=True)
    client = RecordingClient(jon_snow=refusal)
    status = asyncio.run(run_stored_trial(store, trial, case, client))
    assert status == ("completed_recovered" if reused else "failed")


# On the site


@pytest.fixture
def new_schedule(monkeypatch) -> None:
    field = Settings.model_fields["rate_limit_delay_seconds"]
    monkeypatch.setattr(field, "default", 45.0)
    Settings.model_rebuild(force=True)
    yield
    monkeypatch.undo()
    Settings.model_rebuild(force=True)


def test_an_old_trial_can_be_rerun_with_the_new_schedule(
    client,
    original,
    store,
    new_schedule,
) -> None:
    before = client.get(f"/api/trials/{original}").json()
    found = plan(client, original)
    assert (found["obstacles"], found["schedule_changed"]) == ([], True)
    again = finish(client, rerun(client, original).json()["trial_id"])
    assert again["status"] == "completed"
    assert again["versions"] == before["versions"]
    assert again["snapshot_hash"] != before["snapshot_hash"], "each keeps its own complete record"
    assert again["schedule"]["busy_wait_seconds"] == 45
    assert before["schedule"]["busy_wait_seconds"] == 30
    assert client.get(f"/api/trials/{original}").json() == before
    assert count(store, "trials") == 2


def test_an_unchanged_schedule_is_not_mentioned(client, original) -> None:
    assert plan(client, original)["schedule_changed"] is False


def test_an_old_argument_can_be_reused_on_the_new_schedule(
    client,
    original,
    site,
    new_schedule,
) -> None:
    site.model = RecordingClient(grey_worm=provider_failure)
    result = finish(client, begin(client, recovery_allowed=True))
    assert result["status"] == "completed_recovered"


def test_a_new_limit_for_a_model_is_disclosed_and_no_obstacle(live) -> None:
    models = (paid_model("paid/jon_snow", max_concurrent_calls=1), *PAID.models[1:])
    with live.reopen(*models) as client:
        client.post("/api/session", json={"code": live.code})
        found = plan(client, live.trial)
        assert (found["obstacles"], found["schedule_changed"]) == ([], True)
        again = finish(client, rerun(client, live.trial).json()["trial_id"])
        old = client.get(f"/api/trials/{live.trial}").json()
        exported = client.get(f"/api/trials/{again['id']}/protocol").json()
    assert again["schedule"]["parallel_calls_by_model"] == {"paid/jon_snow": 1}
    assert old["schedule"]["parallel_calls_by_model"] == {}
    assert exported["schedule"] == again["schedule"]


@pytest.mark.parametrize(
    ("category", "reason", "allowed"),
    [
        ("rate_limited", "provider", True),
        ("rate_limited", "text of the provider", False),
        ("model_error", "provider", False),
    ],
)
def test_only_known_reasons_of_rate_limits_can_be_stored(
    store, reviewer, start, category, reason, allowed
) -> None:
    trial = start(reviewer)
    store.advance_trial(trial, "running_advocates")
    attempt = begin_attempt(store, trial)
    change = text(
        "UPDATE model_calls SET status = 'failed', error_category = :category,"
        " rate_limit_reason = :reason, finished_at = now() WHERE id = :id"
    )
    values = {"category": category, "reason": reason, "id": attempt}
    refusal = nullcontext() if allowed else pytest.raises(IntegrityError, match="reason")
    with refusal, store.engine.begin() as connection:
        connection.execute(change, values)


def test_the_reason_reaches_the_reviewer(client, site) -> None:
    async def busy() -> str:
        details = CallDetails(http_status=429, rate_limit_reason="provider")
        raise ModelError(category="rate_limited", retry_after=0, details=details)

    site.model = RecordingClient(jon_snow=[busy, None])
    first, second = finish(client, begin(client))["roles"][0]["attempts"]
    assert (first["rate_limit_reason"], second["rate_limit_reason"]) == ("provider", None)


# Going back to the app of Turn 11 (rehearsed on 29 December 2026 with a copy of the hosted data)


def test_the_earlier_app_can_read_the_models_of_a_new_trial(store, reviewer, start, budget) -> None:
    """It refuses fields that it doesn't know, and then couldn't show the reviewer's history."""
    trial = start(reviewer, **paid_v1())
    with store.engine.connect() as connection:
        saved = connection.execute(
            text("SELECT model_configuration FROM trials WHERE id = :id"), {"id": trial}
        ).scalar_one()
    assert all("max_concurrent_calls" not in entry for entry in saved["models"].values())
    assert store.trial_plan(trial).limits == {"paid/one": 1}
    assert store.get_trial(trial, reviewer).model_limits == {"paid/one": 1}


def test_the_newest_migration_can_be_repeated(store, reviewer, start) -> None:
    complete(store, start(reviewer))
    before = store.get_trial(store.comparable_trials(reviewer, simulated=True)[0], reviewer)
    with store.engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = '0008'"))
    assert storage_status(store.engine) == "needs_migration"
    upgrade(store.engine)
    assert storage_status(store.engine) == "ready"
    assert store.get_trial(before.id, reviewer) == before
