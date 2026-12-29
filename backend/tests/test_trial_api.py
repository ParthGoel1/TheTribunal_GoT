"""FR-04, FR-08, FR-10 to FR-12, FR-19, NFR-01 to NFR-04; AC-05, AC-10 to AC-12, AC-17, AC-23.

Trials started, watched and replayed over HTTP. Real PostgreSQL, fake model.
"""

import asyncio
import json
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app import main, prompts
from app.budget import set_budget
from app.main import create_app
from app.pipeline import ModelRequest, Reply
from app.store import TrialStore
from tests.clients import browser, sign_in, url
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_crash import wait_until
from tests.test_pipeline import (
    ALL,
    DISTINCT,
    SAME,
    RecordingClient,
    lost_connection,
    provider_failure,
)
from tests.test_store import count, reply
from tests.test_store_recovery import PAID_SETUP, age

FINISHED = {"completed", "completed_recovered", "failed"}


class Gate(RecordingClient):
    """A fake model that waits until the test lets it answer."""

    def __init__(self, **replies: Any) -> None:
        super().__init__(**replies)
        self.opened = threading.Event()

    async def complete(self, request: ModelRequest) -> Reply:
        while not self.opened.is_set():
            await asyncio.sleep(0.005)
        return await super().complete(request)


class Site:
    """One running app, its database, and the fake model its trials use."""

    def __init__(self, store: TrialStore, directory: Path) -> None:
        self.store = store
        self.model = RecordingClient()
        self.behaviors: list[str] = []
        self.assets = directory / "private"
        self.manifest = write_case(self.assets)

    def _model(self, behavior: str) -> RecordingClient:
        self.behaviors.append(behavior)
        return self.model

    @contextmanager
    def running(self, **options: Any) -> Iterator[TestClient]:
        settings = {
            "asset_dir": self.assets,
            "manifest_path": self.manifest,
            "database_url": url(self.store.engine),
            "model_factory": self._model,
        }
        with browser(create_app(**(settings | options))) as client:
            yield client


@pytest.fixture
def site(store: TrialStore, tmp_path: Path) -> Site:
    return Site(store, tmp_path)


@pytest.fixture
def client(site: Site, store: TrialStore, reviewer: UUID) -> Iterator[TestClient]:
    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


def body(**changes: Any) -> dict[str, Any]:
    start = {"mode": "seven_models", "assignments": DISTINCT, "request_id": str(uuid4())}
    return start | changes


def begin(client: TestClient, **changes: Any) -> str:
    response = client.post("/api/trials", json=body(**changes))
    assert response.status_code == 202, response.text
    return response.json()["trial_id"]


def finish(client: TestClient, trial: str) -> dict[str, Any]:
    wait_until(lambda: client.get(f"/api/trials/{trial}").json()["status"] in FINISHED)
    return client.get(f"/api/trials/{trial}").json()


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


# Starting, watching and finishing


@pytest.mark.parametrize(
    ("mode", "assignments"), [("single_model", SAME), ("seven_models", DISTINCT)]
)
def test_trial_runs_to_completion_in_both_versions(client, site, store, mode, assignments) -> None:
    response = client.post("/api/trials", json=body(mode=mode, assignments=assignments))
    assert response.status_code == 202
    trial = response.json()["trial_id"]
    assert response.headers["location"] == f"/api/trials/{trial}"
    result = finish(client, trial)
    assert (result["id"], result["mode"], result["status"]) == (trial, mode, "completed")
    assert result["simulated"] is True
    assert {role["role_id"]: role["model"] for role in result["roles"]} == assignments
    assert [role["status"] for role in result["roles"]] == ["succeeded"] * 7
    assert [role["output"]["verdict"] for role in result["roles"][4:]] == [
        "JUSTIFIED",
        "NOT JUSTIFIED",
        "JUSTIFIED",
    ]
    assert result["duration_ms"] >= 0 and result["finished_at"]
    assert len(site.model.requests) == count(store, "model_calls") == 7


