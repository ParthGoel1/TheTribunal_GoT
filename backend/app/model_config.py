"""Which approved models may play the seven roles in each version."""

from collections import Counter
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self, get_args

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


# The output limit for models without one of their own.
DEFAULT_OUTPUT_TOKENS = 2000
# Every request sets these. A provider that ignored one could break the format or the cost limit.
NEEDED_PARAMETERS = {"max_tokens", "response_format", "structured_outputs"}

Problem = Literal[
    "not_approved", "unavailable", "unidentified", "unpriced", "no_provider", "incompatible"
]
Price = Annotated[Decimal, Field(ge=0, le=10_000, allow_inf_nan=False, decimal_places=6)]
Tokens = Annotated[int, Field(gt=0)]


class _Entry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Provider(_Entry):
    """The only provider that may serve a model. Replies can name it either way."""

    slug: Annotated[str, StringConstraints(pattern=r"^\S+$")]
    name: NonBlank


class Pricing(_Entry):
    """The highest rate that can apply, for example above a length threshold or at peak hours."""

    input_usd_per_million: Price
    output_usd_per_million: Price
    # Only if the provider charges these at a rate of their own.
    reasoning_usd_per_million: Price | None = None
    cache_write_usd_per_million: Price | None = None
    request_usd: Price = Decimal(0)
    verified_on: date


class Reasoning(_Entry):
    effort: Literal["none", "minimal", "low", "medium", "high"] | None = None
    max_tokens: Tokens | None = None
    # Whether max_tokens of the request also limits reasoning, as it does with most providers.
    within_output_limit: bool

    @model_validator(mode="after")
    def _one_setting(self) -> Self:
        if self.effort is not None and self.max_tokens is not None:
            raise ValueError("Set either an effort or a number of tokens")
        return self


class RegisteredModel(_Entry):
    """A model and everything that must be known before it may be paid for.

    What is missing or unverified makes it unusable, never free or unlimited.
    """

    id: Annotated[str, StringConstraints(pattern=r"^\S+$")]
    label: NonBlank
    status: Literal["proposed", "approved", "unavailable"] = "proposed"
    # Which model this really is, as a person has checked it: the same for every name, version
    # date, variant and provider of one model. Version 2 counts these and not identifiers.
    underlying_model: (
        Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._/-]*$")] | None
    ) = None
    # Other names that replies may give this same model, such as a dated version.
    canonical_slug: NonBlank | None = None
    aliases: tuple[NonBlank, ...] = ()
    provider: Provider | None = None
    pricing: Pricing | None = None
    context_tokens: Tokens | None = None
    max_output_tokens: Tokens | None = None
    structured_output: bool = False
    parameters: tuple[str, ...] = ()
    # None for a model that doesn't reason.
    reasoning: Reasoning | None = None
    # The limit to request, if the shared one doesn't suit this model.
    output_limit: Tokens | None = None
    # How many roles of a trial may ask it at the same time, if its provider can't take them all.
    # None for no limit of its own. It changes when a role is asked, never what it is asked.
    max_concurrent_calls: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _leave_room_for_an_answer(self) -> Self:
        reasoning = self.reasoning
        if reasoning and reasoning.within_output_limit and reasoning.max_tokens:
            if reasoning.max_tokens >= (self.output_limit or DEFAULT_OUTPUT_TOKENS):
                raise ValueError("Reasoning must leave room for an answer")
        return self

    @property
    def names(self) -> frozenset[str]:
        """Every name that may stand for this model in a reply."""
        return frozenset({self.id, *self.aliases} | {self.canonical_slug} - {None})

    def is_served_by(self, provider_name: str) -> bool:
        """Whether this is its approved provider. OpenRouter may give the slug or the name."""
        if self.provider is None:
            return False
        names = {self.provider.slug.casefold(), self.provider.name.casefold()}
        return provider_name.casefold() in names

    @property
    def problem(self) -> Problem | None:
        """Why this model can't be used, or None if it can."""
        if self.status != "approved":
            return "unavailable" if self.status == "unavailable" else "not_approved"
        if self.underlying_model is None:
            return "unidentified"
        if self.provider is None:
            return "no_provider"
        if self.pricing is None:
            return "unpriced"
        return None if self._is_compatible() else "incompatible"

    def _is_compatible(self) -> bool:
        needed = NEEDED_PARAMETERS | ({"reasoning"} if self.reasoning else set())
        limit = self.output_limit or DEFAULT_OUTPUT_TOKENS
        bounded = (
            self.reasoning is None
            or self.reasoning.within_output_limit
            or self.reasoning.max_tokens is not None
        )
        return (
            self.structured_output
            and needed <= set(self.parameters)
            and self.context_tokens is not None
            and self.max_output_tokens is not None
            and self.max_output_tokens >= limit
            and bounded
        )


