"""FR-13, FR-12, FR-18, FR-19, NFR-03; AC-12, AC-13, AC-17, AC-22: running the same setup again.

Real PostgreSQL; the models are fake or an in-memory stand-in for the provider.
"""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from app import prompts
from app.budget import set_budget
from app.live import LiveInference
from tests.clients import browser, sign_in
from tests.models import paid_model
from tests.synthetic_case import synthetic_assets, write_case
from tests.test_human_judgment import everything_else, judge
from tests.test_live import OWN, PAID, LiveSite, ask
from tests.test_pipeline import DISTINCT, SAME, RecordingClient, provider_failure
from tests.test_store import count
from tests.test_trial_api import Gate, Site, begin, error, finish

D = Decimal


@pytest.fixture
def site(store, tmp_path) -> Site:
    return Site(store, tmp_path)


@pytest.fixture
def client(site, store, reviewer) -> Any:
    with site.running() as client:
        sign_in(client, store, reviewer)
        yield client


@pytest.fixture
def original(client) -> str:
    trial = begin(client)
    assert finish(client, trial)["status"] == "completed"
    return trial


def plan(client: Any, trial: object) -> dict[str, Any]:
    response = client.get(f"/api/trials/{trial}/rerun")
    assert response.status_code == 200, response.text
    return response.json()


def rerun(client: Any, trial: object, **changes: Any) -> Any:
    request = {"request_id": str(uuid4()), "confirmed": True} | changes
    return client.post(f"/api/trials/{trial}/rerun", json=request)


def obstacles(client: Any, trial: object) -> list[str]:
    """What the plan says, after checking that a start is refused for the same reasons."""
    found = plan(client, trial)
    refused = rerun(client, trial)
    assert error(refused) == (409, "rerun_incompatible")
    assert refused.json()["detail"]["obstacles"] == found["obstacles"]
    assert found["estimate"] is None
    assert all(obstacle["message"] for obstacle in found["obstacles"])
    return [obstacle["code"] for obstacle in found["obstacles"]]


@pytest.mark.parametrize(
    ("mode", "assignments"), [("single_model", SAME), ("seven_models", DISTINCT)]
)
def test_a_rerun_is_a_new_trial_with_the_same_setup(client, site, store, mode, assignments) -> None:
    trial = begin(client, mode=mode, assignments=assignments)
    before = finish(client, trial)
    judge(client, trial, "JUSTIFIED", reasoning="My view")
    before = client.get(f"/api/trials/{trial}").json()
    found = plan(client, trial)
    assert (found["mode"], found["assignments"]) == (mode, assignments)
    assert found["obstacles"] == []
    assert D(found["estimate"]["estimated_usd"]) > 0
    assert found["estimate"]["synthetic"] is True

    response = rerun(client, trial)
    assert response.status_code == 202
    again = response.json()["trial_id"]
    assert response.headers["location"] == f"/api/trials/{again}"
    assert again != trial
    result = finish(client, again)
    assert (result["status"], result["mode"]) == ("completed", mode)
    assert {role["role_id"]: role["model"] for role in result["roles"]} == assignments
    assert result["snapshot_hash"] == before["snapshot_hash"]
    assert result["human_judgment"] is None, "an opinion about other results isn't copied"
    assert client.get(f"/api/trials/{trial}").json() == before, "the original is untouched"
    assert len(site.model.requests) == count(store, "model_calls") == 14


def test_looking_at_a_rerun_starts_nothing(client, original, site, store) -> None:
    before = everything_else(store)
    plan(client, original)
    plan(client, original)
    assert everything_else(store) == before
    assert len(site.model.requests) == 7


@pytest.mark.parametrize("changes", [{"confirmed": False}, {"confirmed": None}, {"extra": 1}])
def test_nothing_starts_without_a_confirmation(client, original, store, changes) -> None:
    assert error(rerun(client, original, **changes)) == (422, "request_invalid")
    unconfirmed = client.post(f"/api/trials/{original}/rerun", json={"request_id": str(uuid4())})
    assert error(unconfirmed) == (422, "request_invalid")
    assert count(store, "trials") == 1


def test_a_failed_trial_can_be_run_again(client, site) -> None:
    site.model = RecordingClient(judge_b=provider_failure)
    trial = begin(client)
    assert finish(client, trial)["status"] == "failed"
    site.model = RecordingClient()
    assert finish(client, rerun(client, trial).json()["trial_id"])["status"] == "completed"


def test_a_rerun_never_reuses_an_argument(client, site) -> None:
    """Even if the original allowed it: a rerun is asked for to get fresh answers."""
    trial = begin(client, recovery_allowed=True)
    finish(client, trial)
    site.model = RecordingClient(grey_worm=provider_failure)
    result = finish(client, rerun(client, trial).json()["trial_id"])
    assert (result["status"], result["recovery_allowed"]) == ("failed", False)


def test_a_running_trial_cannot_be_run_again(client, site) -> None:
    site.model = Gate()
    trial = begin(client)
    assert error(client.get(f"/api/trials/{trial}/rerun")) == (409, "trial_running")
    assert error(rerun(client, trial)) == (409, "trial_running")
    site.model.opened.set()
    finish(client, trial)


def test_an_active_trial_stops_a_rerun(client, original, site, store) -> None:
    site.model = Gate()
    active = begin(client)
    response = rerun(client, original)
    assert error(response) == (409, "active_trial")
    assert response.json()["detail"]["trial_id"] == active
    assert count(store, "trials") == 2
    site.model.opened.set()
    finish(client, active)


