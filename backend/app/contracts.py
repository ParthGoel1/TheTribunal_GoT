"""Structural contracts for model output.

Passing validation means only that a response has the required shape. It says nothing about
whether the response is true, fair, grounded in the case or philosophically sound; people
assess that separately (see docs/contracts.md).
"""

import json
import re
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import PydanticCustomError

from app.issues import Issue

CLOSING_WORD_LIMIT = 120
_WORD_BREAK = re.compile(r"[\s\u2013\u2014]+")


def count_words(text: str) -> int:
    """Count pieces between whitespace, en dashes or em dashes that hold a letter or digit.

    Hyphenated words and contractions count once; punctuation on its own is not counted.
    """
    return sum(any(map(str.isalnum, piece)) for piece in _WORD_BREAK.split(text))


def _require_words(text: str) -> str:
    if "\x00" in text:
        # PostgreSQL cannot store a null character.
        raise PydanticCustomError("null_character", "Must not contain a null character")
    if count_words(text) == 0:
        raise PydanticCustomError("blank", "Must contain text")
    return text


def _limit_closing(text: str) -> str:
    if (words := count_words(text)) > CLOSING_WORD_LIMIT:
        raise PydanticCustomError(
            "closing_too_long",
            "Must be {limit} words or fewer; it has {words}",
            {"limit": CLOSING_WORD_LIMIT, "words": words},
        )
    return text


Text = Annotated[str, AfterValidator(_require_words)]


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Argument(_Contract):
    point: Text
    evidence: Text


class Reason(_Contract):
    reason: Text
    evidence: Text


class Rebuttal(_Contract):
    statement: Text
    response: Text


class AdvocateResult(_Contract):
    position: Text
    arguments: Annotated[tuple[Argument, ...], Field(min_length=3, max_length=3)]
    strongest_counterargument: Rebuttal
    doubt: Text
    closing: Annotated[Text, AfterValidator(_limit_closing)]


class JudgeResult(_Contract):
    verdict: Literal["JUSTIFIED", "NOT JUSTIFIED"]
    main_principle: Text
    reasons: Annotated[tuple[Reason, ...], Field(min_length=2)]
    strongest_objection: Rebuttal
    doubt: Text


_ITEM_COUNTS: dict[str, tuple[Callable[[int], bool], str]] = {
    "arguments": (lambda count: count == 3, "exactly 3"),
    "reasons": (lambda count: count >= 2, "at least 2"),
}


class OutputInvalid(Exception):
    """A response breaks its contract or was cut off. Issues never repeat the response's own
    text, so they can safely be sent back to the model as retry feedback."""

    def __init__(self, issues: tuple[Issue, ...], truncated: bool = False) -> None:
        super().__init__(f"Output does not meet its contract ({len(issues)} issues)")
        self.issues = issues
        self.truncated = truncated

    @property
    def category(self) -> Literal["truncated", "invalid_json", "invalid_output"]:
        """Whether it is complete, whether it is JSON at all, or JSON that breaks the contract."""
        if self.truncated:
            return "truncated"
        broken = any(issue.code == "invalid_json" for issue in self.issues)
        return "invalid_json" if broken else "invalid_output"


# The finish reason of a response that reached its output limit.
TRUNCATED = "length"


def check_response[T](parse: Callable[[str], T], raw: str, finish_reason: str | None) -> T:
    """Parse a response that is known not to be cut off.

    A response that reached its limit is refused even if it happens to parse: the provider says
    that the model had more to write. Everything that accepts new results must use this.
    """
    if finish_reason != TRUNCATED:
        return parse(raw)
    try:
        parse(raw)
    except OutputInvalid as error:
        raise OutputInvalid(error.issues, truncated=True) from None
    raise OutputInvalid((), truncated=True)


def parse_advocate_result(raw: str) -> AdvocateResult:
    return _parse(AdvocateResult, raw)


def parse_judge_result(raw: str) -> JudgeResult:
    return _parse(JudgeResult, raw)


class _RepeatedField(ValueError):
    pass


def _reject_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise _RepeatedField
    return fields


def _reject_constant(_: str) -> None:
    raise ValueError("Not valid JSON")


def _parse[T: BaseModel](contract: type[T], raw: str) -> T:
    try:
        data = json.loads(raw, object_pairs_hook=_reject_repeats, parse_constant=_reject_constant)
    except _RepeatedField:
        raise OutputInvalid((_issue((), "repeated_field"),)) from None
    except (ValueError, RecursionError):
        raise OutputInvalid((_issue((), "json_invalid"),)) from None
    try:
        return contract.model_validate_json(raw)
    except ValidationError as error:
        # Pydantic counts only the items that passed, which would misreport a list containing
        # one bad item as too short. Count what was actually supplied instead.
        issues = _count_issues(contract, data) + [
            _issue(item["loc"], item["type"], item["msg"])
            for item in error.errors(include_input=False, include_url=False)
            if item["type"] not in {"too_short", "too_long"}
        ]
        raise OutputInvalid(tuple(dict.fromkeys(issues))) from None


def _count_issues(contract: type[BaseModel], data: Any) -> list[Issue]:
    issues = []
    for field, (accepted, required) in _ITEM_COUNTS.items():
        items = data.get(field) if isinstance(data, dict) else None
        if field in contract.model_fields and isinstance(items, list) and not accepted(len(items)):
            message = f"Must have {required} items; it has {len(items)}"
            issues.append(Issue(field, "wrong_count", message))
    return issues


def _issue(location: tuple[int | str, ...], kind: str, message: str = "") -> Issue:
    match kind:
        case "extra_forbidden":
            # The last part is a name chosen by the model, so report only its parent.
            return Issue(
                _path(location[:-1]),
                "unexpected_field",
                "Remove every field that is not part of the required format",
            )
        case "missing":
            return Issue(_path(location), "missing", "This field is required")
        case "blank":
            return Issue(_path(location), "blank", message)
        case "null_character":
            return Issue(_path(location), "invalid_character", message)
        case "closing_too_long":
            return Issue(_path(location), "too_long", message)
        case "literal_error":
            return Issue(
                _path(location),
                "invalid_choice",
                "Must be exactly JUSTIFIED or NOT JUSTIFIED, with no other text",
            )
        case "repeated_field":
            return Issue(_path(location), "repeated_field", "Each field may appear only once")
        case "json_invalid":
            return Issue(
                "", "invalid_json", "Must be one valid JSON object with no surrounding text"
            )
        case _:
            return Issue(_path(location), "wrong_type", _type_message(kind))


def _type_message(kind: str) -> str:
    if kind.startswith("string"):
        return "Must be text"
    if kind.startswith("tuple"):
        return "Must be a list"
    return "Must be a JSON object"


def _path(location: tuple[int | str, ...]) -> str:
    path = ""
    for part in location:
        path += f"[{part}]" if isinstance(part, int) else f".{part}" if path else part
    return path