# Who gave an answer, compared with what was approved. "unverified" means that the provider didn't
# say, or that nobody has reviewed what the model really is. It is never a guess.
Identity = Literal["verified", "unverified", "conflicting"]


def check_identity(
    model: RegisteredModel | None, returned_model: str | None, provider_name: str | None
) -> Identity:
    if model is None:
        return "unverified"
    if returned_model is not None and returned_model not in model.names:
        return "conflicting"
    if provider_name is not None and not model.is_served_by(provider_name):
        return "conflicting"
    if None in {returned_model, provider_name, model.underlying_model}:
        return "unverified"
    return "verified"


class Allowlist(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: NonBlank
    synthetic: bool
    models: Annotated[tuple[RegisteredModel, ...], Field(min_length=len(ROLES))]
    # The approved models of each role, to start a setup with. None if nobody has chosen any.
    default_assignments: dict[Mode, dict[str, str]] | None = None

    @model_validator(mode="after")
    def _check_ids(self) -> Self:
        ids = [model.id for model in self.models]
        if len(set(ids)) != len(ids):
            raise ValueError("Model identifiers must be unique")
        if any(model_id.startswith(SYNTHETIC_PREFIX) != self.synthetic for model_id in ids):
            raise ValueError("Synthetic and real models must not be mixed or mislabeled")
        self._check_identities()
        self._check_defaults()
        return self

    def _check_defaults(self) -> None:
        defaults = self.default_assignments
        if defaults is not None and (
            set(defaults) != set(get_args(Mode))
            or any(
                configuration_issues(mode, roles, self.approved) for mode, roles in defaults.items()
            )
        ):
            raise ValueError("Default assignments must be valid in both versions")

    def _check_identities(self) -> None:
        """Refuse a list in which one name stands for two models. Then one of the declared
        identities is wrong. Letter case and variants such as ":free" don't make a new name."""
        owners: dict[str, str] = {}
        for model in self.models:
            if model.underlying_model is None:
                continue  # It can't be used.
            for name in model.names | {model.underlying_model}:
                plain = name.casefold().partition(":")[0]
                if owners.setdefault(plain, model.underlying_model) != model.underlying_model:
                    raise ValueError("Two different models are listed with the same name")

    @property
    def ids(self) -> tuple[str, ...]:
        """The models a trial may use."""
        return tuple(self.approved)

    @property
    def approved(self) -> dict[str, str]:
        """The models a trial may use, and which underlying model each of them is."""
        return {
            model.id: model.underlying_model
            for model in self.models
            if model.problem is None and model.underlying_model is not None
        }


def load_allowlist(path: Path) -> Allowlist:
    try:
        return Allowlist.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise AllowlistInvalid(f"Approved model list is unusable: {path.name}") from error


def configuration_issues(
    mode: Mode, assignments: Mapping[str, str], approved: Mapping[str, str]
) -> tuple[Issue, ...]:
    """Return every problem with a configuration; an empty result means it is valid.

    `approved` gives the underlying model of each approved identifier. Identifiers must match
    exactly. Version 1 needs one identifier, and Version 2 seven different underlying models.
    Keep in step with frontend/src/setup/configuration.ts.
    """
    issues = []
    known = {role.id: assignments[role.id] for role in ROLES if role.id in assignments}
    if len(known) != len(assignments):
        issues.append(Issue("assignments", "unknown_role", "Only the seven known roles are used"))

    uses = Counter(approved[model] for model in known.values() if model in approved)
    if mode == "single_model" and len(set(known.values())) > 1:
        issues.append(Issue("assignments", "mixed_models", "All seven roles must use one model"))

    for role in ROLES:
        path = f"assignments.{role.id}"
        if role.id not in known:
            issues.append(Issue(path, "missing_role", "This role needs a model"))
        elif known[role.id] not in approved:
            issues.append(Issue(path, "unapproved_model", "Choose a model from the approved list"))
        elif mode == "seven_models" and uses[approved[known[role.id]]] > 1:
            issues.append(Issue(path, "duplicate_model", "Each role needs a different model"))
    return tuple(issues)
