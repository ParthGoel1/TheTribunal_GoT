import logging
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.access import Reviewer
from app.case_assets import (
    Asset,
    Case,
    CaseAssetsInvalid,
    CaseAssetsMissing,
    load_background,
    load_case,
)
from app.http_rules import problem
from app.roles import ROLES
from app.snapshots import snapshot_case

logger = logging.getLogger(__name__)


class Profile(BaseModel):
    role_id: str
    kind: Literal["advocate", "judge"]
    side: Literal["defence", "prosecution"] | None
    asset: Asset


class CaseBriefing(BaseModel):
    case_id: str
    snapshot_hash: str
    question: str
    charge_sheet: Asset
    profiles: list[Profile]


class CurrentCase(CaseBriefing):
    # For readers only, so it isn't in the record of a trial. None if the server has none.
    background: tuple[str, ...] | None


def case_briefing(case: Case) -> CaseBriefing:
    return CaseBriefing(
        case_id=case.case_id,
        snapshot_hash=snapshot_case(case).content_hash,
        question=case.question,
        charge_sheet=case.charge_sheet,
        profiles=[
            Profile(role_id=role.id, kind=role.kind, side=role.side, asset=case.profiles[role.id])
            for role in ROLES
        ],
    )


def approved_case(asset_dir: Path | None, manifest_path: Path) -> Case:
    """Load and verify the case, or say why it can't be used."""
    try:
        if asset_dir is None:
            raise CaseAssetsMissing("TRIBUNAL_ASSET_DIR is not set")
        return load_case(asset_dir, manifest_path)
    except CaseAssetsMissing as error:
        logger.warning("Case unavailable: %s", error)
        raise problem(503, "case_assets_missing", "Case files are not installed.") from error
    except CaseAssetsInvalid as error:
        logger.error("Case rejected: %s", error)
        raise problem(
            503, "case_assets_invalid", "Case files do not match the approved version."
        ) from error


def case_router(
    get_approved_case: Callable[[], Case], gate: Callable[..., Reviewer], asset_dir: Path | None
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/case", dependencies=[Depends(gate)])
    def get_case() -> CurrentCase:
        briefing = case_briefing(get_approved_case())
        background = load_background(asset_dir) if asset_dir else None
        return CurrentCase(**dict(briefing), background=background)

    return router
