"""Immutable snapshots addressed by the SHA-256 of their exact content."""

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Self

from app import prompts
from app.case_assets import Asset, Case, find_question
from app.pipeline import OUTPUT_SCHEMAS, Settings
from app.roles import ROLES


class SnapshotCorrupted(Exception):
    """Snapshot content does not match its hash."""


@dataclass(frozen=True)
class Snapshot:
    content_hash: str
    content: bytes

    def __post_init__(self) -> None:
        if hashlib.sha256(self.content).hexdigest() != self.content_hash:
            raise SnapshotCorrupted("Snapshot content does not match its hash")

    @classmethod
    def restore(cls, content_hash: str, content: bytes) -> Self:
        """Rebuild a stored snapshot, verifying that it is unchanged."""
        return cls(content_hash=content_hash, content=content)


def snapshot_case(case: Case) -> Snapshot:
    return _snapshot(_case_payload(case))


def snapshot_trial(case: Case, settings: Settings) -> Snapshot:
    """Capture everything needed to rebuild a trial's requests, apart from its models."""
    return _snapshot(
        {
            "format": 2,
            "case": _case_payload(case),
            "system_prompts": {role.id: prompts.system_prompt(case, role.id) for role in ROLES},
            "user_templates": {
                "charge_sheet": prompts.CHARGE_SHEET_TEMPLATE,
                "advocate_arguments": prompts.ARGUMENTS_TEMPLATE,
            },
            "retry_template": prompts.RETRY_TEMPLATE,
            "max_attempts": prompts.MAX_ATTEMPTS,
            "output_schemas": OUTPUT_SCHEMAS,
            "settings": settings.model_dump(mode="json"),
        }
    )


@dataclass(frozen=True)
class SnapshotVersions:
    """A hash for each part of a trial's snapshot, to say what differs between two of them.

    None for a part that the snapshot doesn't contain. The prompts quote the profiles, so a changed
    profile changes them too. The settings leave out the schedule (see `SCHEDULING`).
    """

    case: str
    prompts: str | None
    output_format: str | None
    settings: str | None


# When calls are sent, and until when. This decides how long a trial takes and whether it copes with
# a busy service, but not what anyone is asked. Migration 0009 has the same list. The timeout of one
# call isn't here, because it is one of the requested settings of a call.
SCHEDULING = (
    "concurrency",
    "retry_delay_seconds",
    "rate_limit_delay_seconds",
    "max_retry_after_seconds",
    "deadline_seconds",
)
PROMPT_PARTS = ("system_prompts", "user_templates", "retry_template", "max_attempts")


def snapshot_versions(snapshot: Snapshot) -> SnapshotVersions:
    payload = _without_schedule(snapshot)

    def version(*names: str) -> str | None:
        if any(name not in payload for name in names):
            return None
        return _snapshot({name: payload[name] for name in names}).content_hash

    return SnapshotVersions(
        case=_snapshot(payload.get("case", payload)).content_hash,
        prompts=version(*PROMPT_PARTS),
        output_format=version("output_schemas"),
        settings=version("settings"),
    )


def snapshots_agree(one: Snapshot, other: Snapshot) -> bool:
    """Whether two trials asked the same questions in the same way, whatever their schedules were.

    Only what is known not to matter is left out, so any other difference counts."""
    return one == other or _without_schedule(one) == _without_schedule(other)


def snapshot_schedule(snapshot: Snapshot) -> dict[str, float | None]:
    """The settings that `snapshots_agree` leaves out. None for one that isn't on record."""
    settings = json.loads(snapshot.content).get("settings", {})
    return {name: settings.get(name) for name in SCHEDULING}


def _without_schedule(snapshot: Snapshot) -> dict[str, Any]:
    payload = json.loads(snapshot.content)
    if "settings" in payload:
        kept = {name: v for name, v in payload["settings"].items() if name not in SCHEDULING}
        payload["settings"] = kept
    return payload


def restore_case(snapshot: Snapshot) -> Case:
    """The case exactly as a snapshot of it, or of a trial, recorded it."""
    payload = json.loads(snapshot.content)
    payload = payload.get("case", payload)
    charge_sheet = Asset.model_validate(payload["charge_sheet"])
    return Case(
        case_id=payload["case_id"],
        source_sha256=payload["source_sha256"],
        guide=Asset.model_validate(payload["guide"]),
        charge_sheet=charge_sheet,
        profiles={
            profile["role_id"]: Asset.model_validate(profile["asset"])
            for profile in payload["profiles"]
        },
        sources=Asset.model_validate(payload["sources"]),
        question=find_question(charge_sheet),
    )


def _snapshot(payload: dict[str, Any]) -> Snapshot:
    # Canonical form: sorted keys, no optional whitespace, original characters.
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    content = text.encode()
    return Snapshot(content_hash=hashlib.sha256(content).hexdigest(), content=content)


def _case_payload(case: Case) -> dict[str, Any]:
    return {
        "format": 1,
        "case_id": case.case_id,
        "source_sha256": case.source_sha256,
        "guide": case.guide.model_dump(mode="json"),
        "charge_sheet": case.charge_sheet.model_dump(mode="json"),
        "profiles": [
            {
                "role_id": role.id,
                "kind": role.kind,
                "side": role.side,
                "asset": case.profiles[role.id].model_dump(mode="json"),
            }
            for role in ROLES
        ],
        "sources": case.sources.model_dump(mode="json"),
    }
