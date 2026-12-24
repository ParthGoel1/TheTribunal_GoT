"""AC-01 against the real private assets. Skipped where they are not installed."""

from pathlib import Path

import pytest

from app.case_assets import load_case
from app.main import CASE_MANIFEST

PRIVATE_CASE = Path(__file__).parents[2] / "private-assets" / "trb-js-001"


@pytest.mark.skipif(not PRIVATE_CASE.is_dir(), reason="private case assets are not installed")
def test_installed_case_matches_the_approved_manifest() -> None:
    case = load_case(PRIVATE_CASE, CASE_MANIFEST)
    assert case.case_id == "TRB-JS-001"
    assert len(case.profiles) == 7
