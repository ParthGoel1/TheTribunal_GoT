"""FR-02, FR-03, FR-10, NFR-03; AC-03, AC-27: usable models, and what their calls can cost."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.contracts import parse_advocate_result
from app.costs import CostRange, call_cost, trial_cost
from app.main import MODEL_ALLOWLIST
from app.model_config import Allowlist, AllowlistInvalid, RegisteredModel, load_allowlist
from app.pipeline import OUTPUT_SCHEMAS, ConfigurationInvalid, Settings
from app.prompts import ADVOCATES, JUDGES, Prompt, advocate_prompt, judge_prompt, retry_prompt
from app.roles import ROLES
from tests.models import REAL, paid_list, paid_model
from tests.test_pipeline import valid_reply

SETTINGS = Settings(max_output_tokens=2000)
ALL = [role.id for role in ROLES]


# Which models can be used


def test_a_complete_approved_model_is_usable() -> None:
    assert paid_model().problem is None


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"status": "proposed"}, "not_approved"),
        ({"status": "unavailable"}, "unavailable"),
        ({"pricing": None}, "unpriced"),
        ({"provider": None}, "no_provider"),
        ({"structured_output": False}, "incompatible"),
        ({"parameters": ["max_tokens", "temperature"]}, "incompatible"),
        ({"parameters": ["response_format", "structured_outputs"]}, "incompatible"),
        ({"max_output_tokens": 1000}, "incompatible"),
        ({"context_tokens": None}, "incompatible"),
        ({"max_output_tokens": None}, "incompatible"),
        # Reasoning beyond the output limit has no known maximum cost.
        ({"reasoning": {"effort": "low", "within_output_limit": False}}, "incompatible"),
        # The model could not be told how much to reason.
        ({"reasoning": {"effort": "low", "within_output_limit": True}}, "incompatible"),
    ],
)
def test_other_models_say_why_they_cannot_be_used(change: dict[str, Any], problem: str) -> None:
    assert paid_model(**change).problem == problem


def test_a_model_is_unusable_until_someone_approves_it() -> None:
    assert RegisteredModel(id="test/model", label="Test").problem == "not_approved"


def test_only_usable_models_are_offered_for_trials() -> None:
    models = list(paid_list().models)
    models[2] = paid_model(models[2].id, pricing=None)
    listed = Allowlist(version="1", synthetic=False, models=tuple(models))
    assert models[2].id not in listed.ids
    assert len(listed.ids) == 6


@pytest.mark.parametrize(
    "price", ["-0.1", "NaN", "Infinity", "", "free", None], ids=lambda value: repr(value)
)
def test_unusable_prices_are_rejected(price: Any) -> None:
    pricing = REAL["pricing"] | {"input_usd_per_million": price}
    with pytest.raises(ValidationError):
        paid_model(pricing=pricing)


def test_a_price_needs_the_date_it_was_checked() -> None:
    pricing = {name: value for name, value in REAL["pricing"].items() if name != "verified_on"}
    with pytest.raises(ValidationError):
        paid_model(pricing=pricing)


@pytest.mark.parametrize(
    "reasoning",
    [
        {"effort": "low", "max_tokens": 100, "within_output_limit": True},
        {"max_tokens": 2000, "within_output_limit": True},
    ],
    ids=["two settings", "no room for an answer"],
)
def test_contradictory_reasoning_settings_are_rejected(reasoning: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        paid_model(reasoning=reasoning)


def test_shipped_list_is_complete_but_invented() -> None:
    listed = load_allowlist(MODEL_ALLOWLIST)
    assert listed.synthetic is True
    assert all(model.problem is None for model in listed.models)
    assert all(model.provider.name == "Synthetic provider" for model in listed.models)


def test_repeated_identifiers_are_rejected_even_if_one_is_unusable(tmp_path: Path) -> None:
    data = json.loads(MODEL_ALLOWLIST.read_text())
    data["models"].append(data["models"][0] | {"status": "proposed"})
    path = tmp_path / "models.json"
    path.write_text(json.dumps(data))
    with pytest.raises(AllowlistInvalid):
        load_allowlist(path)


# One call. The prompt is 4,000 bytes long including its (empty) schema.

PROMPT = Prompt(system="s" * 3000, user="u" * 998)
NO_SCHEMA: dict[str, Any] = {}


def cost(**changes: Any) -> CostRange:
    return call_cost(paid_model(**changes), PROMPT, NO_SCHEMA, SETTINGS)


def test_cost_of_a_call() -> None:
    # Estimate: 4,000 bytes / 4 = 1,000 input tokens, and half of the output limit.
    assert cost().estimated == Decimal("0.00200000")
    # Maximum: 4,000 + 500 input tokens, and 2,000 + 50 output tokens.
    assert cost().maximum == Decimal("0.00508000")


def test_text_is_measured_in_bytes_because_a_token_never_covers_less_than_one() -> None:
    dense = Prompt(system="\u00e9" * 1500, user="u" * 998)  # Two bytes each.
    assert call_cost(paid_model(), dense, NO_SCHEMA, SETTINGS) == cost()


def test_reasoning_within_the_limit_is_not_counted_twice() -> None:
    parameters = [*REAL["parameters"], "reasoning"]
    reasoning = {"effort": "low", "within_output_limit": True}
    assert cost(parameters=parameters, reasoning=reasoning) == cost()


def test_reasoning_outside_the_limit_is_added() -> None:
    parameters = [*REAL["parameters"], "reasoning"]
    reasoning = {"max_tokens": 1000, "within_output_limit": False}
    added = cost(parameters=parameters, reasoning=reasoning).maximum - cost().maximum
    assert added == Decimal("0.00160000")


def test_the_dearest_applicable_rate_is_reserved() -> None:
    pricing = REAL["pricing"] | {
        "reasoning_usd_per_million": "3.20",
        "cache_write_usd_per_million": "0.80",
        "request_usd": "0.01",
    }
    # 4,500 × 0.80 + 2,050 × 3.20 per million, and the fee.
    assert cost(pricing=pricing).maximum == Decimal("0.02016000")
    assert cost(pricing=pricing).estimated == Decimal("0.01200000")


def test_a_models_own_output_limit_replaces_the_shared_one() -> None:
    assert cost(output_limit=4000).maximum - cost().maximum == Decimal("0.00320000")


def test_tiny_costs_are_rounded_up() -> None:
    pricing = REAL["pricing"] | {
        "input_usd_per_million": "0.000001",
        "output_usd_per_million": "0",
    }
    assert cost(pricing=pricing).estimated == Decimal("0.00000001")


# A whole trial


def trial(case, assignments: dict[str, str], listed: Allowlist, **settings: Any) -> CostRange:
    return trial_cost(case, assignments, listed.models, Settings(**settings))


OWN = {role: f"paid/{role}" for role in ALL}


def test_a_trial_covers_every_role_and_its_retry(case) -> None:
    listed = paid_list()
    whole = trial(case, OWN, listed)
    model = listed.models[0]

    # The most that seven roles with two attempts can cost, from prompts built as in a real trial.
    argument = json.loads(valid_reply("jon_snow"))
    argument["closing"] = "word " * 119 + "word"
    argument["doubt"] = "d" * (SETTINGS.max_output_tokens * 4 - 1200)
    arguments = {role.id: parse_advocate_result(json.dumps(argument)) for role in ADVOCATES}
    prompts = [advocate_prompt(case, role.id) for role in ADVOCATES]
    prompts += [judge_prompt(case, role.id, arguments) for role in JUDGES]
    schemas = [OUTPUT_SCHEMAS[role.kind] for role in ROLES]
    calls = [call_cost(model, p, s, SETTINGS) for p, s in zip(prompts, schemas, strict=True)]
    real = sum(2 * call.maximum for call in calls)
    assert real <= whole.maximum <= real * Decimal("1.2")
    assert 0 < whole.estimated < whole.maximum


def test_the_longest_retry_feedback_is_covered(case) -> None:
    from app.costs import RETRY_FEEDBACK_BYTES
    from app.issues import Issue

    issue = Issue("strongest_counterargument.statement", "x", "Must be a list; " * 8)
    prompt = advocate_prompt(case, "jon_snow")
    longer = retry_prompt(prompt, [issue] * 30)
    assert len(longer.system.encode()) - len(prompt.system.encode()) <= RETRY_FEEDBACK_BYTES


def test_each_role_is_priced_with_its_own_model(case) -> None:
    dear = REAL["pricing"] | {"output_usd_per_million": "100"}
    models = list(paid_list().models)
    models[-1] = paid_model(models[-1].id, pricing=dear)
    listed = Allowlist(version="1", synthetic=False, models=tuple(models))
    more = trial(case, OWN, listed).maximum - trial(case, OWN, paid_list()).maximum
    assert more == Decimal("0.40344000")  # Two attempts of 2,050 tokens at 98.40 more per million.


def test_both_versions_cost_the_same_with_the_same_prices(case) -> None:
    same = dict.fromkeys(ALL, "paid/jon_snow")
    assert trial(case, same, paid_list()) == trial(case, OWN, paid_list())


def test_a_model_that_cannot_hold_the_prompt_is_refused(case) -> None:
    with pytest.raises(ConfigurationInvalid) as caught:
        trial(case, OWN, paid_list(context_tokens=5000))
    assert {issue.code for issue in caught.value.issues} == {"context_too_small"}
    assert "assignments.judge_a" in {issue.path for issue in caught.value.issues}


def test_an_unusable_model_has_no_price(case) -> None:
    with pytest.raises(ConfigurationInvalid):
        trial(case, OWN, paid_list(pricing=None))
