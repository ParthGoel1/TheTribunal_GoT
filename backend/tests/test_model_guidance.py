"""FR-04, DEC-90: the wording that readers see for each approved model."""

import json
from pathlib import Path

from app.live import LIVE_MODELS
from app.model_config import load_allowlist

WORDING = Path(__file__).parents[2] / "frontend/src/model-wording.json"


def test_every_approved_model_has_a_name_and_one_short_sentence() -> None:
    wording = json.loads(WORDING.read_text())

    assert set(wording) == set(load_allowlist(LIVE_MODELS).ids)
    assert len({entry["name"] for entry in wording.values()}) == len(wording)
    for entry in wording.values():
        assert set(entry) == {"name", "about"}
        assert 10 <= len(entry["about"].split()) <= 20
        assert entry["about"].count(". ") <= 1 and entry["about"].endswith(".")
