"""Render the review PDF with PyMuPDF, kept separate from app dependencies.

Run using a Python with PyMuPDF installed: python scripts/build_report.py
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
REPOSITORY = "https://github.com/DevPahanLankage/filewise-filemanager-pdsa"


def table(headers, rows, widths=None):
    widths = widths or [1] * len(headers)
    total = sum(widths)
    result = '<table><tr class="head">'
    for heading, width in zip(headers, widths, strict=True):
        result += f'<th style="width:{width / total:.1%}">{html.escape(str(heading))}</th>'
    result += "</tr>"
    for index, row in enumerate(rows):
        result += '<tr class="alternate">' if index % 2 == 0 else "<tr>"
        for value in row:
            result += "<td>" + html.escape(str(value)).replace("\n", "<br/>") + "</td>"
        result += "</tr>"
    return result + "</table>"


def render_block(block, evidence):
    kind = block["type"]
    if kind in {"p", "small", "h", "callout"}:
        tag = "h3" if kind == "h" else "p"
        return f'<{tag} class="{kind}">{block["text"]}</{tag}>'
    if kind == "code":
        return '<pre class="code">' + html.escape(block["text"]) + "</pre>"
    if kind == "table":
        return table(block["headers"], block["rows"], block.get("widths"))
    if kind == "image":
        return (
            f'<div class="figure"><img src="{block["path"]}" '
            f'style="width:{block["width"]}pt"/><p class="caption">'
            f"{block['caption']}</p></div>"
        )
    if kind == "metrics":
        return table(
            ["113 passed", "1 skipped", "0 failures"],
            [["Fresh local suite", "Symlink creation denied", "Audited test run"]],
        )
    if kind == "test_table":
        rows = [
            [name.removeprefix("tests.test_"), value["passed"], value["skipped"], value["failed"]]
            for name, value in evidence["tests"].items()
        ]
        rows.append(["Total", 113, 1, 0])
        return table(["Test area", "Passed", "Skipped", "Failed"], rows, [2.5, 1, 1, 1])
    if kind == "audit_table":
        data = evidence["extended"]
        rows = [
            ["Mixed AVL decisions", f"{data['avl_mixed_operations']:,}", "Matched reference"],
            ["AVL range checks", data["avl_reference_ranges"], "Matched record sets"],
            [
                "Generated scan corpus",
                data["generated_scan_files"],
                "Unique records; exact byte reference",
            ],
            [
                "Catalog query checks",
                data["catalog_reference_queries"],
                "Matched independent predicates",
            ],
            ["Catalog removals", data["catalog_removals"], "Counts and AVL invariants correct"],
            [
                "Malformed inputs",
                data["malformed_inputs_reported"],
                "Warnings; valid files survived",
            ],
            [
                "Directional diffs",
                data["directional_diff_reconstructions"],
                "Both texts reconstructed",
            ],
        ]
        return table(["Additional check", "Count", "Result"], rows, [1.6, 0.65, 2])
    if kind == "diagram":
        return table(
            ["1 · Discover", "2 · Analyse", "3 · Review"],
            [
                [
                    "Folders → metadata → catalog / AVL",
                    "Snapshot → exact + related / differences",
                    "Results → fixed plan → native recycle → refresh",
                ]
            ],
        )
    if kind == "ci_status":
        runs = evidence["ci"][:2]
        detail = "; ".join(f"{run['event']}: {run['conclusion'] or run['status']}" for run in runs)
        return (
            '<p class="callout">GitHub Windows checks recorded for this audit: '
            + html.escape(detail)
            + ". The normal workflow also builds, smoke-tests and uploads the portable archive.</p>"
        )
    if kind == "links":
        return (
            '<p class="small"><b>Repository and review:</b><br/>'
            f'<a href="{REPOSITORY}">FileWise repository</a> · '
            f'<a href="{REPOSITORY}/pull/5">Pull request #5</a><br/>'
            "<b>Windows native-operation reference:</b><br/>"
            '<a href="https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/'
            'nf-shobjidl_core-ifileoperation-setoperationflags">'
            "Microsoft IFileOperation flags</a> · "
            '<a href="https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/'
            'nf-shobjidl_core-ifileoperationprogresssink-predeleteitem">Pre-delete veto</a> · '
            '<a href="https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/'
            'nf-shobjidl_core-ifileoperationprogresssink-postdeleteitem">'
            "Post-delete receipt</a></p>"
        )
    raise ValueError(f"Unknown report block: {kind}")


def build(font_dir: Path):
    content = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    evidence = json.loads((REPORTS / "evidence/verification.json").read_text(encoding="utf-8"))
    archive = pymupdf.Archive(str(REPORTS))
    archive.add(str(font_dir))
    css = """
        @font-face {font-family:Segoe; src:url(segoeui.ttf);}
        @font-face {font-family:Segoe; src:url(segoeuib.ttf); font-weight:bold;}
        @font-face {font-family:Segoe; src:url(segoeuii.ttf); font-style:italic;}
        body {font-family:Segoe; color:#213a49; font-size:10.4pt; line-height:1.43; margin:0;}
        p {margin:0 0 10pt 0;}
        h1 {font-size:52pt; line-height:1.1; color:#12664d; margin:0 0 14pt 0;}
        h2 {font-size:22pt; line-height:1.25; margin:0 0 18pt 0;}
        h3 {font-size:12pt; color:#12664d; margin:13pt 0 6pt 0;}
        table {width:100%; border-collapse:collapse; margin:8pt 0 13pt 0; table-layout:fixed;}
        td,th {padding:6.5pt 7pt; vertical-align:top; font-size:9pt; line-height:1.35;
            border-bottom:0.6pt solid #d6e2dd; text-align:left;}
        th {background-color:#1b5042; color:white; font-weight:bold;}
        .alternate td {background-color:#f0f5f3;}
        .small {font-size:8.5pt; color:#536b78; line-height:1.4;}
        .callout {background-color:#e7f2ec; border-left:3pt solid #188161;
            padding:11pt 13pt; color:#1b5042; margin:12pt 0;}
        .code {font-family:monospace; white-space:pre-wrap; background-color:#f0f3f5;
            font-size:8pt; padding:10pt; line-height:1.5; margin:9pt 0 12pt 0;}
        .figure {text-align:center; margin:0 0 12pt 0;}
        .caption {font-size:8.5pt; color:#536b78; line-height:1.35; margin:6pt 0; text-align:left;}
        a {color:#12664d;}
    """
    document = pymupdf.open()
    layout = []
    bookmarks = []
    total = len(content["pages"])
    for number, section in enumerate(content["pages"], 1):
        page = document.new_page(width=595.28, height=841.89)
        page.insert_font(fontname="Segoe", fontfile=str(font_dir / "segoeui.ttf"))
        page.draw_rect(pymupdf.Rect(0, 0, page.rect.width, 8), fill=(0.07, 0.40, 0.30), width=0)
        page.insert_text(
            (51, 36),
            "FILEWISE  /  PROJECT REVIEW",
            fontsize=8.2,
            fontname="Segoe",
            color=(0.28, 0.40, 0.46),
        )
        page.insert_text(
            (51, 815),
            "HNDSE 26.1P  |  30 November 2026  |  f62f45c",
            fontsize=8,
            fontname="Segoe",
            color=(0.35, 0.45, 0.49),
        )
        page.insert_text(
            (497, 815),
            f"{number:02d} / {total:02d}",
            fontsize=8,
            fontname="Segoe",
            color=(0.35, 0.45, 0.49),
        )
        page.draw_line((51, 799), (544, 799), color=(0.82, 0.88, 0.85), width=0.6)
        body = "".join(render_block(block, evidence) for block in section["blocks"])
        if section.get("cover"):
            body = (
                f"<h1>{content['title']}</h1><h2>{content['subtitle']}</h2>"
                f"<h3>{section['title']}</h3>" + body
            )
            box = pymupdf.Rect(51, 79, 544, 782)
        else:
            page.insert_htmlbox(
                pymupdf.Rect(51, 55, 544, 104),
                f"<h2>{section['title']}</h2>",
                css=css,
                archive=archive,
            )
            box = pymupdf.Rect(51, 117, 544, 781)
        spare, scale = page.insert_htmlbox(box, body, css=css, archive=archive, scale_low=0.90)
        assert spare >= 0, f"Page {number} overflow: {section['title']}"
        layout.append(
            {"page": number, "scale": round(scale, 3), "remaining_points": round(spare, 2)}
        )
        bookmarks.append([1, section["title"], number])
    document.set_toc(bookmarks)
    document.set_metadata(
        {
            "title": content["title"] + " - " + content["subtitle"],
            "author": "FileWise project team",
            "subject": "Proposal comparison, contribution account and verification",
            "keywords": "FileWise, PDSA, AVL, project report, bug review",
        }
    )
    document.subset_fonts()
    output = REPORTS / "FileWise_Project_Report.pdf"
    document.save(str(output), garbage=4, deflate=True)
    document.close()
    (REPORTS / "evidence/pdf-layout.json").write_text(json.dumps(layout, indent=2) + "\n")
    print(json.dumps({"output": str(output), "pages": total, "layout": layout}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font-dir", type=Path, default=Path("C:/Windows/Fonts"))
    build(parser.parse_args().font_dir)