def test_simultaneous_and_repeated_reruns_start_one_trial(client, original, site, store) -> None:
    site.model = Gate()
    same = str(uuid4())
    with ThreadPoolExecutor(4) as pool:
        repeated = list(pool.map(lambda _: rerun(client, original, request_id=same), range(4)))
        others = list(pool.map(lambda _: rerun(client, original), range(4)))
    assert {answer.status_code for answer in repeated} == {202}
    [trial] = {answer.json()["trial_id"] for answer in repeated}
    assert {error(answer) for answer in others} == {(409, "active_trial")}
    site.model.opened.set()
    finish(client, trial)
    assert rerun(client, original, request_id=same).json()["trial_id"] == trial
    assert count(store, "trials") == 2


def test_another_reviewer_can_neither_see_nor_start_a_rerun(client, original, store) -> None:
    other = browser(client.app)
    other.portal = client.portal
    sign_in(other, store, store.add_reviewer("Second reviewer"))
    for trial in (original, uuid4(), "nonsense"):
        assert error(other.get(f"/api/trials/{trial}/rerun")) == (404, "trial_not_found")
        assert error(rerun(other, trial)) == (404, "trial_not_found")
    assert count(store, "trials") == 1


# What makes a rerun impossible


def test_a_changed_case_is_refused(client, original, site, store) -> None:
    assets = synthetic_assets()
    assets["charge_sheet"]["sections"][1]["items"] = ["Another fact"]
    site.manifest.write_text(write_case(site.assets, assets).read_text())
    assert obstacles(client, original) == ["case_changed"]
    assert count(store, "trials") == 1


def test_changed_prompts_are_refused(client, original, store, monkeypatch) -> None:
    monkeypatch.setattr(prompts, "JUDGE_RULES", prompts.JUDGE_RULES + "\n- One more rule.")
    assert obstacles(client, original) == ["prompts_changed"]
    assert count(store, "trials") == 1


def test_a_missing_case_is_reported_as_such(client, original, site) -> None:
    (site.assets / "grey_worm.json").unlink()
    assert error(rerun(client, original)) == (503, "case_assets_missing")


@pytest.fixture
def live(store, reviewer, tmp_path) -> Any:
    """A completed paid trial, and a way to reopen its site with other approved models."""
    set_budget(store.engine, D("3"), 5, "Test")
    site = LiveSite(store, tmp_path / "live")

    def reopen(*models: Any) -> Any:
        listed = PAID.model_copy(update={"models": models or PAID.models})
        return site.running(live=LiveInference(listed, site.provider.client(*listed.models)))

    with reopen() as client:
        site.code = sign_in(client, store, reviewer)
        trial = ask(client).json()["trial_id"]
        assert finish(client, trial)["status"] == "completed"
    site.reopen, site.trial = reopen, trial
    return site


CHANGES = {
    "no longer available": ({"status": "unavailable"}, "model_unavailable"),
    "another provider": ({"provider": {"slug": "b", "name": "B"}}, "model_changed"),
    "other settings": ({"output_limit": 3000}, "model_changed"),
    "really another model": ({"underlying_model": "paid/other"}, "model_changed"),
}


@pytest.mark.parametrize(("changes", "code"), CHANGES.values(), ids=CHANGES)
def test_a_changed_model_is_refused_and_never_replaced(live, store, changes, code) -> None:
    with live.reopen(*PAID.models[:6], paid_model("paid/judge_c", **changes)) as client:
        client.post("/api/session", json={"code": live.code})
        assert obstacles(client, live.trial) == [code]
        [obstacle] = plan(client, live.trial)["obstacles"]
        assert obstacle["role_ids"] == ["judge_c"]
    assert (count(store, "trials"), len(live.provider.requests)) == (1, 7)


def test_a_new_price_is_shown_and_no_obstacle(live) -> None:
    dearer = {
        "input_usd_per_million": "4",
        "output_usd_per_million": "16",
        "verified_on": "2026-12-29",
    }
    with live.reopen() as client:
        client.post("/api/session", json={"code": live.code})
        before = plan(client, live.trial)["estimate"]
    with live.reopen(*PAID.models[:6], paid_model("paid/judge_c", pricing=dearer)) as client:
        client.post("/api/session", json={"code": live.code})
        after = plan(client, live.trial)
    assert after["obstacles"] == []
    assert D(after["estimate"]["estimated_usd"]) > D(before["estimated_usd"])


def test_a_paid_rerun_keeps_every_safeguard(live, store) -> None:
    with live.reopen() as client:
        client.post("/api/session", json={"code": live.code})
        assert plan(client, live.trial)["estimate"]["refusal"] is None
        again = rerun(client, live.trial).json()["trial_id"]
        result = finish(client, again)
        assert D(result["cost"]["known_usd"]) == D("0.014")
        assert {role["role_id"]: role["model"] for role in result["roles"]} == OWN
        assert len(live.provider.requests) == 14
        set_budget(store.engine, D("0.03"), 5, "Private note")
        found = plan(client, live.trial)
        assert (found["obstacles"], found["estimate"]["refusal"]) == ([], "budget_refused")
        assert error(rerun(client, live.trial)) == (409, "budget_refused")
        set_budget(store.engine, D("3"), 2, "Private note")
        assert error(rerun(client, live.trial)) == (429, "trial_limit_reached")
    assert (count(store, "trials"), len(live.provider.requests)) == (2, 14)


def test_a_live_trial_cannot_be_rerun_with_a_fake_model(live, client) -> None:
    assert obstacles(client, live.trial) == ["simulation_only"]


def test_a_simulated_trial_cannot_be_rerun_with_real_models(
    client, original, store, reviewer, tmp_path
) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    site = LiveSite(store, tmp_path / "live")
    with site.running() as real:
        sign_in(real, store, reviewer)
        assert obstacles(real, original) == ["live_only"]
    assert site.provider.requests == []
