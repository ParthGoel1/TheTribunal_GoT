"""AC-01 against the real private assets. Skipped where they are not installed."""

from pathlib import Path

import pytest

from app.case_assets import load_case
from app.main import CASE_MANIFEST
from app.prompts import advocate_prompt, render_asset, system_prompt
from app.roles import ROLES

PRIVATE_CASE = Path(__file__).parents[2] / "private-assets" / "trb-js-001"


needs_private_case = pytest.mark.skipif(
    not PRIVATE_CASE.is_dir(), reason="private case assets are not installed"
)


@needs_private_case
def test_installed_case_matches_the_approved_manifest() -> None:
    case = load_case(PRIVATE_CASE, CASE_MANIFEST)
    assert case.case_id == "TRB-JS-001"
    assert len(case.profiles) == 7


@needs_private_case
def test_official_wording_reaches_the_prompts_unchanged() -> None:
    case = load_case(PRIVATE_CASE, CASE_MANIFEST)
    assert render_asset(case.charge_sheet) in advocate_prompt(case, "jon_snow").user
    for role in ROLES:
        prompt = system_prompt(case, role.id)
        required = [s for s in case.guide.sections if s.heading == f"Required {role.kind} output"]
        official = [(case.profiles[role.id].sections), required]
        for section in [section for group in official for section in group]:
            cells = [cell for row in section.rows for cell in row]
            texts = [section.heading, section.text, *section.items, *cells]
            assert [text for text in texts if text and text not in prompt] == []
