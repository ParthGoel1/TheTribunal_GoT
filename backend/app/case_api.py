import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.case_assets import Asset, CaseAssetsInvalid, CaseAssetsMissing, load_case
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


def case_router(asset_dir: Path | None, manifest_path: Path) -> APIRouter:
    router = APIRouter()

    @router.get("/api/case")
    def get_case(response: Response) -> CaseBriefing:
        try:
            if asset_dir is None:
                raise CaseAssetsMissing("TRIBUNAL_ASSET_DIR is not set")
            case = load_case(asset_dir, manifest_path)
        except CaseAssetsMissing as error:
            logger.warning("Case unavailable: %s", error)
            raise _unavailable("case_assets_missing", "Case files are not installed.") from error
        except CaseAssetsInvalid as error:
            logger.error("Case rejected: %s", error)
            raise _unavailable(
                "case_assets_invalid", "Case files do not match the approved version."
            ) from error

        response.headers["Cache-Control"] = "no-store"
        return CaseBriefing(
            case_id=case.case_id,
            snapshot_hash=snapshot_case(case).content_hash,
            question=case.question,
            charge_sheet=case.charge_sheet,
            profiles=[
                Profile(
                    role_id=role.id, kind=role.kind, side=role.side, asset=case.profiles[role.id]
                )
                for role in ROLES
            ],
        )

    return router


def _unavailable(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"code": code, "message": message},
        headers={"Cache-Control": "no-store"},
    )
