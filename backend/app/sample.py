"""An invented case and a fake model, used to exercise the pipeline before real models exist.

Nothing here is official case text or model output. Every sentence begins with "Sample".
"""

import json
from types import MappingProxyType

from app.case_assets import GUIDE_SECTIONS, Asset, Case, Section
from app.pipeline import ModelRequest, Reply
from app.roles import ROLES


def _asset(title: str, *headings: str) -> Asset:
    sections = tuple(
        Section(heading=heading, text="Sample text.", items=(), rows=()) for heading in headings
    )
    return Asset(label="SAMPLE", title=title, subtitle=None, sections=sections)


SAMPLE_CASE = Case(
    case_id="SAMPLE",
    source_sha256="0" * 64,
    guide=_asset("Sample guide", *GUIDE_SECTIONS),
    charge_sheet=_asset("Sample charge sheet", "Facts"),
    profiles=MappingProxyType(
        {role.id: _asset(f"Sample profile for {role.id}", "Task") for role in ROLES}
    ),
    sources=_asset("Sample sources", "Origin"),
    question="Sample question",
)


class SampleModel:
    """A fake model with fixed replies. It ignores the prompt and contacts nothing."""

    async def complete(self, request: ModelRequest) -> Reply:
        is_judge = request.role_id.startswith("judge_")
        content = _judgment(request.role_id) if is_judge else _argument()
        return Reply(text=json.dumps(content))


def _argument() -> dict[str, object]:
    return {
        "position": "Sample position. The advocate’s one-sentence answer will appear here.",
        "arguments": [
            {
                "point": f"Sample argument {number}.",
                "evidence": f"Sample evidence for argument {number}, taken from the charge sheet.",
            }
            for number in (1, 2, 3)
        ],
        "strongest_counterargument": {
            "statement": "Sample point from the other side.",
            "response": "Sample answer to that point.",
        },
        "doubt": "Sample doubt that could change the outcome.",
        "closing": "Sample closing statement of up to 120 words.",
    }


def _judgment(role_id: str) -> dict[str, object]:
    return {
        # Both verdicts appear so the layout can be checked. They carry no meaning.
        "verdict": "NOT JUSTIFIED" if role_id == "judge_b" else "JUSTIFIED",
        "main_principle": "Sample principle from this judge’s profile.",
        "reasons": [
            {
                "reason": f"Sample reason {number}.",
                "evidence": f"Sample facts supporting reason {number}.",
            }
            for number in (1, 2)
        ],
        "strongest_objection": {
            "statement": "Sample objection to this ruling.",
            "response": "Sample answer to the objection.",
        },
        "doubt": "Sample assumption that could reverse this verdict.",
    }
