"""Immutable snapshots addressed by the SHA-256 of their exact content."""

import hashlib
import json
from dataclasses import dataclass
from typing import Self

from app.case_assets import Case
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
    payload = {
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
    # Canonical form: sorted keys, no optional whitespace, original characters.
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    content = text.encode()
    return Snapshot(content_hash=hashlib.sha256(content).hexdigest(), content=content)