def test_start_answers_before_the_models_do_and_progress_is_visible(client, site) -> None:
    site.model = Gate()
    trial = begin(client)
    wait_until(lambda: client.get(f"/api/trials/{trial}").json()["status"] == "running_advocates")
    wait_until(
        lambda: (
            [r["status"] for r in client.get(f"/api/trials/{trial}").json()["roles"]]
            == ["running"] * 4 + ["pending"] * 3
        )
    )
    progress = client.get(f"/api/trials/{trial}").json()
    assert progress["duration_ms"] is not None, "time so far"
    assert progress["finished_at"] is None
    assert progress["roles"][0]["attempts"][0]["status"] == "pending"
    site.model.opened.set()
    assert finish(client, trial)["status"] == "completed"


def test_trial_finishes_although_nobody_is_watching(client, site, store, reviewer) -> None:
    """The browser is closed right after the start: no further request is made."""
    site.model = Gate()
    trial = begin(client)
    client.cookies.clear()
    site.model.opened.set()
    wait_until(lambda: store.get_trial(UUID(trial), reviewer).status == "completed")


def test_retries_and_unknown_outcomes_are_reported(client, site) -> None:
    site.model = RecordingClient(jon_snow=lost_connection, grey_worm=[lambda: _text("{}"), None])
    result = finish(client, begin(client))
    assert (result["status"], result["error_category"]) == ("failed", "role_failed")
    jon, grey = result["roles"][0], result["roles"][3]
    assert (jon["status"], jon["attempts"][0]["error"]["category"]) == (
        "uncertain",
        "outcome_unknown",
    )
    assert [attempt["status"] for attempt in grey["attempts"]] == ["failed", "succeeded"]
    assert grey["attempts"][0]["error"]["category"] == "invalid_output"
    assert grey["attempts"][0]["error"]["issues"]
    assert [role["status"] for role in result["roles"][4:]] == ["pending"] * 3


async def _text(text: str) -> str:
    return text


def test_earlier_argument_is_reused_only_when_chosen(client, site) -> None:
    source = begin(client)
    finish(client, source)
    site.model = RecordingClient(grey_worm=provider_failure)
    refused = finish(client, begin(client))
    assert refused["status"] == "failed"
    assert refused["recovery_allowed"] is False

    result = finish(client, begin(client, recovery_allowed=True))
    assert (result["status"], result["recovery_allowed"]) == ("completed_recovered", True)
    role = result["roles"][3]
    assert (role["status"], role["recovered_from"]["trial_id"]) == ("recovered", source)
    assert role["recovered_from"]["model"] == DISTINCT["grey_worm"]


def test_simulated_trials_never_report_a_cost(client) -> None:
    trial = begin(client)
    assert finish(client, trial)["cost"] is None
    [listed] = client.get("/api/trials").json()["trials"]
    assert listed["cost"] is None and listed["simulated"] is True


@pytest.mark.parametrize(
    ("second_cost", "cost"),
    [
        (Decimal("0.02"), {"known_usd": "0.03000000", "complete": True}),
        (None, {"known_usd": "0.01000000", "complete": False}),
    ],
)
def test_real_costs_are_marked_incomplete_when_one_is_unknown(
    client, store, reviewer, start, budget, second_cost, cost
) -> None:
    trial = start(reviewer, **PAID_SETUP)
    store.advance_trial(trial, "running_advocates")
    for role, amount in (("jon_snow", Decimal("0.01")), ("grey_worm", second_cost)):
        attempt = uuid4()
        store.begin_attempt(trial, role, attempt, Decimal("0.001"), Decimal("0.002"))
        store.record_success(attempt, reply(role, actual_cost_usd=amount))
    [listed] = client.get("/api/trials").json()["trials"]
    record = store.get_trial(trial, reviewer)
    foreseen = {
        "estimated_usd": str(record.estimated_cost_usd),
        "maximum_usd": str(record.reserved_cost_usd),
    }
    shown = client.get(f"/api/trials/{trial}").json()["cost"]
    assert listed["cost"] == shown == cost | foreseen
    assert listed["simulated"] is False


def test_answers_hold_no_prompts_raw_replies_or_identities(client, site, reviewer) -> None:
    site.model = RecordingClient(judge_a=[lambda: _text("RAW REPLY"), None])
    trial = begin(client)
    finish(client, trial)
    for path in (f"/api/trials/{trial}", "/api/trials"):
        text = client.get(path).text
        for private in ("RAW REPLY", "Synthetic", str(reviewer), "First reviewer"):
            assert private not in text


