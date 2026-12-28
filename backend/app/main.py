import os
from pathlib import Path

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app.case_api import case_router
from app.model_api import model_router
from app.model_config import load_allowlist
from app.sample_api import sample_router
from app.static import FrontendFiles

CASE_MANIFEST = Path(__file__).parent / "case_manifest.json"
MODEL_ALLOWLIST = Path(__file__).parent / "models.json"


class Health(BaseModel):
    status: str
    service: str


def create_app(
    static_dir: Path | None = None,
    asset_dir: Path | None = None,
    manifest_path: Path = CASE_MANIFEST,
) -> FastAPI:
    app = FastAPI(title="Tribunal")

    @app.get("/api/health")
    def health(response: Response) -> Health:
        """Liveness only: deliberately independent of PostgreSQL and OpenRouter."""
        response.headers["Cache-Control"] = "no-store"
        return Health(status="ok", service="tribunal")

    app.include_router(case_router(asset_dir, manifest_path))
    allowlist = load_allowlist(MODEL_ALLOWLIST)
    app.include_router(model_router(allowlist))
    app.include_router(sample_router(allowlist))

    if static_dir is not None:
        app.mount("/", FrontendFiles(static_dir), name="frontend")

    return app


def _directory_setting(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


app = create_app(
    static_dir=_directory_setting("TRIBUNAL_STATIC_DIR"),
    asset_dir=_directory_setting("TRIBUNAL_ASSET_DIR"),
)
