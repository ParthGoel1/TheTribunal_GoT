from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.issues import Issue
from app.model_config import Allowlist, Mode, configuration_issues

Name = Annotated[str, StringConstraints(max_length=200)]


class ConfigurationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode
    assignments: Annotated[dict[Name, Name], Field(max_length=20)]


class ConfigurationCheck(BaseModel):
    valid: bool
    issues: tuple[Issue, ...]


def model_router(allowlist: Allowlist) -> APIRouter:
    router = APIRouter()

    @router.get("/api/models")
    def get_models() -> Allowlist:
        return allowlist

    @router.post("/api/configuration-checks")
    def check_configuration(request: ConfigurationRequest) -> ConfigurationCheck:
        """Check a configuration without storing it or starting anything."""
        issues = configuration_issues(request.mode, request.assignments, allowlist.ids)
        return ConfigurationCheck(valid=not issues, issues=issues)

    return router
