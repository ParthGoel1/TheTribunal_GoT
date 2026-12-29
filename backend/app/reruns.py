"""Whether an earlier trial can be run again with exactly the same setup.

A rerun is a new trial. It must ask the same models the same questions, so anything that differs
from the original is an obstacle and is never replaced. Only prices may differ, because the reviewer
sees the current estimate before confirming.
"""

from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel

from app.case_assets import Case
from app.costs import requested_settings
from app.model_config import Allowlist, RegisteredModel, configuration_issues
from app.pipeline import Settings
from app.roles import ROLES
from app.snapshots import Snapshot, snapshot_trial, snapshot_versions
from app.store import TrialPlan


class Obstacle(BaseModel):
    code: Literal[
        "live_only",
        "simulation_only",
        "case_changed",
        "prompts_changed",
        "output_format_changed",
        "settings_changed",
        "model_unavailable",
        "model_changed",
    ]
    message: str
    # Whose model it is about, if it is about one.
    role_ids: list[str] = []


CHANGED = {
    "case": ("case_changed", "The case has changed since this trial."),
    "prompts": ("prompts_changed", "The instructions to the participants have changed."),
    "output_format": ("output_format_changed", "The required form of the answers has changed."),
    "settings": ("settings_changed", "The settings of the calls have changed."),
}


def rerun_obstacles(
    plan: TrialPlan, original: Snapshot, case: Case, allowlist: Allowlist
) -> list[Obstacle]:
    """Everything that stops a rerun; an empty list means it would repeat the original setup."""
    settings = Settings()
    found = _changed_parts(original, snapshot_trial(case, settings))
    if plan.synthetic != allowlist.synthetic:
        # None of the models can match, so naming each of them would say nothing.
        found.append(
            Obstacle(
                code="live_only", message="This was a simulated trial. Real models are on now."
            )
            if plan.synthetic
            else Obstacle(
                code="simulation_only",
                message="This was a live trial. Only simulated trials can be started here now.",
            )
        )
        return found
    return found + _model_obstacles(plan, allowlist, settings)


def _changed_parts(original: Snapshot, current: Snapshot) -> list[Obstacle]:
    if original == current:
        return []
    before, now = snapshot_versions(original), snapshot_versions(current)
    changed = [part for part in CHANGED if getattr(before, part) != getattr(now, part)]
    if "case" in changed and "prompts" in changed:
        changed.remove("prompts")  # They quote the case, so this may be the same change.
    # Something else in the snapshot differs, for example its layout.
    return [Obstacle(code=CHANGED[p][0], message=CHANGED[p][1]) for p in changed or ["settings"]]


def _model_obstacles(plan: TrialPlan, allowlist: Allowlist, settings: Settings) -> list[Obstacle]:
    issues = configuration_issues(plan.mode, plan.assignments, allowlist.approved)
    refused = {issue.path.removeprefix("assignments.") for issue in issues}
    listed = {model.id: model for model in allowlist.models}
    unavailable, changed = [], []
    for role in ROLES:
        model_id = plan.assignments[role.id]
        if model_id not in allowlist.approved:
            unavailable.append(role.id)
        elif role.id in refused or not (
            plan.synthetic or _is_same(plan.models.get(model_id), listed[model_id], settings)
        ):
            changed.append(role.id)
    found = []
    if unavailable:
        message = f"No longer approved or available: {_names(plan, unavailable)}."
        found.append(Obstacle(code="model_unavailable", message=message, role_ids=unavailable))
    if changed:
        message = f"Provider, settings or identity have changed: {_names(plan, changed)}."
        found.append(Obstacle(code="model_changed", message=message, role_ids=changed))
    return found


def _is_same(before: RegisteredModel | None, now: RegisteredModel, settings: Settings) -> bool:
    """Whether the same model would be asked in the same way. Without a record nobody can tell."""
    return (
        before is not None
        and before.underlying_model == now.underlying_model
        and requested_settings(before, settings) == requested_settings(now, settings)
    )


def _names(plan: TrialPlan, role_ids: Collection[str]) -> str:
    return ", ".join(dict.fromkeys(plan.assignments[role_id] for role_id in role_ids))
