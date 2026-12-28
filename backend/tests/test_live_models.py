"""FR-02, FR-03, NFR-03; AC-02, AC-03, AC-27: the approved list of real models (DEC-62).

These tests check the file against the decision. Whether the entries are true was checked by hand.
"""

from decimal import Decimal

import pytest

from app.case_assets import Case
from app.costs import requested_settings, trial_cost
from app.live import LIVE_MODELS
from app.model_config import Allowlist, configuration_issues, load_allowlist
from app.pipeline import Settings
from app.roles import ROLES

VERSION_2 = {
    "jon_snow": "openai/gpt-6-luna",
    "tyrion_lannister": "qwen/qwen3-235b-a22b-2507",
    "daenerys_targaryen": "google/gemini-3.1-flash-lite",
    "grey_worm": "mistralai/mistral-small-3.2-24b-instruct",
    "judge_a": "openai/gpt-oss-120b",
    "judge_b": "deepseek/deepseek-v4-flash",
    "judge_c": "google/gemini-3-flash-preview",
}
VERSION_1 = {role.id: "openai/gpt-oss-120b" for role in ROLES}


@pytest.fixture
def approved() -> Allowlist:
    return load_allowlist(LIVE_MODELS)


def test_exactly_the_seven_approved_models_are_listed_and_usable(approved: Allowlist) -> None:
    assert not approved.synthetic
    assert set(approved.ids) == set(VERSION_2.values())
    assert len(approved.models) == 7


def test_both_versions_are_valid_and_fit_the_development_budget(
    approved: Allowlist, case: Case
) -> None:
    for mode, models in (("single_model", VERSION_1), ("seven_models", VERSION_2)):
        assert configuration_issues(mode, models, approved.approved) == ()
        assert trial_cost(case, models, approved.models, Settings()).maximum < Decimal("0.80")


@pytest.mark.parametrize(
    ("model", "provider", "effort", "limit", "temperature"),
    [
        ("openai/gpt-6-luna", "openai", "none", 2000, None),
        ("qwen/qwen3-235b-a22b-2507", "parasail/fp8", None, 2000, 0.7),
        ("google/gemini-3.1-flash-lite", "google-vertex/global", "minimal", 2000, 0.7),
        ("mistralai/mistral-small-3.2-24b-instruct", "parasail/bf16", None, 2000, 0.7),
        ("openai/gpt-oss-120b", "deepinfra/bf16", "low", 3000, 0.7),
        # Left out, its reasoning would default to "high" and could use up the whole limit.
        ("deepseek/deepseek-v4-flash", "parasail/fp8", "none", 2000, 0.7),
        ("google/gemini-3-flash-preview", "google-vertex/global", "low", 3000, 0.7),
    ],
)
def test_each_model_is_asked_with_its_approved_settings(
    approved: Allowlist,
    model: str,
    provider: str,
    effort: str | None,
    limit: int,
    temperature: float | None,
) -> None:
    entry = next(entry for entry in approved.models if entry.id == model)
    assert requested_settings(entry, Settings()) == {
        "provider": provider,
        "reasoning": effort and {"effort": effort},
        "max_output_tokens": limit,
        "temperature": temperature,
        "timeout_seconds": 90,
    }


def test_the_approved_assignments_are_the_defaults(approved: Allowlist) -> None:
    assert approved.default_assignments == {"single_model": VERSION_1, "seven_models": VERSION_2}
