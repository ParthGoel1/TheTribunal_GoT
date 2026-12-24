"""FR-01: extraction keeps the source wording and refuses content it cannot place."""

import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from tools.extract_case import ExtractionError, extract

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def run(text: str, bold: bool = False) -> str:
    style = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r>{style}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(*runs: str, style: str = "", item: bool = False) -> str:
    props = f'<w:pStyle w:val="{style}"/>' if style else ""
    props += "<w:numPr/>" if item else ""
    return f"<w:p><w:pPr>{props}</w:pPr>{''.join(runs)}</w:p>"


def table(*rows: tuple[str, str]) -> str:
    cells = ("".join(f"<w:tc>{para(run(c))}</w:tc>" for c in row) for row in rows)
    return "<w:tbl>" + "".join(f"<w:tr>{row}</w:tr>" for row in cells) + "</w:tbl>"


def source(tmp_path: Path, *extra: str) -> Path:
    body = [
        para(run("COVER", bold=True)),
        para(run("HOW TO USE THIS PACK", bold=True)),
        para(run("Fair start"), style="Heading1"),
        para(
            run("What counts as ", bold=True),
            run("evidence  ", bold=True),
            run("Only "),
            run("agreed facts."),
        ),
        para(run("Required output"), style="Heading2"),
        para(run("Doubt:"), run(" one “what if”."), item=True),
        para(run("ASSET 01 · CHARGE SHEET", bold=True)),
        para(run("The kettle", bold=True)),
        para(run("Defendant: nobody")),
        table(("FIELD", "CASE RECORD"), ("Question", "Was it moved?")),
        para(run("ASSET 01 · CHARGE SHEET · CONTINUED", bold=True)),
        para(run("Open questions"), style="Heading2"),
        para(run("Who & why?"), item=True),
    ]
    for number in range(2, 9):
        kind = "ADVOCATE" if number < 6 else "JUDGE"
        body += [
            para(run(f"ASSET 0{number} · {kind} PROFILE", bold=True)),
            para(run(f"Participant {number}", bold=True)),
            para(run("Subtitle")),
            para(run("Task  ", bold=True), run("Argue.")),
        ]
    body += [
        para(run("SOURCES", bold=True)),
        para(run("Origins"), style="Heading1"),
        para(run("Reading"), style="Heading2"),
        para(f"<w:hyperlink>{run('A book')}</w:hyperlink>"),
        *extra,
    ]
    path = tmp_path / "pack.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{NS}"><w:body>{"".join(body)}</w:body></w:document>',
        )
    return path


def test_extracts_every_asset_with_exact_wording(tmp_path: Path) -> None:
    assets = extract(source(tmp_path))

    assert list(assets) == [
        "guide",
        "charge_sheet",
        "jon_snow",
        "tyrion_lannister",
        "daenerys_targaryen",
        "grey_worm",
        "judge_a",
        "judge_b",
        "judge_c",
        "sources",
    ]
    cover, evidence, output = assets["guide"]["sections"]
    assert cover["items"] == ["COVER"]
    assert (evidence["heading"], evidence["text"]) == (
        "What counts as evidence",
        "Only agreed facts.",
    )
    assert output["items"] == ["Doubt: one “what if”."]
    assert assets["charge_sheet"]["title"] == "The kettle"
    assert assets["charge_sheet"]["subtitle"] == "Defendant: nobody"
    assert assets["charge_sheet"]["sections"] == [
        {
            "heading": None,
            "text": None,
            "items": [],
            "rows": [["FIELD", "CASE RECORD"], ["Question", "Was it moved?"]],
        },
        {"heading": "Open questions", "text": None, "items": ["Who & why?"], "rows": []},
    ]
    assert assets["judge_c"]["title"] == "Participant 8"
    assert assets["sources"]["sections"][0]["items"] == ["A book"]


def test_is_deterministic(tmp_path: Path) -> None:
    path = source(tmp_path)
    assert json.dumps(extract(path)) == json.dumps(extract(path))


def test_rejects_an_unknown_asset(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="ASSET 09"):
        extract(source(tmp_path, para(run("ASSET 09 · JUDGE PROFILE", bold=True))))


def test_rejects_tracked_changes_rather_than_guessing(tmp_path: Path) -> None:
    changed = para(f"<w:ins>{run('Inserted')}</w:ins>")
    with pytest.raises(ExtractionError, match="tracked"):
        extract(source(tmp_path, changed))


def test_rejects_a_pack_with_a_missing_profile(tmp_path: Path) -> None:
    path = source(tmp_path)
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml").decode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", xml.replace("ASSET 08 · JUDGE PROFILE", "Other"))
    with pytest.raises(ExtractionError, match="judge_c"):
        extract(path)
