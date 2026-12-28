"""FR-01, AC-01: the case endpoint serves the approved case or says why it cannot."""

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.case_assets import load_case
from app.main import create_app
from app.snapshots import snapshot_case
from app.store import TrialStore
from tests.clients import browser, sign_in, url
from tests.synthetic_case import synthetic_assets, write_case


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "private-case"


@pytest.fixture
def client_for(store: TrialStore, reviewer: UUID) -> Callable[..., TestClient]:
    """A signed-in reviewer's browser. Requests without a session: test_session_api.py."""

    def open_browser(directory: Path | None, manifest: Path) -> TestClient:
        app = create_app(
            asset_dir=directory, manifest_path=manifest, database_url=url(store.engine)
        )
        client = browser(app)
        sign_in(client, store, reviewer)
        return client

    return open_browser


def test_returns_the_case_with_seven_profiles_and_its_version(client_for, directory: Path) -> None:
    manifest = write_case(directory)
    response = client_for(directory, manifest).get("/api/case")

    assert response.status_code == 200
    body = response.json()
    source = synthetic_assets()
    assert body["case_id"] == "SYNTHETIC-1"
    assert body["question"] == "Was the kettle moved?"
    assert body["snapshot_hash"] == snapshot_case(load_case(directory, manifest)).content_hash
    assert body["charge_sheet"] == source["charge_sheet"]
    assert [(p["role_id"], p["kind"], p["side"]) for p in body["profiles"]] == [
        ("jon_snow", "advocate", "defence"),
        ("tyrion_lannister", "advocate", "defence"),
        ("daenerys_targaryen", "advocate", "prosecution"),
        ("grey_worm", "advocate", "prosecution"),
        ("judge_a", "judge", None),
        ("judge_b", "judge", None),
        ("judge_c", "judge", None),
    ]
    assert body["profiles"][6]["asset"] == source["judge_c"]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("configured", [True, False])
def test_missing_assets_are_reported_without_exposing_paths(
    client_for, directory: Path, configured: bool
) -> None:
    manifest = write_case(directory)
    absent = directory.parent / "absent" if configured else None
    response = client_for(absent, manifest).get("/api/case")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "case_assets_missing"
    assert str(directory.parent) not in response.text


def test_altered_assets_are_never_served(client_for, directory: Path) -> None:
    manifest = write_case(directory)
    path = directory / "jon_snow.json"
    path.write_text(path.read_text() + "\n")
    response = client_for(directory, manifest).get("/api/case")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "case_assets_invalid"
    assert "Synthetic" not in response.text


def test_health_does_not_depend_on_case_assets(client_for, directory: Path) -> None:
    client = client_for(None, write_case(directory))
    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_the_case_cannot_be_edited(client_for, directory: Path, method: str) -> None:
    client = client_for(directory, write_case(directory))
    assert client.request(method, "/api/case").status_code == 405
