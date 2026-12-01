"""Build viva PDFs (PyMuPDF) or editable Word copies (python-docx).

PDF: python viva-reports/build_reports.py --format pdf
Word: .venv/Scripts/python.exe viva-reports/build_reports.py --format docx
"""

from __future__ import annotations

import argparse
import html
import json
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATE = "1 December 2026"


class PlainText(HTMLParser):
    def __init__(self, value):
        super().__init__()
        self.parts = []
        self.feed(value)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    @property
    def text(self):
        return "".join(self.parts)


def table_html(headers, rows):
    result = "<table><tr>"
    result += "".join("<th>" + html.escape(str(value)) + "</th>" for value in headers)
    result += "</tr>"
    for index, row in enumerate(rows):
        result += '<tr class="alternate">' if index % 2 == 0 else "<tr>"
        result += "".join("<td>" + html.escape(str(value)) + "</td>" for value in row)
        result += "</tr>"
    return result + "</table>"


def block_html(block):
    kind = block["type"]
    if kind in {"p", "h", "small", "speech", "callout"}:
        tag = "h3" if kind == "h" else "p"
        return f'<{tag} class="{kind}">{block["text"]}</{tag}>'
    if kind == "table":
        return table_html(block["headers"], block["rows"])
    if kind == "qa":
        return '<div class="qa"><h3>' + block["q"] + "</h3><p>" + block["a"] + "</p></div>"
    if kind in {"code", "formula"}:
        return '<pre class="code">' + html.escape(block["text"]) + "</pre>"
    if kind == "flow":
        items = block["items"]
        return table_html(
            ["Foundation", "Analysis", "Review"],
            [[" → ".join(items[:3]), items[3], " → ".join(items[4:])]],
        )
    if kind == "image":
        return (
            '<div class="figure"><img src="'
            + block["path"]
            + f'" style="width:{block["width"]}pt"/>'
            + '<p class="small">'
            + block["caption"]
            + "</p></div>"
        )
    raise ValueError(f"Unknown content type: {kind}")


def build_pdf(content, font_dir):
    import pymupdf

    archive = pymupdf.Archive(str(ROOT))
    archive.add(str(font_dir))
    css = """
        @font-face {font-family:Segoe; src:url(segoeui.ttf);}
        @font-face {font-family:Segoe; src:url(segoeuib.ttf); font-weight:bold;}
        @font-face {font-family:Segoe; src:url(segoeuii.ttf); font-style:italic;}
        body {font-family:Segoe; font-size:10.4pt; line-height:1.4; color:#233d4a; margin:0;}
        p {margin:0 0 10pt 0;}
        h1 {font-size:32pt; line-height:1.2; color:#14664f; margin:0 0 12pt 0;}
        h2 {font-size:21pt; line-height:1.2; color:#233d4a; margin:0 0 14pt 0;}
        h3 {font-size:11.5pt; color:#14664f; margin:10pt 0 5pt 0;}
        .subtitle {font-size:15pt; color:#536d78; margin:0 0 18pt 0;}
        .speech {border-left:2pt solid #70a18d; padding-left:9pt;}
        .small {font-size:8.5pt; line-height:1.35; color:#546d79;}
        .callout {background-color:#eaf3ed; border-left:3pt solid #188161; padding:10pt;}
        table {width:100%; border-collapse:collapse; margin:8pt 0 13pt 0;}
        td,th {padding:6pt 7pt; font-size:9.2pt; line-height:1.33; vertical-align:top;
            border-bottom:0.6pt solid #d8e5dd; text-align:left;}
        th {background-color:#1c5143; color:white; font-weight:bold;}
        .alternate td {background-color:#f1f6f3;}
        .qa h3 {font-size:10.7pt; margin:9pt 0 3pt 0;}
        .qa p {margin:0 0 7pt 0;}
        .code {font-family:monospace; font-size:8pt; line-height:1.45;
            white-space:pre-wrap; background-color:#f0f3f5; padding:9pt; margin:8pt 0 11pt 0;}
        .figure {text-align:center; margin:0 0 11pt 0;}
        .figure p {text-align:left; margin-top:6pt;}
    """
    document = pymupdf.open()
    outline = []
    layout = []
    for number, section in enumerate(content["pages"], 1):
        page = document.new_page(width=595.28, height=841.89)
        page.insert_font(fontname="Segoe", fontfile=str(font_dir / "segoeui.ttf"))
        page.draw_rect((0, 0, 595.28, 8), fill=(0.08, 0.4, 0.31), width=0)
        page.insert_text(
            (51, 36),
            "FILEWISE / VIVA PRACTICE / " + content["name"].upper(),
            fontname="Segoe",
            fontsize=8,
            color=(0.3, 0.42, 0.47),
        )
        page.draw_line((51, 799), (544, 799), color=(0.82, 0.88, 0.85), width=0.6)
        page.insert_text((51, 815), DATE + " | Speaking draft", fontname="Segoe", fontsize=8)
        page.insert_text(
            (501, 815),
            f"{number:02d} / {len(content['pages']):02d}",
            fontname="Segoe",
            fontsize=8,
        )
        body = "".join(block_html(block) for block in section["blocks"])
        if section.get("cover"):
            body = (
                '<p class="small">FILEWISE VIVA STUDY SERIES</p>'
                f'<h1>{content["title"]}</h1><p class="subtitle">{content["subtitle"]}</p>'
                f"<h3>{section['title']}</h3>" + body
            )
            box = pymupdf.Rect(51, 69, 544, 781)
        else:
            spare, scale = page.insert_htmlbox(
                pymupdf.Rect(51, 55, 544, 108),
                f"<h2>{section['title']}</h2>",
                css=css,
                archive=archive,
                scale_low=0.95,
            )
            assert spare >= 0, f"Title overflow: {section['title']}"
            box = pymupdf.Rect(51, 118, 544, 781)
        spare, scale = page.insert_htmlbox(box, body, css=css, archive=archive, scale_low=0.9)
        assert spare >= 0, f"Page {number} overflow: {content['name']} / {section['title']}"
        outline.append([1, section["title"], number])
        layout.append({"page": number, "scale": round(scale, 3), "spare_points": round(spare, 2)})
    document.set_toc(outline)
    document.set_metadata(
        {
            "title": "FileWise - " + content["title"],
            "author": "FileWise team - editable viva practice draft",
            "subject": content["phase"],
        }
    )
    document.subset_fonts()
    output = HERE / (content["file"] + ".pdf")
    document.save(str(output), garbage=4, deflate=True)
    document.close()
    with pymupdf.open(output) as check:
        text = "\n".join(page.get_text() for page in check)
        assert len(check) == len(content["pages"])
        assert "\ufffd" not in text, "Missing font characters"
        searchable = " ".join(text.replace("\u2010", "-").split())
        for section in content["pages"]:
            assert " ".join(section["title"].split()) in searchable, section["title"]
        for page in check:
            for block in page.get_text("blocks"):
                if len(block) > 4 and block[4].strip():
                    assert block[0] >= 35 and block[2] <= 560 and block[3] <= 832
    return {
        "file": output.name,
        "pages": len(outline),
        "bytes": output.stat().st_size,
        "layout": layout,
    }


