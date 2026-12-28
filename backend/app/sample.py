"""An invented case and a fake model, used to exercise the pipeline before real models exist.

Nothing here is official case text or model output. Every sentence begins with "Sample".
"""

import asyncio
import json
from collections import Counter
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Literal
from uuid import UUID

from app.case_assets import GUIDE_SECTIONS, Asset, Case, Section
from app.contracts import AdvocateResult, parse_advocate_result
from app.journal import MemoryJournal, RecoverySource, Reply, TrialResult
from app.model_config import Mode, configuration_issues
from app.pipeline import (
    ConfigurationInvalid,
    ModelError,
    ModelRequest,
    OutcomeUnknown,
    Settings,
    conduct_trial,
)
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


Scenario = Literal[
    "completed",
    "retried",
    "in_progress",
    "recovered",
    "advocate_failed",
    "judge_failed",
    "outcome_unknown",
]
# What the fake model can be asked to do in a stored trial.
Behavior = Literal["completed", "retried", "advocate_failed", "judge_failed", "outcome_unknown"]
# What goes wrong for each role, one entry per attempt. Every other attempt succeeds.
_PROBLEMS: Mapping[Scenario, Mapping[str, tuple[str, ...]]] = {
    "completed": {},
    "retried": {"tyrion_lannister": ("invalid",), "judge_b": ("refused",)},
    "in_progress": {"tyrion_lannister": ("invalid", "stall"), "grey_worm": ("stall",)},
    "recovered": {"grey_worm": ("refused", "refused")},
    "advocate_failed": {"daenerys_targaryen": ("invalid", "invalid")},
    "judge_failed": {"judge_c": ("refused", "invalid")},
    "outcome_unknown": {"jon_snow": ("lost",)},
}


class SampleModel:
    """A fake model with fixed replies. It ignores the prompt and contacts nothing.

    With `seconds`, it takes about that long to answer, and not equally long for every role."""

    def __init__(self, scenario: Scenario = "completed", seconds: float = 0) -> None:
        self.seconds = seconds
        self.problems = _PROBLEMS[scenario]
        self.stalls = sum(problems.count("stall") for problems in self.problems.values())
        self.asked: Counter[str] = Counter()
        self.stalled = asyncio.Event()

    async def complete(self, request: ModelRequest) -> Reply:
        problems = self.problems.get(request.role_id, ())
        attempt = self.asked[request.role_id]
        self.asked[request.role_id] += 1
        place = [role.id for role in ROLES].index(request.role_id)
        await asyncio.sleep(self.seconds * (1 + place % 4 / 2))
        match problems[attempt] if attempt < len(problems) else None:
            case "invalid":
                text = '{"doubt": "Sample reply with missing parts."}'
                return Reply(text=text, finish_reason="stop")
            case "refused":
                raise ModelError("Sample refusal")
            case "lost":
                raise OutcomeUnknown("Sample lost connection")
            case "stall":
                self.stalls -= 1
                if self.stalls == 0:
                    self.stalled.set()
                await asyncio.Event().wait()
        is_judge = request.role_id.startswith("judge_")
        content = _judgment(request.role_id) if is_judge else _argument()
        return Reply(text=json.dumps(content), finish_reason="stop")


async def run_sample(
    mode: Mode, assignments: Mapping[str, str], approved: Collection[str], scenario: Scenario
) -> TrialResult:
    """Run the real pipeline on the invented case. Nothing is stored."""
    if issues := configuration_issues(mode, assignments, approved):
        raise ConfigurationInvalid(issues)
    model = SampleModel(scenario)
    earlier = {"grey_worm": _earlier_argument(assignments["grey_worm"])}
    journal = MemoryJournal(mode, assignments, earlier if scenario == "recovered" else None)
    settings = Settings(retry_delay_seconds=0)
    trial = asyncio.create_task(conduct_trial(SAMPLE_CASE, assignments, model, settings, journal))
    if scenario == "in_progress":
        # Look at the trial while two advocates are still working, then abandon it.
        await model.stalled.wait()
        trial.cancel()
    else:
        await trial
    return journal.trial


def _earlier_argument(model: str) -> tuple[AdvocateResult, RecoverySource]:
    source = RecoverySource(
        trial_id=UUID(int=1),
        attempt_id=UUID(int=2),
        attempt_number=1,
        model=model,
        returned_model=None,
        completed_at=datetime(2026, 1, 1, 12, tzinfo=UTC),
    )
    return parse_advocate_result(json.dumps(_argument())), source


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
