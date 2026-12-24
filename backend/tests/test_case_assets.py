"""FR-01, AC-01: exactly one approved case and seven profiles, matching recorded hashes."""

import json
from pathlib import Path

import pytest

from app.case_assets import CaseAssetsInvalid, CaseAssetsMissing, load_case
from app.roles import ROLES
from tests.synthetic_case import synthetic_assets, write_case


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "case"


def test_loads_the_charge_sheet_and_seven_profiles_in_role_order(directory: Path) -> None:
    case = load_case(directory, write_case(directory))

    assert case.case_id == "SYNTHETIC-1"
    assert case.charge_sheet.title == "The missing kettle"
    assert list(case.profiles) == [
        "jon_snow",
        "tyrion_lannister",
        "daenerys_targaryen",
        "grey_worm",
        "judge_a",
        "judge_b",
        "judge_c",
    ]


def test_roles_are_two_advocates_per_side_and_three_judges() -> None:
    assert [role.side for role in ROLES] == ["defence"] * 2 + ["prosecution"] * 2 + [None] * 3
    assert [role.kind for role in ROLES] == ["advocate"] * 4 + ["judge"] * 3


def test_preserves_wording_exactly(directory: Path) -> None:
    case = load_case(directory, write_case(directory))
    facts = next(s for s in case.charge_sheet.sections if s.heading == "Agreed factual record")
    assert facts.items == ("Synthetic entry for Agreed factual record “ü”",)


def test_missing_directory_is_reported_as_missing(tmp_path: Path) -> None:
    manifest = write_case(tmp_path / "case")
    with pytest.raises(CaseAssetsMissing):
        load_case(tmp_path / "absent", manifest)


@pytest.mark.parametrize("asset_id", ["charge_sheet", "judge_b"])
def test_missing_asset_is_named(directory: Path, asset_id: str) -> None:
    manifest = write_case(directory)
    (directory / f"{asset_id}.json").unlink()
    with pytest.raises(CaseAssetsMissing, match=asset_id):
        load_case(directory, manifest)


def test_altered_asset_is_rejected_even_when_still_well_formed(directory: Path) -> None:
    manifest = write_case(directory)
    path = directory / "grey_worm.json"
    path.write_text(path.read_text().replace("Tone", "tone", 1))
    with pytest.raises(CaseAssetsInvalid, match="grey_worm.*SHA-256"):
        load_case(directory, manifest)


def test_unexpected_asset_is_rejected(directory: Path) -> None:
    manifest = write_case(directory)
    (directory / "judge_d.json").write_text("{}")
    with pytest.raises(CaseAssetsInvalid, match="judge_d"):
        load_case(directory, manifest)


@pytest.mark.parametrize("change", ["drop", "add"])
def test_manifest_must_list_exactly_the_expected_assets(directory: Path, change: str) -> None:
    manifest = write_case(directory)
    data = json.loads(manifest.read_text())
    if change == "drop":
        del data["assets"]["judge_c"]
    else:
        data["assets"]["judge_d"] = "0" * 64
    manifest.write_text(json.dumps(data))
    with pytest.raises(CaseAssetsInvalid, match="manifest"):
        load_case(directory, manifest)


@pytest.mark.parametrize(
    ("asset_id", "heading"),
    [
        ("charge_sheet", "Agreed factual record"),
        ("jon_snow", "Must admit"),
        ("judge_a", "Questions this judge must ask"),
    ],
)
def test_required_sections_must_be_present(directory: Path, asset_id: str, heading: str) -> None:
    assets = synthetic_assets()
    asset = assets[asset_id]
    asset["sections"] = [s for s in asset["sections"] if s["heading"] != heading]
    with pytest.raises(CaseAssetsInvalid, match=f"{asset_id}.*{heading}"):
        load_case(directory, write_case(directory, assets))


def test_empty_required_section_is_rejected(directory: Path) -> None:
    assets = synthetic_assets()
    assets["judge_a"]["sections"][0] |= {"text": "  "}
    with pytest.raises(CaseAssetsInvalid, match="judge_a.*Main focus"):
        load_case(directory, write_case(directory, assets))


@pytest.mark.parametrize("change", [{"extra": 1}, {"title": ""}, {"sections": "none"}])
def test_malformed_asset_is_rejected(directory: Path, change: dict[str, object]) -> None:
    assets = synthetic_assets()
    assets["guide"] |= change
    with pytest.raises(CaseAssetsInvalid, match="guide"):
        load_case(directory, write_case(directory, assets))


def test_loaded_case_cannot_be_modified(directory: Path) -> None:
    case = load_case(directory, write_case(directory))
    with pytest.raises(ValueError, match="frozen"):
        case.charge_sheet.title = "Changed"
    with pytest.raises(TypeError):
        case.profiles["judge_a"] = case.charge_sheet  # type: ignore[index]