def test_the_requested_behavior_reaches_the_fake_model(client, site) -> None:
    finish(client, begin(client, behavior="judge_failed"))
    assert site.behaviors == ["judge_failed"]
    assert client.post("/api/trials", json=body(behavior="in_progress")).status_code == 422


def test_built_in_fake_model_completes_a_trial(site, store, reviewer, monkeypatch) -> None:
    monkeypatch.setattr(main, "SIMULATED_SECONDS", 0.01)
    with site.running(model_factory=None) as client:
        sign_in(client, store, reviewer)
        result = finish(client, begin(client))
        assert result["status"] == "completed"
        assert result["roles"][0]["output"]["closing"].startswith("Sample ")


# Refusing to start


def test_second_start_leads_to_the_active_trial(client, site, store) -> None:
    site.model = Gate()
    active = begin(client)
    response = client.post("/api/trials", json=body())
    assert error(response) == (409, "active_trial")
    assert response.json()["detail"]["trial_id"] == active
    site.model.opened.set()
    finish(client, active)
    assert finish(client, begin(client))["status"] == "completed"
    assert len(site.model.requests) == 14


def test_simultaneous_starts_create_one_trial(client, site, store) -> None:
    site.model = Gate()
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda _: client.post("/api/trials", json=body()), range(6)))
    started = [answer for answer in answers if answer.status_code == 202]
    assert len(started) == 1
    trial = started[0].json()["trial_id"]
    others = [answer for answer in answers if answer.status_code != 202]
    assert {error(answer) for answer in others} == {(409, "active_trial")}
    assert {answer.json()["detail"]["trial_id"] for answer in others} == {trial}
    site.model.opened.set()
    finish(client, trial)
    assert count(store, "trials") == 1
    assert len(site.model.requests) == 7


def test_repeated_request_gets_the_same_trial_and_no_new_calls(client, site, store) -> None:
    """A browser may repeat a request whose answer was lost, even after the trial finished."""
    request = body()
    site.model = Gate()
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda _: client.post("/api/trials", json=request), range(4)))
    assert {answer.status_code for answer in answers} == {202}
    [trial] = {answer.json()["trial_id"] for answer in answers}
    site.model.opened.set()
    finish(client, trial)
    assert client.post("/api/trials", json=request).json()["trial_id"] == trial
    assert count(store, "trials") == 1
    assert len(site.model.requests) == 7


def test_invalid_setup_starts_nothing(client, site, store) -> None:
    response = client.post("/api/trials", json=body(assignments=SAME))
    assert error(response) == (422, "configuration_invalid")
    assert len(response.json()["detail"]["issues"]) == 7
    without_id = body()
    del without_id["request_id"]
    for wrong in (without_id, body(extra=1), body(recovery_allowed="perhaps")):
        assert error(client.post("/api/trials", json=wrong)) == (422, "request_invalid")
    assert count(store, "trials") == 0
    assert site.model.requests == []


@pytest.mark.parametrize(
    ("damage", "code"),
    [
        (lambda site: (site.assets / "grey_worm.json").unlink(), "case_assets_missing"),
        (
            lambda site: (site.assets / "grey_worm.json").write_text("{}"),
            "case_assets_invalid",
        ),
    ],
)
def test_no_trial_starts_without_the_approved_case(client, site, store, damage, code) -> None:
    damage(site)
    assert error(client.post("/api/trials", json=body())) == (503, code)
    assert count(store, "trials") == 0


def test_no_trial_starts_on_an_outdated_database(client, store) -> None:
    with store.engine.begin() as connection:
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '0002'")
    assert error(client.post("/api/trials", json=body())) == (503, "storage_unavailable")
    assert count(store, "trials") == 0


def test_real_models_need_live_inference(site, store, reviewer, tmp_path, monkeypatch) -> None:
    """Without it nothing can call them, and a fake model must never pretend to be one."""
    real = json.loads(main.MODEL_ALLOWLIST.read_text().replace("synthetic/", "provider/"))
    path = tmp_path / "models.json"
    path.write_text(json.dumps(real | {"synthetic": False}))
    monkeypatch.setattr(main, "MODEL_ALLOWLIST", path)
    assignments = {role: model.replace("synthetic/", "provider/") for role, model in SAME.items()}
    with site.running() as client:
        sign_in(client, store, reviewer)
        response = client.post(
            "/api/trials", json=body(mode="single_model", assignments=assignments)
        )
    assert error(response) == (503, "live_models_unavailable")
    assert count(store, "trials") == 0