def build_docx(content):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = Inches(0.62)
    section.left_margin = section.right_margin = Inches(0.7)
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Segoe UI", Pt(10.5)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.12
    for name in ("Title", "Heading 1", "Heading 2", "Heading 3"):
        document.styles[name].font.name = "Segoe UI"
        document.styles[name].font.color.rgb = RGBColor.from_string("14664F")
    section.header.paragraphs[0].text = "FILEWISE / VIVA PRACTICE / " + content["name"]
    footer = section.footer.paragraphs[0]
    footer.text = DATE + " | Speaking draft | Page "
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)

    def add_table(headers, rows):
        widget = document.add_table(rows=1, cols=len(headers))
        widget.style = "Light Shading Accent 1"
        for cell, value in zip(widget.rows[0].cells, headers, strict=True):
            cell.text = str(value)
        for row in rows:
            for cell, value in zip(widget.add_row().cells, row, strict=True):
                cell.text = str(value)
        for row in widget.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.space_after = Pt(4)
                    for run in paragraph.runs:
                        run.font.size = Pt(9.3)
        document.add_paragraph().paragraph_format.space_after = Pt(0)

    for number, page in enumerate(content["pages"]):
        if number:
            document.add_page_break()
        if page.get("cover"):
            document.add_paragraph("FILEWISE VIVA STUDY SERIES", style="Subtitle")
            document.add_heading(content["title"], 0)
            document.add_paragraph(content["subtitle"], style="Subtitle")
        document.add_heading(page["title"], 1)
        for block in page["blocks"]:
            kind = block["type"]
            if kind == "table":
                add_table(block["headers"], block["rows"])
            elif kind == "flow":
                add_table(
                    ["Foundation", "Analysis", "Review"],
                    [
                        [
                            " → ".join(block["items"][:3]),
                            block["items"][3],
                            " → ".join(block["items"][4:]),
                        ]
                    ],
                )
            elif kind == "qa":
                document.add_heading(block["q"], 3)
                document.add_paragraph(PlainText(block["a"]).text)
            elif kind == "image":
                document.add_picture(str(ROOT / block["path"]), width=Inches(block["width"] / 72))
                document.add_paragraph(block["caption"], style="Caption")
            elif kind == "h":
                document.add_heading(PlainText(block["text"]).text, 2)
            else:
                paragraph = document.add_paragraph(PlainText(block["text"]).text)
                if kind in {"code", "formula"}:
                    for run in paragraph.runs:
                        run.font.name, run.font.size = "Consolas", Pt(8.5)
                elif kind == "small":
                    for run in paragraph.runs:
                        run.font.size = Pt(8)
                elif kind in {"speech", "callout"}:
                    paragraph.paragraph_format.left_indent = Inches(0.12)
    output = HERE / (content["file"] + ".docx")
    document.save(output)
    check = Document(output)
    assert check.tables and check.paragraphs
    return {"file": output.name, "bytes": output.stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("pdf", "docx"), default="pdf")
    parser.add_argument("--font-dir", type=Path, default=Path("C:/Windows/Fonts"))
    args = parser.parse_args()
    results = []
    for name in ("pahan", "binuka", "nileesha", "team"):
        data = json.loads((HERE / "source" / (name + ".json")).read_text(encoding="utf-8"))
        results.append(build_pdf(data, args.font_dir) if args.format == "pdf" else build_docx(data))
    (HERE / ("validation-" + args.format + ".json")).write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(results, indent=2))
