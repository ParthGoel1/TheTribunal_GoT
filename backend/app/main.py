import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from app.access import ReviewerAccess, SignInLimiter
from app.case_api import approved_case, case_router
from app.database import connect
from app.http_rules import ApiRules, add_error_formats
from app.model_api import model_router
from app.model_config import load_allowlist
from app.reconciliation import RECONCILE_SECONDS, keep_reconciling
from app.sample_api import sample_router
from app.session_api import reviewer_gate, session_router
from app.static import FrontendFiles
from app.storage_api import storage_router
from app.store import TrialStore

CASE_MANIFEST = Path(__file__).parent / "case_manifest.json"
MODEL_ALLOWLIST = Path(__file__).parent / "models.json"


class Health(BaseModel):
    status: str
    service: str


def create_app(
    static_dir: Path | None = None,
    asset_dir: Path | None = None,
    manifest_path: Path = CASE_MANIFEST,
    database_url: str | None = None,
    reconcile_seconds: float = RECONCILE_SECONDS,
) -> FastAPI:
    engine = connect(database_url) if database_url else None
    # One store for the whole process, because it knows which trials this process is running.
    store = TrialStore(engine) if engine else None
    access = ReviewerAccess(store) if store else None
    gate = reviewer_gate(access)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if store is None:
            yield
            return
        task = asyncio.create_task(keep_reconciling(store, reconcile_seconds))
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    app = FastAPI(title="Tribunal", lifespan=lifespan)
    app.state.store = store
    app.add_middleware(ApiRules)
    add_error_formats(app)

    @app.get("/api/health")
    def health() -> Health:
        """Liveness only: deliberately independent of PostgreSQL and OpenRouter."""
        return Health(status="ok", service="tribunal")

    app.include_router(session_router(access, SignInLimiter()))
    app.include_router(case_router(partial(approved_case, asset_dir, manifest_path), gate))
    allowlist = load_allowlist(MODEL_ALLOWLIST)
    app.include_router(model_router(allowlist))
    app.include_router(sample_router(allowlist))
    app.include_router(storage_router(engine))

    if static_dir is not None:
        app.mount("/", FrontendFiles(static_dir), name="frontend")

    return app


def _directory_setting(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


app = create_app(
    static_dir=_directory_setting("TRIBUNAL_STATIC_DIR"),
    asset_dir=_directory_setting("TRIBUNAL_ASSET_DIR"),
    database_url=os.environ.get("TRIBUNAL_DATABASE_URL"),
)
