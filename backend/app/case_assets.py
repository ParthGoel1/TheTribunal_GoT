"""Load the approved case from private files and verify it against recorded hashes."""

import hashlib
import json
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.roles import ROLES

logger = logging.getLogger(__name__)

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

# All asset files as one private file, for hosts where every file is pasted by hand. It holds the
# exact text of each, so the recorded hashes still apply.
BUNDLE = "case-bundle.json"
# An aid for readers beside the case. It is private too, but no part of the case, of its hashes or
# of anything a model is told.
BACKGROUND = "background.json"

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


class _Background(_Frozen):
    paragraphs: Annotated[tuple[NonBlank, ...], Field(min_length=1)]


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

    files = _read_bundle(directory / BUNDLE) or _read_files(directory)
    assets = {
        asset_id: _checked_asset(files.get(asset_id), asset_id, manifest.assets[asset_id])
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
        question=find_question(assets["charge_sheet"]),
    )


def load_background(directory: Path) -> tuple[str, ...] | None:
    """The background for readers who are new to the story, or None if there is none to show."""
    try:
        return _Background.model_validate_json((directory / BACKGROUND).read_bytes()).paragraphs
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        # Without the cause, which can quote the content.
        logger.warning("The background is unusable, so it isn't shown")
        return None


def _load_manifest(path: Path) -> Manifest:
    try:
        manifest = Manifest.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise CaseAssetsInvalid("Case manifest is missing or malformed") from error
    if set(manifest.assets) != set(ASSET_IDS):
        raise CaseAssetsInvalid("Case manifest does not list exactly the expected assets")
    return manifest


def bundle_case(directory: Path) -> str:
    """The content of BUNDLE for these asset files. Private, like the files themselves."""
    return json.dumps({name: data.decode() for name, data in _read_files(directory).items()})


def _read_files(directory: Path) -> dict[str, bytes]:
    paths = {path.stem: path for path in directory.glob("*.json") if path.name != BACKGROUND}
    _refuse_unexpected(paths)
    try:
        return {asset_id: path.read_bytes() for asset_id, path in paths.items()}
    except OSError as error:
        raise CaseAssetsInvalid("Case asset unreadable") from error


def _read_bundle(path: Path) -> dict[str, bytes] | None:
    try:
        texts = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        # Without the cause, which can quote the content.
        raise CaseAssetsInvalid("The case bundle is unreadable") from None
    if not isinstance(texts, dict) or not all(isinstance(text, str) for text in texts.values()):
        raise CaseAssetsInvalid("The case bundle is malformed")
    _refuse_unexpected(texts)
    return {asset_id: text.encode("utf-8", "surrogatepass") for asset_id, text in texts.items()}


def _refuse_unexpected(names: Collection[str]) -> None:
    if unexpected := set(names) - set(ASSET_IDS):
        raise CaseAssetsInvalid(f"Unexpected case assets: {', '.join(sorted(unexpected))}")


def _checked_asset(data: bytes | None, asset_id: str, expected_sha256: str) -> Asset:
    if data is None:
        raise CaseAssetsMissing(f"Case asset not found: {asset_id}")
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


def find_question(charge_sheet: Asset) -> str:
    for section in charge_sheet.sections:
        for row in section.rows:
            if len(row) == 2 and row[0] == "Question":
                return row[1]
    raise CaseAssetsInvalid("Case asset charge_sheet has no question")
