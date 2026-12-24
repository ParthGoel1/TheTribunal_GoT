"""FR-18 and AC-22 (part): exact, immutable, content-addressed case snapshots."""

import hashlib
import json
from pathlib import Path

import pytest

from app.case_assets import Case, load_case
from app.snapshots import Snapshot, SnapshotCorrupted, snapshot_case
from tests.synthetic_case import synthetic_assets, write_case


@pytest.fixture
def case(tmp_path: Path) -> Case:
    return load_case(tmp_path / "case", write_case(tmp_path / "case"))


def changed_case(tmp_path: Path, asset_id: str) -> Case:
    assets = synthetic_assets()
    assets[asset_id]["title"] += "."
    return load_case(tmp_path / asset_id, write_case(tmp_path / asset_id, assets))


def test_hash_is_the_sha256_of_the_stored_content(case: Case) -> None:
    snapshot = snapshot_case(case)
    assert snapshot.content_hash == hashlib.sha256(snapshot.content).hexdigest()


def test_identical_content_from_another_location_has_the_same_hash(
    case: Case, tmp_path: Path
) -> None:
    copy = load_case(tmp_path / "copy", write_case(tmp_path / "copy"))
    assert snapshot_case(copy) == snapshot_case(case)


@pytest.mark.parametrize("asset_id", ["guide", "charge_sheet", "grey_worm", "judge_c", "sources"])
def test_any_changed_asset_changes_the_hash(case: Case, tmp_path: Path, asset_id: str) -> None:
    changed = snapshot_case(changed_case(tmp_path, asset_id))
    assert changed.content_hash != snapshot_case(case).content_hash


def test_snapshot_reconstructs_the_exact_source_content(case: Case) -> None:
    content = json.loads(snapshot_case(case).content)
    source = synthetic_assets()

    assert content["case_id"] == "SYNTHETIC-1"
    assert content["charge_sheet"] == source["charge_sheet"]
    assert [p["role_id"] for p in content["profiles"]] == list(case.profiles)
    for profile in content["profiles"]:
        assert profile["asset"] == source[profile["role_id"]]


def test_snapshot_cannot_be_modified(case: Case) -> None:
    with pytest.raises(AttributeError):
        snapshot_case(case).content_hash = "0" * 64  # type: ignore[misc]


def test_restoring_verifies_the_content(case: Case) -> None:
    snapshot = snapshot_case(case)
    assert Snapshot.restore(snapshot.content_hash, snapshot.content) == snapshot
    with pytest.raises(SnapshotCorrupted):
        Snapshot.restore(snapshot.content_hash, snapshot.content + b" ")


def test_a_mismatched_snapshot_cannot_be_constructed(case: Case) -> None:
    with pytest.raises(SnapshotCorrupted):
        Snapshot(content_hash="0" * 64, content=snapshot_case(case).content)
