from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import Engine

from app.database import storage_status


class StorageStatus(BaseModel):
    status: Literal["ready", "not_configured", "needs_migration", "unavailable"]


def storage_router(engine: Engine | None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/storage")
    def get_storage(response: Response) -> StorageStatus:
        """Say whether trials can be saved. Kept apart from health, which needs no database."""
        response.headers["Cache-Control"] = "no-store"
        return StorageStatus(status=storage_status(engine) if engine else "not_configured")

    return router
