"""What model calls are expected to cost, and how much to reserve for them.

The estimate is a rough guide for people. The reservation, called `maximum` in the code and the API,
decides whether a call may be sent. It is cautious, but it is no guarantee: it assumes that a token
covers at least one byte of text, that a provider adds little around the messages, stops writing
near the requested limit and charges the listed prices. docs/inference.md lists the assumptions.
Amounts are exact decimals, rounded up.
"""

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Any

from app.case_assets import Case
from app.issues import Issue
from app.journal import COST_STEP
from app.model_config import RegisteredModel
from app.pipeline import OUTPUT_SCHEMAS, ConfigurationInvalid, Settings
from app.prompts import ARGUMENTS_TEMPLATE, MAX_ATTEMPTS, Prompt, advocate_prompt, system_prompt
from app.roles import ROLES

MILLION = 1_000_000
# Typical English. Used only for the estimate, and to foresee how long an argument may get.
BYTES_PER_TOKEN = 4
# What a provider adds around the messages of one request.
OVERHEAD_TOKENS = 500
# OpenRouter's documentation shows an answer that ended two tokens after its limit.
OVERSHOOT_TOKENS = 50
# More than the ten problems of a retry prompt can take up.
RETRY_FEEDBACK_BYTES = 3000
# Role names and layout around one argument in a judge's prompt.
ARGUMENT_FRAME_BYTES = 1000


@dataclass(frozen=True)
class CostRange:
    estimated: Decimal
    # What is reserved. A provider could still charge more (see above).
    maximum: Decimal


def output_limit(model: RegisteredModel, settings: Settings) -> int:
    return model.output_limit or settings.max_output_tokens


def requested_settings(model: RegisteredModel | None, settings: Settings) -> dict[str, Any]:
    """What is asked of the provider. A model that has no temperature setting isn't sent one."""
    reasoning = {}
    if model and model.reasoning:
        reasoning = model.reasoning.model_dump(include={"effort", "max_tokens"}, exclude_none=True)
    adjustable = model is None or "temperature" in model.parameters
    return {
        "max_output_tokens": output_limit(model, settings) if model else settings.max_output_tokens,
        "temperature": settings.temperature if adjustable else None,
        "timeout_seconds": settings.timeout_seconds,
        "reasoning": reasoning or None,
        "provider": model.provider.slug if model and model.provider else None,
    }


def asked_alike(before: RegisteredModel | None, now: RegisteredModel | None) -> bool:
    """Whether the same model at the same provider would be asked with the same settings. Without
    both records nobody can tell. Prices and turns may differ, because no answer depends on them."""
    return (
        before is not None
        and now is not None
        and before.underlying_model == now.underlying_model
        and requested_settings(before, Settings()) == requested_settings(now, Settings())
    )


def call_cost(
    model: RegisteredModel, prompt: Prompt, schema: Mapping[str, Any], settings: Settings
) -> CostRange:
    """The cost of one attempt with exactly this prompt."""
    size = _bytes(prompt.system, prompt.user, json.dumps(schema))
    limit = output_limit(model, settings)
    return CostRange(_expected(model, size, limit), _most(model, size, limit))


def trial_cost(
    case: Case,
    assignments: Mapping[str, str],
    models: Collection[RegisteredModel],
    settings: Settings,
) -> CostRange:
    """The cost of a trial before any argument exists.

    Estimated: every role answers at once. Maximum: every role needs its retry. A judge's prompt
    can turn out longer than foreseen here, for example if an argument is full of symbols that are
    escaped. So each attempt is calculated and checked again with its real prompt.
    """
    usable = {model.id: model for model in models if model.problem is None}
    if missing := [role for role in ROLES if assignments.get(role.id) not in usable]:
        raise ConfigurationInvalid(
            tuple(
                Issue(f"assignments.{role.id}", "unapproved_model", "Choose an available model")
                for role in missing
            )
        )
    limits = {role.id: output_limit(usable[assignments[role.id]], settings) for role in ROLES}
    advocates = [role.id for role in ROLES if role.kind == "advocate"]
    likely_arguments = most_arguments = _bytes(ARGUMENTS_TEMPLATE)
    for role_id in advocates:
        likely_arguments += limits[role_id] * BYTES_PER_TOKEN // 2
        most_arguments += limits[role_id] * BYTES_PER_TOKEN + ARGUMENT_FRAME_BYTES

    estimated = maximum = Decimal(0)
    issues = []
    charge_sheet = advocate_prompt(case, advocates[0]).user
    for role in ROLES:
        model, limit = usable[assignments[role.id]], limits[role.id]
        fixed = _bytes(
            system_prompt(case, role.id), charge_sheet, json.dumps(OUTPUT_SCHEMAS[role.kind])
        )
        judge = role.kind == "judge"
        likely = fixed + (likely_arguments if judge else 0)
        most = fixed + (most_arguments if judge else 0) + RETRY_FEEDBACK_BYTES
        # Two bytes per token is already dense. A prompt that is still too long is only refused.
        if most // 2 + limit > (model.context_tokens or 0):
            message = "This model can’t hold the whole prompt"
            issues.append(Issue(f"assignments.{role.id}", "context_too_small", message))
        estimated += _expected(model, likely, limit)
        maximum += MAX_ATTEMPTS * _most(model, most, limit)
    if issues:
        raise ConfigurationInvalid(tuple(issues))
    return CostRange(estimated, maximum)


def _expected(model: RegisteredModel, size: int, limit: int) -> Decimal:
    pricing = model.pricing
    assert pricing is not None  # Callers use only models without a problem.
    tokens = -(-size // BYTES_PER_TOKEN)
    return _amount(
        tokens * pricing.input_usd_per_million + limit // 2 * pricing.output_usd_per_million,
        pricing.request_usd,
    )


def _most(model: RegisteredModel, size: int, limit: int) -> Decimal:
    pricing, reasoning = model.pricing, model.reasoning
    assert pricing is not None
    written = limit + OVERSHOOT_TOKENS
    if reasoning and not reasoning.within_output_limit:
        written += reasoning.max_tokens or 0
    # Reasoning is part of the output, so the dearer rate covers both without adding them up.
    writing = max(pricing.output_usd_per_million, pricing.reasoning_usd_per_million or 0)
    reading = max(pricing.input_usd_per_million, pricing.cache_write_usd_per_million or 0)
    return _amount((size + OVERHEAD_TOKENS) * reading + written * writing, pricing.request_usd)


def _amount(millionths: Decimal, fee: Decimal) -> Decimal:
    return (millionths / MILLION + fee).quantize(COST_STEP, rounding=ROUND_CEILING)


def _bytes(*texts: str) -> int:
    return sum(len(text.encode()) for text in texts)
