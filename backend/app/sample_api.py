from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.journal import TrialResult
from app.model_api import ConfigurationRequest
from app.model_config import Allowlist
from app.pipeline import ConfigurationInvalid
from app.sample import Scenario, run_sample


class SampleRequest(ConfigurationRequest):
    scenario: Scenario = "completed"


class SampleTrial(BaseModel):
    sample: Literal[True] = True
    trial: TrialResult


def sample_router(allowlist: Allowlist) -> APIRouter:
    router = APIRouter()
    # Fake replies must never appear beside the name of a real model.
    if not allowlist.synthetic:
        return router

    @router.post("/api/sample-trials")
    async def create_sample(request: SampleRequest, response: Response) -> SampleTrial:
        """Run the real pipeline on an invented case with a fake model. Nothing is stored."""
        try:
            trial = await run_sample(
                request.mode, request.assignments, allowlist.ids, request.scenario
            )
        except ConfigurationInvalid as error:
            issues = [
                {"path": issue.path, "code": issue.code, "message": issue.message}
                for issue in error.issues
            ]
            raise HTTPException(
                status_code=422, detail={"code": "configuration_invalid", "issues": issues}
            ) from error
        response.headers["Cache-Control"] = "no-store"
        return SampleTrial(trial=trial)

    return router