# Ownership


@pytest.fixture
def stranger(client: TestClient, store: TrialStore) -> TestClient:
    other = browser(client.app)
    other.portal = client.portal  # One event loop for both, as in a real server.
    sign_in(other, store, store.add_reviewer("Second reviewer"))
    return other


def test_other_reviewers_trials_look_like_missing_ones(client, stranger, site) -> None:
    trial = begin(client)
    finish(client, trial)
    private = stranger.get(f"/api/trials/{trial}")
    missing = stranger.get(f"/api/trials/{uuid4()}")
    malformed = stranger.get("/api/trials/1%20OR%201=1")
    assert error(private) == error(missing) == error(malformed) == (404, "trial_not_found")
    assert private.json() == missing.json()
    assert stranger.get("/api/trials").json() == {"trials": [], "next": None}
    assert stranger.get("/api/trials", params={"before": trial}).json()["trials"] == []


def test_reviewers_run_trials_at_the_same_time_without_mixing(client, stranger, site) -> None:
    site.model = Gate()
    shared = str(uuid4())
    mine = begin(client, request_id=shared)
    theirs = begin(stranger, request_id=shared)
    assert mine != theirs, "a request id belongs to one reviewer"
    site.model.opened.set()
    finish(client, mine)
    finish(stranger, theirs)
    assert [trial["id"] for trial in client.get("/api/trials").json()["trials"]] == [mine]
    assert [trial["id"] for trial in stranger.get("/api/trials").json()["trials"]] == [theirs]


def test_no_request_can_choose_another_reviewer(client, reviewer) -> None:
    for extra in ({"reviewer_id": str(reviewer)}, {"reviewer": "x"}):
        assert client.post("/api/trials", json=body(**extra)).status_code == 422


# History and replay


def test_history_and_replay_survive_a_new_session_and_a_restart(site, store, reviewer) -> None:
    with site.running() as client:
        code = sign_in(client, store, reviewer)
        trial = begin(client)
        original = finish(client, trial)
        client.delete("/api/session")
        assert client.get(f"/api/trials/{trial}").status_code == 401
    calls = len(site.model.requests)
    with site.running() as client:
        assert client.post("/api/session", json={"code": code}).status_code == 200
        for _ in range(3):
            assert client.get(f"/api/trials/{trial}").json() == original
        assert [t["id"] for t in client.get("/api/trials").json()["trials"]] == [trial]
    assert len(site.model.requests) == calls == count(store, "model_calls")


def test_history_is_listed_newest_first_in_pages(client, site) -> None:
    trials = []
    for behavior in (None, provider_failure, None):
        site.model = RecordingClient(**({"judge_b": behavior} if behavior else {}))
        trials.insert(0, begin(client))
        finish(client, trials[0])
    first = client.get("/api/trials", params={"limit": 2}).json()
    assert [trial["id"] for trial in first["trials"]] == trials[:2]
    assert first["next"] == trials[1]
    assert [trial["status"] for trial in first["trials"]] == ["completed", "failed"]
    second = client.get("/api/trials", params={"limit": 2, "before": first["next"]}).json()
    assert [trial["id"] for trial in second["trials"]] == trials[2:]
    assert second["next"] is None
    entry = first["trials"][0]
    assert entry["mode"] == "seven_models" and entry["duration_ms"] >= 0
    assert entry["reused_arguments"] == 0


# Comparing. The browser reads two trials and compares them itself.


