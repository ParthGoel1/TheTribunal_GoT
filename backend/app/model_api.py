from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.issues import Issue
from app.model_config import Allowlist, Mode, Problem, configuration_issues

Name = Annotated[str, StringConstraints(max_length=200)]


class ConfigurationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode
    assignments: Annotated[dict[Name, Name], Field(max_length=20)]


class ConfigurationCheck(BaseModel):
    valid: bool
    issues: tuple[Issue, ...]


class ListedModel(BaseModel):
    id: str
    label: str
    # The same for every name of one model. None if nobody has checked it.
    underlying_model: str | None
    # Why it can't be chosen, or None if it can.
    problem: Problem | None


class ModelList(BaseModel):
    version: str
    synthetic: bool
    models: tuple[ListedModel, ...]
    # What a new setup starts with, for each version. None leaves the choice to the page.
    default_assignments: dict[Mode, dict[str, str]] | None


def model_router(allowlist: Allowlist) -> APIRouter:
    router = APIRouter()

    @router.get("/api/models")
    def get_models() -> ModelList:
        return ModelList(
            version=allowlist.version,
            synthetic=allowlist.synthetic,
            models=tuple(
                ListedModel(
                    id=model.id,
                    label=model.label,
                    underlying_model=model.underlying_model,
                    problem=model.problem,
                )
                for model in allowlist.models
            ),
            default_assignments=allowlist.default_assignments,
        )

    @router.post("/api/configuration-checks")
    def check_configuration(request: ConfigurationRequest) -> ConfigurationCheck:
        """Check a configuration without storing it or starting anything."""
        issues = configuration_issues(request.mode, request.assignments, allowlist.approved)
        return ConfigurationCheck(valid=not issues, issues=issues)

    return router
