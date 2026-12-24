import os
from pathlib import Path

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app.static import FrontendFiles


class Health(BaseModel):
    status: str
    service: str


def create_app(static_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Tribunal")

    @app.get("/api/health")
    def health(response: Response) -> Health:
        """Liveness only: deliberately independent of PostgreSQL and OpenRouter."""
        response.headers["Cache-Control"] = "no-store"
        return Health(status="ok", service="tribunal")

    if static_dir is not None:
        app.mount("/", FrontendFiles(static_dir), name="frontend")

    return app


_static_dir = os.environ.get("TRIBUNAL_STATIC_DIR")
app = create_app(Path(_static_dir) if _static_dir else None)
