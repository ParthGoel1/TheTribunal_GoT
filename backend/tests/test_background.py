"""FR-01, NFR-02, DEC-89: the background for newcomers. It is private and never part of the case."""

import json
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.case_assets import BUNDLE, bundle_case, load_case
from app.main import create_app
from app.pipeline import Settings
from app.snapshots import snapshot_trial
from app.store import TrialStore
from tests.clients import browser, sign_in, url
from tests.synthetic_case import write_case

PARAGRAPHS = ["Kettles matter in this invented land.", "Nobody moved it <b>twice</b>."]


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "private-case"


@pytest.fixture
def client_for(store: TrialStore) -> Callable[[Path, Path], TestClient]:
    def open_browser(directory: Path, manifest: Path) -> TestClient:
        return browser(
            create_app(asset_dir=directory, manifest_path=manifest, database_url=url(store.engine))
        )

    return open_browser


def write_background(directory: Path, content: object = None) -> None:
    value = {"paragraphs": PARAGRAPHS} if content is None else content
    (directory / "background.json").write_text(json.dumps(value))


@pytest.mark.parametrize("bundled", [False, True])
def test_a_signed_in_reviewer_gets_it_beside_the_case(
    client_for, store, reviewer: UUID, directory: Path, bundled: bool
) -> None:
    manifest = write_case(directory)
    if bundled:  # As at the host: one file for the case and one for the background.
        bundle = bundle_case(directory)
        for path in directory.glob("*.json"):
            path.unlink()
        (directory / BUNDLE).write_text(bundle)
    write_background(directory)
    client = client_for(directory, manifest)
    sign_in(client, store, reviewer)

    body = client.get("/api/case").json()

    assert body["background"] == PARAGRAPHS
    assert body["question"] == "Was the kettle moved?"


def test_nobody_gets_it_without_signing_in(client_for, directory: Path) -> None:
    manifest = write_case(directory)
    write_background(directory)
    response = client_for(directory, manifest).get("/api/case")

    assert response.status_code == 401
    assert "Kettles" not in response.text


def test_it_changes_neither_the_case_nor_what_a_trial_records(directory: Path) -> None:
    manifest = write_case(directory)
    before = load_case(directory, manifest)
    bundle = bundle_case(directory)
    write_background(directory)
    after = load_case(directory, manifest)

    assert after == before
    assert bundle_case(directory) == bundle
    snapshot = snapshot_trial(after, Settings())
    assert snapshot == snapshot_trial(before, Settings())
    assert "Kettles" not in str(snapshot)


@pytest.mark.parametrize(
    "content",
    [
        None,
        "not json",
        "[]",
        "{}",
        '{"paragraphs": []}',
        '{"paragraphs": [" "]}',
        '{"paragraphs": ["Kettles"], "x": 1}',
        b"\xff\xfe",
    ],
)
def test_the_case_works_without_a_usable_background(
    client_for, store, reviewer: UUID, directory: Path, content: str | bytes | None, caplog
) -> None:
    manifest = write_case(directory)
    if content is not None:
        data = content if isinstance(content, bytes) else content.encode()
        (directory / "background.json").write_bytes(data)
    client = client_for(directory, manifest)
    sign_in(client, store, reviewer)

    response = client.get("/api/case")

    assert response.status_code == 200
    assert response.json()["background"] is None
    assert "Kettles" not in caplog.text
    # A missing file is normal. A broken one is worth a line in the log.
    assert ("background" in caplog.text.lower()) == (content is not None)
