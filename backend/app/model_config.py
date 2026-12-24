"""Which approved models may play the seven roles in each version."""

from collections import Counter
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app.issues import Issue
from app.roles import ROLES

Mode = Literal["single_model", "seven_models"]
SYNTHETIC_PREFIX = "synthetic/"

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]


class AllowlistInvalid(Exception):
    """The approved model list cannot be trusted."""


class ApprovedModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^\S+$")]
    label: NonBlank


class Allowlist(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: NonBlank
    synthetic: bool
    models: Annotated[tuple[ApprovedModel, ...], Field(min_length=len(ROLES))]

    @model_validator(mode="after")
    def _check_ids(self) -> Self:
        ids = self.ids
        if len(set(ids)) != len(ids):
            raise ValueError("Model identifiers must be unique")
        if any(model_id.startswith(SYNTHETIC_PREFIX) != self.synthetic for model_id in ids):
            raise ValueError("Synthetic and real models must not be mixed or mislabeled")
        return self

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(model.id for model in self.models)


def load_allowlist(path: Path) -> Allowlist:
    try:
        return Allowlist.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise AllowlistInvalid(f"Approved model list is unusable: {path.name}") from error


def configuration_issues(
    mode: Mode, assignments: Mapping[str, str], approved: Collection[str]
) -> tuple[Issue, ...]:
    """Return every problem with a configuration; an empty result means it is valid.

    Identifiers must match the approved list exactly. Aliases are not resolved.
    Keep in step with frontend/src/setup/configuration.ts.
    """
    issues = []
    known = {role.id: assignments[role.id] for role in ROLES if role.id in assignments}
    if len(known) != len(assignments):
        issues.append(Issue("assignments", "unknown_role", "Only the seven known roles are used"))

    uses = Counter(known.values())
    if mode == "single_model" and len(uses) > 1:
        issues.append(Issue("assignments", "mixed_models", "All seven roles must use one model"))

    for role in ROLES:
        path = f"assignments.{role.id}"
        if role.id not in known:
            issues.append(Issue(path, "missing_role", "This role needs a model"))
        elif known[role.id] not in approved:
            issues.append(Issue(path, "unapproved_model", "Choose a model from the approved list"))
        elif mode == "seven_models" and uses[known[role.id]] > 1:
            issues.append(Issue(path, "duplicate_model", "Each role needs a different model"))
    return tuple(issues)