def test_the_parts_of_a_snapshot_show_what_differs_between_two_trials(
    client, site, monkeypatch
) -> None:
    def parts() -> dict[str, str]:
        return finish(client, begin(client))["versions"]

    first = parts()
    assert set(first) == {"case", "prompts", "output_format", "settings"}
    assert first == parts()
    assert first["case"] == client.get("/api/case").json()["snapshot_hash"]
    monkeypatch.setattr(prompts, "JUDGE_RULES", "Other rules")
    other = parts()
    assert [name for name in first if first[name] != other[name]] == ["prompts"]
    assets = synthetic_assets()
    assets["charge_sheet"]["sections"][1]["items"] = ["Another fact"]
    site.manifest.write_text(write_case(site.assets, assets).read_text())
    changed = parts()
    assert [name for name in other if other[name] != changed[name]] == ["case"]


def test_only_clean_experiments_are_offered_by_default(
    client, site, store, reviewer, start
) -> None:
    from tests.test_identity import paid_trial

    set_budget(store.engine, Decimal(100), 100, "Test")
    clean = begin(client)
    finish(client, clean)
    site.model = RecordingClient(grey_worm=provider_failure)
    recovered, failed = begin(client, recovery_allowed=True), None
    finish(client, recovered)
    failed = begin(client)
    finish(client, failed)
    live = str(paid_trial(store, reviewer, start))
    unnamed = str(paid_trial(store, reviewer, start, unnamed=("jon_snow",)))
    listed = client.get("/api/trials").json()["trials"]
    offered = {trial["id"]: trial["clean_experiment"] for trial in listed}
    assert offered == {clean: True, live: True, recovered: False, failed: False, unnamed: False}


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=x", "before=x"])
def test_history_rejects_strange_pages(client, query) -> None:
    assert error(client.get(f"/api/trials?{query}")) == (422, "request_invalid")


# Interruptions


def test_storage_failure_is_reported_and_the_trial_is_settled_later(
    site, store, reviewer, monkeypatch
) -> None:
    from app import worker

    monkeypatch.setattr(worker, "SAVE_DELAYS", (0,))
    site.model = Gate()
    with site.running(reconcile_seconds=0.1) as client:
        sign_in(client, store, reviewer)
        trial = begin(client)
        wait_until(lambda: count(store, "model_calls") == 4)
        with store.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE model_calls RENAME TO gone")
        assert error(client.get(f"/api/trials/{trial}")) == (503, "storage_unavailable")
        site.model.opened.set()
        wait_until(lambda: len(site.model.requests) == 4)
        wait_until(lambda: not client.app.state.runner.active)
        with store.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE gone RENAME TO model_calls")
        result = finish(client, trial)
    assert (result["status"], result["error_category"]) == ("failed", "storage_failed")
    assert [role["status"] for role in result["roles"][:4]] == ["uncertain"] * 4
    assert result["duration_ms"] is None
    assert len(site.model.requests) == 4, "the judges were never asked"


def test_stopping_the_app_ends_a_trial_honestly(site, store, reviewer) -> None:
    site.model = Gate()
    with site.running(shutdown_seconds=0.1) as client:
        code = sign_in(client, store, reviewer)
        trial = begin(client)
        wait_until(lambda: count(store, "model_calls") == 4)
    site.model.opened.set()
    with site.running(reconcile_seconds=0.1) as client:
        client.post("/api/session", json={"code": code})
        threading.Event().wait(0.5)
        running = client.get(f"/api/trials/{trial}").json()
        assert running["status"] == "running_advocates", "its calls may still be answered"
        age(store, 1000)
        result = finish(client, trial)
        assert result["error_category"] == "interrupted"
        assert finish(client, begin(client))["status"] == "completed"


def test_stopping_the_app_lets_a_short_trial_finish(site, store, reviewer) -> None:
    site.model = Gate()
    with site.running() as client:
        sign_in(client, store, reviewer)
        trial = begin(client)
        site.model.opened.set()
    assert store.get_trial(UUID(trial), reviewer).status == "completed"


def test_reconciliation_leaves_a_healthy_trial_alone(site, store, reviewer) -> None:
    site.model = Gate()
    with site.running(reconcile_seconds=0.01) as client:
        sign_in(client, store, reviewer)
        trial = begin(client)
        wait_until(lambda: count(store, "model_calls") == 4)
        threading.Event().wait(0.5)
        assert client.get(f"/api/trials/{trial}").json()["status"] == "running_advocates"
        site.model.opened.set()
        assert finish(client, trial)["status"] == "completed"
    assert sorted(site.model.called()) == sorted(ALL)
