"""Convert the private course pack (.docx) into private, structured case assets.

Wording is copied, never rewritten. Anything the parser cannot place is an error.

    uv run python -m tools.extract_case PACK.docx OUTPUT_DIR [--write-manifest]
"""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from app.case_assets import ASSET_IDS, load_case

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MANIFEST = Path(__file__).parent.parent / "app" / "case_manifest.json"
ASSET_HEADER = re.compile(r"ASSET (\d\d) · (?:CHARGE SHEET|ADVOCATE PROFILE|JUDGE PROFILE)")
CONTINUED = " · CONTINUED"
NUMBERED_IDS = dict(zip((f"{n:02}" for n in range(1, 9)), ASSET_IDS[1:-1], strict=True))
UNSUPPORTED = {"ins", "del", "moveFrom", "moveTo", "txbxContent", "sdt"}


class ExtractionError(Exception):
    """The source contains something that cannot be extracted faithfully."""


def extract(source: Path) -> dict[str, dict[str, Any]]:
    with zipfile.ZipFile(source) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml")).find(f"{W}body")
    if body is None:
        raise ExtractionError("Document has no body")
    if any(element.tag.removeprefix(W) in UNSUPPORTED for element in body.iter()):
        raise ExtractionError("Document has tracked changes or embedded containers")

    assets: dict[str, dict[str, Any]] = {}
    current = _start(assets, "guide", "")
    current["sections"].append(_section(None))

    for element in body:
        if element.tag == f"{W}tbl":
            _last_section(current)["rows"] = _table_rows(element)
            continue
        text = _text(element)
        if not text:
            continue
        label, rest = _split_label(element)
        style = element.find(f"{W}pPr/{W}pStyle")
        style_name = style.get(f"{W}val") if style is not None else None
        is_header = bool(label) and not rest

        if is_header and text.endswith(CONTINUED):
            continue  # Repeated page header, not content.
        if is_header and (match := ASSET_HEADER.fullmatch(text)):
            if match[1] not in NUMBERED_IDS:
                raise ExtractionError(f"Unknown asset: {text}")
            current = _start(assets, NUMBERED_IDS[match[1]], text)
        elif is_header and text == "SOURCES":
            current = _start(assets, "sources", text)
        elif is_header and text == "HOW TO USE THIS PACK":
            current["label"] = text
        elif style_name == "Heading1" or (current["label"] and not current["title"]):
            current["title"] = text
        elif style_name == "Heading2":
            current["sections"].append(_section(text))
        elif element.find(f"{W}pPr/{W}numPr") is not None:
            _last_section(current)["items"].append(text)
        elif label and rest:
            current["sections"].append(_section(label) | {"text": rest})
        elif not current["sections"] and current["subtitle"] is None:
            current["subtitle"] = text
        else:
            _last_section(current)["items"].append(text)

    missing = [asset_id for asset_id in ASSET_IDS if asset_id not in assets]
    if missing:
        raise ExtractionError(f"Source lacks assets: {', '.join(missing)}")
    return {asset_id: assets[asset_id] for asset_id in ASSET_IDS}


def _start(assets: dict[str, dict[str, Any]], asset_id: str, label: str) -> dict[str, Any]:
    if asset_id in assets:
        raise ExtractionError(f"Asset appears twice: {asset_id}")
    assets[asset_id] = {"label": label, "title": "", "subtitle": None, "sections": []}
    return assets[asset_id]


def _section(heading: str | None) -> dict[str, Any]:
    return {"heading": heading, "text": None, "items": [], "rows": []}


def _last_section(asset: dict[str, Any]) -> dict[str, Any]:
    if not asset["sections"]:
        asset["sections"].append(_section(None))
    return asset["sections"][-1]


def _run_text(run: ElementTree.Element) -> str:
    marks = {f"{W}tab": "\t", f"{W}br": "\n"}
    return "".join(
        (child.text or "") if child.tag == f"{W}t" else marks.get(child.tag, "") for child in run
    )


def _text(element: ElementTree.Element) -> str:
    return "".join(_run_text(run) for run in element.iter(f"{W}r")).strip()


def _split_label(paragraph: ElementTree.Element) -> tuple[str, str]:
    """Split a paragraph into its leading bold label and the remaining text."""
    label, rest = "", ""
    for run in paragraph.iter(f"{W}r"):
        if not rest and run.find(f"{W}rPr/{W}b") is not None:
            label += _run_text(run)
        else:
            rest += _run_text(run)
    return label.strip(), rest.strip()


def _table_rows(table: ElementTree.Element) -> list[list[str]]:
    return [[_text(cell) for cell in row.iter(f"{W}tc")] for row in table.iter(f"{W}tr")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--write-manifest", action="store_true", help="approve a new source")
    options = parser.parse_args()

    options.output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for asset_id, asset in extract(options.source).items():
        data = (json.dumps(asset, ensure_ascii=False, indent=2) + "\n").encode()
        (options.output / f"{asset_id}.json").write_bytes(data)
        hashes[asset_id] = hashlib.sha256(data).hexdigest()

    if options.write_manifest:
        manifest = {
            "case_id": "TRB-JS-001",
            "source_sha256": hashlib.sha256(options.source.read_bytes()).hexdigest(),
            "assets": hashes,
        }
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")

    case = load_case(options.output, MANIFEST)
    print(f"Verified {case.case_id}: charge sheet and {len(case.profiles)} profiles")


if __name__ == "__main__":
    main()
