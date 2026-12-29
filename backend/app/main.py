import asyncio
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from app.access import ReviewerAccess, SignInLimiter
from app.case_api import approved_case, case_router
from app.database import connect
from app.http_rules import ApiRules, ProtectiveHeaders, add_error_formats
from app.live import LiveInference, load_live
from app.model_api import model_router
from app.model_config import load_allowlist
from app.pipeline import ModelClient
from app.reconciliation import RECONCILE_SECONDS, keep_reconciling
from app.sample import Behavior, SampleModel
from app.sample_api import sample_router
from app.session_api import reviewer_gate, session_router
from app.static import FrontendFiles
from app.storage_api import storage_router
from app.store import TrialStore
from app.trial_api import trial_router
from app.worker import TrialRunner

# Uvicorn shows only its own messages of this level.
logger = logging.getLogger("uvicorn.error")

CASE_MANIFEST = Path(__file__).parent / "case_manifest.json"
MODEL_ALLOWLIST = Path(__file__).parent / "models.json"
# Slow enough to watch a simulated trial. Samples answer at once.
SIMULATED_SECONDS = 2.0


class Health(BaseModel):
    status: str
    service: str


def create_app(
    static_dir: Path | None = None,
    asset_dir: Path | None = None,
    manifest_path: Path = CASE_MANIFEST,
    database_url: str | None = None,
    reconcile_seconds: float = RECONCILE_SECONDS,
    shutdown_seconds: float = 20,
    model_factory: Callable[[Behavior], ModelClient] | None = None,
    live: LiveInference | None = None,
    client_address_header: str | None = None,
) -> FastAPI:
    """Without `live`, every trial uses the fake model."""
    engine = connect(database_url) if database_url else None
    # One store for the whole process, because it knows which trials this process is running.
    store = TrialStore(engine) if engine else None
    runner = TrialRunner(store, shutdown_seconds) if store else None
    access = ReviewerAccess(store) if store else None
    gate = reviewer_gate(access)
    client_address_header = (client_address_header or "").strip() or None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Failed sign-ins count %s",
            f"for each visitor, by {client_address_header}"
            if client_address_header
            else "together",
        )
        if store is None or runner is None:
            yield
            return
        task = asyncio.create_task(keep_reconciling(store, reconcile_seconds))
        yield
        await runner.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    # The automatic API pages load scripts from elsewhere, and nobody needs them in public.
    app = FastAPI(title="Tribunal", lifespan=lifespan, openapi_url=None)
    app.state.store = store
    app.state.runner = runner
    app.add_middleware(ApiRules)
    app.add_middleware(ProtectiveHeaders)
    add_error_formats(app)

    @app.get("/api/health")
    def health() -> Health:
        """Liveness only: deliberately independent of PostgreSQL and OpenRouter."""
        return Health(status="ok", service="tribunal")

    app.include_router(session_router(access, SignInLimiter(), client_address_header))
    get_case = partial(approved_case, asset_dir, manifest_path)
    app.include_router(case_router(get_case, gate, asset_dir))
    allowlist = live.allowlist if live else load_allowlist(MODEL_ALLOWLIST)
    fake_model = model_factory or partial(SampleModel, seconds=SIMULATED_SECONDS)
    app.include_router(trial_router(store, runner, gate, get_case, allowlist, fake_model, live))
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
    live=load_live(os.environ),
    client_address_header=os.environ.get("TRIBUNAL_CLIENT_ADDRESS_HEADER"),
)
