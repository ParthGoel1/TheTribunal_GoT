"""FR-18 and AC-22 (part): exact, immutable, content-addressed case snapshots."""

import hashlib
import json
from pathlib import Path

import pytest

from app.case_assets import Case, load_case
from app.pipeline import OUTPUT_SCHEMAS, Settings
from app.prompts import system_prompt
from app.roles import ROLES
from app.snapshots import Snapshot, SnapshotCorrupted, snapshot_case, snapshot_trial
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


def test_trial_snapshot_holds_everything_needed_to_rebuild_the_requests(case: Case) -> None:
    settings = Settings(temperature=0.2)
    content = json.loads(snapshot_trial(case, settings).content)
    assert content["case"] == json.loads(snapshot_case(case).content)
    assert content["system_prompts"] == {role.id: system_prompt(case, role.id) for role in ROLES}
    assert "<advocate_arguments>" in content["user_templates"]["advocate_arguments"]
    assert content["output_schemas"] == OUTPUT_SCHEMAS
    assert content["settings"] == settings.model_dump()


def test_trial_snapshot_changes_with_settings_and_prompt_wording(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = snapshot_trial(case, Settings())
    assert snapshot_trial(case, Settings()) == original
    assert snapshot_trial(case, Settings(max_output_tokens=9)) != original
    monkeypatch.setattr("app.prompts.JUDGE_RULES", "Changed")
    assert snapshot_trial(case, Settings()) != original


def test_trial_snapshot_covers_the_retry_rules(case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    original = snapshot_trial(case, Settings())
    content = json.loads(original.content)
    assert content["max_attempts"] == 2
    assert "{}" in content["retry_template"]
    monkeypatch.setattr("app.prompts.RETRY_TEMPLATE", "Changed {}")
    assert snapshot_trial(case, Settings()) != original
