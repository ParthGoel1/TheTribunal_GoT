"""Invented paid models for offline tests. No provider offers them, and no client can reach them."""

from typing import Any

from app.model_config import Allowlist, RegisteredModel
from app.roles import ROLES

REAL = {
    "status": "approved",
    "provider": {"slug": "test-provider", "name": "Test Provider"},
    "pricing": {
        "input_usd_per_million": "0.40",
        "output_usd_per_million": "1.60",
        "verified_on": "2026-12-28",
    },
    "context_tokens": 128_000,
    "max_output_tokens": 16_000,
    "structured_output": True,
    "parameters": ["max_tokens", "response_format", "structured_outputs", "temperature"],
}


def paid_model(name: str = "test/model", **changes: Any) -> RegisteredModel:
    own = {"id": name, "label": name, "underlying_model": name}
    return RegisteredModel.model_validate(own | REAL | changes)


def paid_list(**changes: Any) -> Allowlist:
    models = tuple(paid_model(f"paid/{role.id}", **changes) for role in ROLES)
    return Allowlist(version="paid-test", synthetic=False, models=models)
