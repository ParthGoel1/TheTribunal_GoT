"""Invented case content for tests. It contains no course material."""

import hashlib
import json
from pathlib import Path
from typing import Any

from app.case_assets import (
    ADVOCATE_SECTIONS,
    CHARGE_SHEET_SECTIONS,
    GUIDE_SECTIONS,
    JUDGE_SECTIONS,
)
from app.roles import ROLES


def _section(heading: str | None, **content: Any) -> dict[str, Any]:
    return {"heading": heading, "text": None, "items": [], "rows": []} | content


def _asset(label: str, title: str, sections: list[dict[str, Any]]) -> dict[str, Any]:
    return {"label": label, "title": title, "subtitle": "Synthetic", "sections": sections}


def synthetic_assets() -> dict[str, dict[str, Any]]:
    record = _section(None, rows=[["FIELD", "CASE RECORD"], ["Question", "Was the kettle moved?"]])
    sheet_sections = [record] + [
        _section(heading, items=[f"Synthetic entry for {heading} “ü”"])
        for heading in CHARGE_SHEET_SECTIONS
    ]
    assets = {
        "guide": _asset(
            "GUIDE",
            "Synthetic guide",
            [_section("Purpose", text="Testing")]
            + [_section(heading, items=[f"Synthetic {heading}"]) for heading in GUIDE_SECTIONS],
        ),
        "charge_sheet": _asset("SHEET", "The missing kettle", sheet_sections),
        "sources": _asset("SOURCES", "Synthetic sources", [_section("Origin", text="Invented")]),
    }
    for role in ROLES:
        headings = ADVOCATE_SECTIONS if role.kind == "advocate" else JUDGE_SECTIONS
        sections = [_section(heading, text=f"{role.id}: {heading}") for heading in headings]
        assets[role.id] = _asset("PROFILE", f"Synthetic {role.id}", sections)
    return assets


def write_case(directory: Path, assets: dict[str, dict[str, Any]] | None = None) -> Path:
    """Write asset files and a matching manifest; return the manifest path."""
    directory.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for asset_id, asset in (assets or synthetic_assets()).items():
        data = json.dumps(asset, ensure_ascii=False, indent=2).encode()
        (directory / f"{asset_id}.json").write_bytes(data)
        hashes[asset_id] = hashlib.sha256(data).hexdigest()
    manifest = directory.parent / f"{directory.name}-manifest.json"
    manifest.write_text(
        json.dumps({"case_id": "SYNTHETIC-1", "source_sha256": "0" * 64, "assets": hashes})
    )
    return manifest
