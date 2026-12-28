"""Decides whether real, paid models can be used at all. They can't unless everything is in place.

A key alone does nothing. Someone also has to switch live inference on, and models must have been
approved in LIVE_MODELS, which doesn't exist until the owner chooses them. A budget is needed as
well; PostgreSQL checks that for each trial and each call.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.model_config import Allowlist, AllowlistInvalid, load_allowlist
from app.openrouter import OpenRouterClient
from app.pipeline import ModelClient

LIVE_MODELS = Path(__file__).parent / "live_models.json"
SWITCH, KEY, DATABASE = "TRIBUNAL_LIVE_INFERENCE", "OPENROUTER_API_KEY", "TRIBUNAL_DATABASE_URL"


class LiveInferenceMisconfigured(Exception):
    """Live inference was asked for but isn't complete. The app must not start half-ready."""


@dataclass(frozen=True)
class LiveInference:
    allowlist: Allowlist
    client: ModelClient


def load_live(settings: Mapping[str, str], models: Path = LIVE_MODELS) -> LiveInference | None:
    """None if live inference is off, which is the default."""
    switch = settings.get(SWITCH, "")
    if switch in {"", "disabled", "false", "0"}:
        return None
    if switch != "enabled":
        raise LiveInferenceMisconfigured(f"{SWITCH} must be 'enabled' or 'disabled'")
    for name in (KEY, DATABASE):
        if not settings.get(name, "").strip():
            raise LiveInferenceMisconfigured(f"Live inference needs {name}")
    try:
        allowlist = load_allowlist(models)
    except AllowlistInvalid as error:
        raise LiveInferenceMisconfigured("There is no usable list of real models") from error
    if allowlist.synthetic or not allowlist.ids:
        raise LiveInferenceMisconfigured("No real model has been approved")
    try:
        client = OpenRouterClient(settings[KEY], allowlist.models)
    except ValueError as error:
        raise LiveInferenceMisconfigured(str(error)) from None
    return LiveInference(allowlist, client)
