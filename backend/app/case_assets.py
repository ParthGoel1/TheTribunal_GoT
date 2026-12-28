"""Load the approved case from private files and verify it against recorded hashes."""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from app.roles import ROLES

CHARGE_SHEET_SECTIONS = (
    "Agreed factual record",
    "Open questions",
    "Note to the judges",
    "Rules for using evidence",
    "Not allowed as evidence",
)
GUIDE_SECTIONS = (
    "What counts as evidence",
    "Required advocate output",
    "Required judge output",
)
ADVOCATE_SECTIONS = (
    "Task",
    "Background",
    "Values",
    "Key evidence to stress",
    "How to argue",
    "Must admit",
    "Blind spots",
    "Tone",
    "Must not",
)
JUDGE_SECTIONS = (
    "Main focus",
    "The three books behind this judge",
    "Questions this judge must ask",
    "What matters most",
    "Limits",
    "Your ruling",
)
ASSET_IDS = ("guide", "charge_sheet", *(role.id for role in ROLES), "sources")

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class CaseAssetsError(Exception):
    """The approved case cannot be used."""


class CaseAssetsMissing(CaseAssetsError):
    """Private case files are not installed."""


class CaseAssetsInvalid(CaseAssetsError):
    """Case files or their manifest differ from what was approved."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Section(_Frozen):
    heading: NonBlank | None
    text: str | None
    items: tuple[NonBlank, ...]
    rows: tuple[tuple[NonBlank, ...], ...]

    @property
    def has_content(self) -> bool:
        return bool((self.text or "").strip() or self.items or self.rows)


class Asset(_Frozen):
    label: NonBlank
    title: NonBlank
    subtitle: NonBlank | None
    sections: tuple[Section, ...]


class Manifest(_Frozen):
    case_id: NonBlank
    source_sha256: Sha256
    assets: dict[str, Sha256]


@dataclass(frozen=True)
class Case:
    case_id: str
    source_sha256: str
    guide: Asset
    charge_sheet: Asset
    profiles: Mapping[str, Asset]
    sources: Asset
    question: str


def load_case(directory: Path, manifest_path: Path) -> Case:
    manifest = _load_manifest(manifest_path)
    if not directory.is_dir():
        raise CaseAssetsMissing("Case asset directory not found")

    unexpected = {path.stem for path in directory.glob("*.json")} - set(ASSET_IDS)
    if unexpected:
        raise CaseAssetsInvalid(f"Unexpected case assets: {', '.join(sorted(unexpected))}")

    assets = {
        asset_id: _load_asset(directory, asset_id, manifest.assets[asset_id])
        for asset_id in ASSET_IDS
    }
    _require_sections("guide", assets["guide"], GUIDE_SECTIONS)
    _require_sections("charge_sheet", assets["charge_sheet"], CHARGE_SHEET_SECTIONS)
    for role in ROLES:
        required = ADVOCATE_SECTIONS if role.kind == "advocate" else JUDGE_SECTIONS
        _require_sections(role.id, assets[role.id], required)

    return Case(
        case_id=manifest.case_id,
        source_sha256=manifest.source_sha256,
        guide=assets["guide"],
        charge_sheet=assets["charge_sheet"],
        profiles=MappingProxyType({role.id: assets[role.id] for role in ROLES}),
        sources=assets["sources"],
        question=_find_question(assets["charge_sheet"]),
    )


def _load_manifest(path: Path) -> Manifest:
    try:
        manifest = Manifest.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise CaseAssetsInvalid("Case manifest is missing or malformed") from error
    if set(manifest.assets) != set(ASSET_IDS):
        raise CaseAssetsInvalid("Case manifest does not list exactly the expected assets")
    return manifest


def _load_asset(directory: Path, asset_id: str, expected_sha256: str) -> Asset:
    try:
        data = (directory / f"{asset_id}.json").read_bytes()
    except FileNotFoundError as error:
        raise CaseAssetsMissing(f"Case asset not found: {asset_id}") from error
    except OSError as error:
        raise CaseAssetsInvalid(f"Case asset unreadable: {asset_id}") from error
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise CaseAssetsInvalid(f"Case asset {asset_id} does not match its recorded SHA-256")
    try:
        return Asset.model_validate_json(data)
    except ValidationError as error:
        raise CaseAssetsInvalid(f"Case asset is malformed: {asset_id}") from error


def _require_sections(asset_id: str, asset: Asset, required: tuple[str, ...]) -> None:
    present = {section.heading for section in asset.sections if section.has_content}
    missing = [heading for heading in required if heading not in present]
    if missing:
        raise CaseAssetsInvalid(f"Case asset {asset_id} lacks content for: {', '.join(missing)}")


def _find_question(charge_sheet: Asset) -> str:
    for section in charge_sheet.sections:
        for row in section.rows:
            if len(row) == 2 and row[0] == "Question":
                return row[1]
    raise CaseAssetsInvalid("Case asset charge_sheet has no question")
