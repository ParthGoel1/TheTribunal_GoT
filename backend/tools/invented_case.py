"""A readable invented case for live tests. It contains no course material.

The official case may not be sent to a provider without the owner's separate permission.
"""

from types import MappingProxyType

from app.case_assets import Asset, Case, Section
from app.contracts import AdvocateResult, Argument, Rebuttal
from app.roles import ROLES


def _section(heading: str, text: str | None = None, *items: str) -> Section:
    return Section(heading=heading, text=text, items=items, rows=())


def _asset(title: str, *sections: Section) -> Asset:
    return Asset(label="INVENTED", title=title, subtitle=None, sections=sections)


_DEFENCE = "Argue that Ranger Ode was right to shoot the bull."
_PROSECUTION = "Argue that Ranger Ode was wrong to shoot the bull."
_TASKS = {
    "jon_snow": f"{_DEFENCE} Speak as a colleague who has faced similar choices.",
    "tyrion_lannister": f"{_DEFENCE} Speak as a planner who weighs risks to many people.",
    "daenerys_targaryen": f"{_PROSECUTION} Speak for the animal and those who protected it.",
    "grey_worm": f"{_PROSECUTION} Speak as a guard who believes in following orders.",
    "judge_a": "Judge by duties: could everyone act on the rule that Ode followed?",
    "judge_b": "Judge by consequences: which choice was likely to cause the least harm?",
    "judge_c": "Judge by responsibility: how should someone alone with power answer for its use?",
}

INVENTED_CASE = Case(
    case_id="INVENTED-LIVE-TEST",
    source_sha256="0" * 64,
    guide=_asset(
        "Guide to an invented case",
        _section("What counts as evidence", "Use only the numbered facts of the charge sheet."),
        _section(
            "Required advocate output",
            "A position, three arguments with evidence, the strongest counterargument with your"
            " answer, one doubt, and a short closing statement.",
        ),
        _section(
            "Required judge output",
            "A verdict, your main principle, at least two reasons with evidence, the strongest"
            " objection with your answer, and one doubt.",
        ),
    ),
    charge_sheet=_asset(
        "The bull at Marrow Ford",
        _section("Question", "Was Ranger Ode justified in shooting the bull elephant?"),
        _section(
            "Facts",
            None,
            "1. An old bull elephant walked towards the village of Marrow Ford at dusk.",
            "2. Two days earlier it had crushed an empty hut. Nobody had been hurt.",
            "3. Sixty villagers were still crossing the only bridge to leave.",
            "4. Ode, alone on duty, had one tranquilliser dart. It takes ten minutes to work.",
            "5. Ode judged that the bull would reach the bridge in about six minutes.",
            "6. The reserve's rules require a call to the warden before lethal force. The radio"
            " had failed that afternoon.",
            "7. Ode fired one warning shot. The bull stopped, then walked on.",
            "8. Ode shot the bull. It died at once.",
        ),
    ),
    profiles=MappingProxyType(
        {role.id: _asset("Your part", _section("Task", _TASKS[role.id])) for role in ROLES}
    ),
    sources=_asset("Sources", _section("Origin", "Invented for technical tests.")),
    question="Was Ranger Ode justified in shooting the bull elephant?",
)


def _argument(
    position: str, points: tuple[tuple[str, str], ...], objection: str, response: str, doubt: str
) -> AdvocateResult:
    return AdvocateResult(
        position=position,
        arguments=tuple(Argument(point=point, evidence=fact) for point, fact in points),
        strongest_counterargument=Rebuttal(statement=objection, response=response),
        doubt=doubt,
        closing=f"{position} The facts known at dusk support this.",
    )


_FOR = (
    ("Sixty people were in danger.", "Fact 3: they were still on the only bridge."),
    ("The dart was too slow.", "Facts 4 and 5: ten minutes to work, six minutes left."),
    ("Ode tried a warning first.", "Fact 7: the bull stopped, then walked on."),
)
_AGAINST = (
    ("The bull had hurt nobody.", "Fact 2: it had crushed only an empty hut."),
    ("The rules required the warden's consent.", "Fact 6: lethal force needs a call."),
    ("The warning had some effect.", "Fact 7: the bull stopped, so another might have worked."),
)
# What the four advocates could have said, so that a judge can be tested alone.
INVENTED_ARGUMENTS = {
    "jon_snow": _argument(
        "Ode was right, because no safer choice was left.",
        _FOR,
        "A second warning shot was possible.",
        "It would have used time that the villagers needed.",
        "The bull might have turned away by itself.",
    ),
    "tyrion_lannister": _argument(
        "Ode was right, because the likely loss of life was far greater.",
        _FOR,
        "Six minutes was only an estimate.",
        "A careful person plans for the likely case.",
        "Nobody knows how quickly the bridge would have emptied.",
    ),
    "daenerys_targaryen": _argument(
        "Ode was wrong, because the bull had not attacked anyone.",
        _AGAINST,
        "Sixty people were on the bridge.",
        "Their danger was predicted, not certain.",
        "The bull did keep walking after the warning.",
    ),
    "grey_worm": _argument(
        "Ode was wrong, because one person broke the rule that limits lethal force.",
        _AGAINST,
        "The radio had failed.",
        "A broken radio calls for more restraint, not less.",
        "The rules may not have foreseen such a case.",
    ),
}
