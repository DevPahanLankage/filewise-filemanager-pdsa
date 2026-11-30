import os
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import pytest
from docx import Document
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from filewise.contracts.models import AnalysisOptions, FileQuery, OperationCancelled, ScanOptions
from filewise.core.analysis import content
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.analysis.content import FileChangedError
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.analysis.image_hashing import ImageHashingService
from filewise.core.analysis.related import RelatedGroupService
from filewise.core.analysis.service import AnalysisService
from filewise.core.analysis.similarity import TextSimilarityService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def scan(root):
    return ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((root,))).catalog


def write_pdf(path, text=None, blank_page=False, encrypted=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    if text:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if blank_page:
        writer.add_blank_page(width=300, height=300)
    if encrypted:
        writer.encrypt("test-password")
    with path.open("wb") as output:
        writer.write(output)


def test_docx_tables_nested_and_merged_cells_preserve_body_order(tmp_path):
    document = Document()
    document.add_paragraph("Before")
    table = document.add_table(rows=1, cols=2)
    merged = table.cell(0, 0).merge(table.cell(0, 1))
    merged.text = "Merged value"
    merged.add_table(rows=1, cols=1).cell(0, 0).text = "Nested value"
    document.add_paragraph("After")
    document.save(tmp_path / "tables.docx")
    result = TextExtractionService().extract_document(scan(tmp_path).query()[0])
    assert result.text.index("Before") < result.text.index("Merged value")
    assert result.text.index("Merged value") < result.text.index("Nested value")
    assert result.text.index("Nested value") < result.text.index("After")
    assert result.text.count("Merged value") == 1
    assert not result.issues


def test_text_bearing_pdf_and_partial_page_coverage(tmp_path):
    write_pdf(tmp_path / "text.pdf", "FileWise PDF content", blank_page=True)
    result = TextExtractionService().extract_document(scan(tmp_path).query()[0])
    assert "FileWise PDF content" in result.text
    assert [issue.code for issue in result.issues] == ["partial_text"]


def test_empty_and_encrypted_pdf_are_explicitly_reported(tmp_path):
    write_pdf(tmp_path / "empty.pdf")
    write_pdf(tmp_path / "locked.pdf", "Hidden content", encrypted=True)
    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())
    assert {issue.code for issue in result.issues} == {"no_comparable_text", "encrypted"}
    assert not result.complete
    assert not result.related_groups


@pytest.mark.parametrize("extension", ["pdf", "docx", "png"])
def test_corrupt_files_do_not_abort_other_analysis(tmp_path, extension):
    (tmp_path / f"bad.{extension}").write_bytes(b"invalid file data")
    for filename in ("a.txt", "b.txt"):
        (tmp_path / filename).write_text("A valid project document", encoding="utf-8")
    result = AnalysisService().analyze(scan(tmp_path).snapshot())
    assert result.exact_groups
    assert result.related_groups
    assert any(issue.code == "unreadable" for issue in result.issues)


def test_utf16_bom_and_unsupported_encoding(tmp_path):
    (tmp_path / "utf16.txt").write_text("FileWise Unicode text", encoding="utf-16")
    (tmp_path / "legacy.txt").write_bytes(b"caf\xe9")
    catalog = scan(tmp_path)
    record = next(record for record in catalog.query() if record.name == "utf16.txt")
    assert TextExtractionService().extract(record) == "FileWise Unicode text"
    result = RelatedGroupService().analyze(catalog.snapshot())
    assert any(issue.code == "unsupported_encoding" for issue in result.issues)


def test_real_chain_keeps_zero_score_and_honest_average(tmp_path):
    for filename, text in {
        "a": "alpha " * 10,
        "b": "alpha " * 10 + "beta " * 10,
        "c": "beta " * 10,
    }.items():
        (tmp_path / f"{filename}.txt").write_text(text, encoding="utf-8")
    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())
    group = result.related_groups[0]
    assert len(group.members) == 3
    assert len(group.matches) == 3
    assert min(match.score for match in group.matches) == 0
    assert group.average_similarity == pytest.approx(sum(m.score for m in group.matches) / 3)
    assert group.has_indirect_matches
    assert group.average_link_similarity > group.average_similarity
    assert all(match.method == "tfidf-cosine-pair-v1" for match in group.matches)
    assert all(match.threshold == result.options.text_threshold for match in group.matches)


def test_late_change_removes_file_and_incident_matches(tmp_path):
    for filename in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / filename).write_text("Same document content", encoding="utf-8")
    service = RelatedGroupService()
    original = service.text_extractor.extract_document
    previous = []

    def change_previous(record, cancel=None, options=None):
        result = original(record, cancel, options)
        if len(previous) == 1:
            previous[0].path.write_text("A completely different, longer document", encoding="utf-8")
        previous.append(record)
        return result

    service.text_extractor.extract_document = change_previous
    result = service.analyze(scan(tmp_path).snapshot())
    assert len(result.related_groups[0].members) == 2
    assert previous[0].file_id not in {r.file_id for r in result.related_groups[0].members}
    assert any(issue.code == "changed" for issue in result.issues)
    assert not result.complete


def test_changed_file_before_extraction_is_rejected(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("Original", encoding="utf-8")
    record = scan(tmp_path).query()[0]
    path.write_text("New and longer text", encoding="utf-8")
    with pytest.raises(FileChangedError):
        TextExtractionService().extract(record)


def test_windows_descriptor_ctime_semantics_are_kept_separate(tmp_path, monkeypatch):
    (tmp_path / "notes.txt").write_text("Stable content", encoding="utf-8")
    record = scan(tmp_path).query()[0]
    original = os.fstat

    def different_descriptor_ctime(fd):
        info = original(fd)
        return SimpleNamespace(
            st_size=info.st_size,
            st_mtime_ns=info.st_mtime_ns,
            st_ctime_ns=info.st_ctime_ns + 99,
            st_dev=info.st_dev,
            st_ino=info.st_ino,
            st_mode=info.st_mode,
        )

    monkeypatch.setattr(content.os, "fstat", different_descriptor_ctime)
    assert TextExtractionService().extract(record) == "Stable content"


def test_recommendation_ties_and_deterministic_group_ids(tmp_path):
    for name in ("z.txt", "a.txt"):
        path = tmp_path / name
        path.write_text("Same content", encoding="utf-8")
        os.utime(path, ns=(1_700_000_000_000_000_000,) * 2)
    snapshot = scan(tmp_path).snapshot()
    service = RelatedGroupService()
    group = service.analyze(snapshot).related_groups[0]
    reversed_group = service.analyze(
        replace(snapshot, records=snapshot.records[::-1])
    ).related_groups[0]
    assert group.group_id == reversed_group.group_id
    assert group.members[0].name == "a.txt"
    assert len(group.newest_file_ids) == 2


@pytest.mark.parametrize("service", ["related", "image", "extract", "compare"])
def test_cancellation_is_not_swallowed(tmp_path, service):
    (tmp_path / "a.txt").write_text("Readable document", encoding="utf-8")
    record = scan(tmp_path).query()[0]
    event = Event()
    event.set()
    with pytest.raises(OperationCancelled):
        if service == "related":
            RelatedGroupService().analyze(scan(tmp_path).snapshot(), event)
        elif service == "image":
            ImageHashingService().hash_image(
                replace(record, path=record.path.with_suffix(".png")), event
            )
        elif service == "extract":
            TextExtractionService().extract(record, event)
        else:
            ComparisonService().compare(record, record, event)


def test_cancel_during_pair_comparison(tmp_path):
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("Shared document content", encoding="utf-8")
    event = Event()

    def stop(update):
        if update.stage == "Comparing text" and update.completed:
            event.set()

    with pytest.raises(OperationCancelled):
        RelatedGroupService().analyze(scan(tmp_path).snapshot(), event, stop)


@pytest.mark.parametrize(
    "options",
    [
        {"text_threshold": float("nan")},
        {"image_threshold": 0},
        {"text_threshold": 1.01},
        {"max_source_bytes": 0},
        {"max_pair_comparisons": -1},
        {"max_diff_lines": 1.5},
    ],
)
def test_invalid_options_are_rejected(options):
    with pytest.raises(ValueError):
        AnalysisOptions(**options)


def test_budget_refuses_incomplete_pair_search_but_keeps_exact_matches(tmp_path):
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("Matching content", encoding="utf-8")
    result = AnalysisService(AnalysisOptions(max_pair_comparisons=1)).analyze(
        scan(tmp_path).snapshot()
    )
    assert result.exact_groups
    assert not result.related_groups
    assert not result.related_complete
    assert any(issue.code == "comparison_limit" for issue in result.issues)


@pytest.mark.parametrize(
    "options",
    [
        AnalysisOptions(max_source_bytes=3),
        AnalysisOptions(max_text_characters=3),
    ],
)
def test_resource_limits_are_reported(tmp_path, options):
    (tmp_path / "a.txt").write_text("Longer than three characters", encoding="utf-8")
    result = RelatedGroupService(options).analyze(scan(tmp_path).snapshot())
    assert not result.complete
    assert result.issues[0].code == "resource_limit"


def test_directional_diff_preserves_lines_and_all_change_kinds(tmp_path):
    left = "same\nold\nanchor\nremove\nend\n"
    right = "same\nnew\nanchor\nend\nadded\n"
    for name, text in [("left.txt", left), ("right.txt", right)]:
        (tmp_path / name).write_bytes(text.encode())
    records = {r.name: r for r in scan(tmp_path).query()}
    result = ComparisonService().compare(records["left.txt"], records["right.txt"])
    assert result.complete
    assert {block.kind for block in result.blocks} == {"equal", "added", "removed", "changed"}
    assert "".join(line for block in result.blocks for line in block.left_lines) == left
    assert "".join(line for block in result.blocks for line in block.right_lines) == right
    reverse = ComparisonService().compare(records["right.txt"], records["left.txt"])
    assert "".join(line for block in reverse.blocks for line in block.left_lines) == right


def test_cross_format_diff_and_line_limit(tmp_path):
    (tmp_path / "old.txt").write_text("Old content", encoding="utf-8")
    document = Document()
    document.add_paragraph("New content")
    document.save(tmp_path / "new.docx")
    records = {r.name: r for r in scan(tmp_path).query()}
    result = ComparisonService().compare(records["old.txt"], records["new.docx"])
    assert result.complete
    assert result.blocks[0].kind == "changed"
    (tmp_path / "long.txt").write_text("a\nb\nc\n", encoding="utf-8")
    long_record = next(r for r in scan(tmp_path).query() if r.name == "long.txt")
    result = ComparisonService(AnalysisOptions(max_diff_lines=2)).compare(long_record, long_record)
    assert not result.complete
    assert result.issues[0].code == "resource_limit"


def test_diff_rejects_missing_or_unextractable_input(tmp_path):
    (tmp_path / "empty.txt").write_bytes(b"")
    record = scan(tmp_path).query()[0]
    result = ComparisonService().compare(record, record)
    assert not result.complete
    assert result.issues[0].code == "no_comparable_text"
    record.path.unlink()
    result = ComparisonService().compare(record, record)
    assert not result.complete
    assert result.blocks == ()


def test_diff_revalidates_both_files_after_comparison(tmp_path):
    (tmp_path / "notes.txt").write_text("Original text", encoding="utf-8")
    record = scan(tmp_path).query()[0]

    def mutate(update):
        if update.stage == "Comparing document lines" and update.completed == 0:
            record.path.write_text("A new version with different content", encoding="utf-8")

    result = ComparisonService().compare(record, record, progress=mutate)
    assert not result.complete
    assert result.blocks == ()
    assert result.issues[0].code == "changed"


def test_jpeg_recompression_and_exif_orientation(tmp_path):
    image = Image.new("RGB", (120, 80), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((5, 5, 35, 55), fill="black")
    draw.ellipse((60, 20, 110, 65), fill="gray")
    image.save(tmp_path / "original.jpg", quality=95)
    image.save(tmp_path / "recompressed.jpg", quality=65)
    stored = image.transpose(Image.Transpose.ROTATE_90)
    exif = stored.getexif()
    exif[274] = 6
    stored.save(tmp_path / "oriented.jpg", quality=95, exif=exif)
    service = ImageHashingService()
    hashes = {r.name: service.hash_image(r) for r in scan(tmp_path).query()}
    assert service.similarity(hashes["original.jpg"], hashes["recompressed.jpg"]) >= 0.90
    assert service.similarity(hashes["original.jpg"], hashes["oriented.jpg"]) >= 0.90


def test_combined_analysis_applies_catalog_filters_and_preserves_revision(tmp_path):
    for name in ("a.txt", "b.txt", "c.md"):
        (tmp_path / name).write_text("Common content", encoding="utf-8")
    catalog = scan(tmp_path)
    snapshot = catalog.snapshot(FileQuery(extensions=frozenset({"txt"})))
    result = AnalysisService().analyze(snapshot)
    assert result.scan_id == snapshot.scan_id
    assert result.catalog_revision == snapshot.revision
    assert len(result.exact_groups) == len(result.related_groups) == 1
    assert {r.extension for r in result.related_groups[0].members} == {".txt"}


def test_non_latin_tokens_and_punctuation_only_documents():
    service = TextSimilarityService()
    assert service._tokenize("සිංහල භාෂාව") == ["සිංහල", "භාෂාව"]
    assert service.compare("!!!", "!!!") == 0
    assert service.compare("café", "cafe\u0301") == pytest.approx(1)


def test_cross_format_text_group_uses_content_and_all_pair_evidence(tmp_path):
    text = "FileWise coursework document content"
    (tmp_path / "one.txt").write_text(text, encoding="utf-8")
    document = Document()
    document.add_paragraph(text)
    document.save(tmp_path / "two.docx")
    write_pdf(tmp_path / "three.pdf", text)
    group = RelatedGroupService().analyze(scan(tmp_path).snapshot()).related_groups[0]
    assert {r.extension for r in group.members} == {".txt", ".pdf", ".docx"}
    assert len(group.matches) == 3
    assert group.average_similarity == pytest.approx(1)


def test_multi_frame_image_is_an_explicit_limitation(tmp_path):
    Image.new("RGB", (20, 20), "white").save(
        tmp_path / "animated.gif",
        save_all=True,
        append_images=[Image.new("RGB", (20, 20), "black")],
        duration=100,
    )
    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())
    assert not result.complete
    assert result.issues[0].code == "unsupported"


def test_total_text_budget_is_reported(tmp_path):
    for name in ("one.txt", "two.txt"):
        (tmp_path / name).write_text("hello world", encoding="utf-8")
    result = RelatedGroupService(AnalysisOptions(max_total_text_characters=15)).analyze(
        scan(tmp_path).snapshot()
    )
    assert not result.complete
    assert any(issue.code == "resource_limit" for issue in result.issues)


def test_image_patterns_below_default_threshold_do_not_form_group(tmp_path):
    image = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(image).rectangle((0, 0, 40, 100), fill="black")
    image.save(tmp_path / "vertical.png")
    image = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(image).ellipse((20, 20, 80, 80), fill="black")
    image.save(tmp_path / "circle.png")
    assert not RelatedGroupService().analyze(scan(tmp_path).snapshot()).related_groups


def test_combined_service_removes_exact_results_that_became_stale(tmp_path):
    for name in ("one.txt", "two.txt"):
        (tmp_path / name).write_text("Matching original contents", encoding="utf-8")
    snapshot = scan(tmp_path).snapshot()

    def mutate(update):
        if update.stage == "Extracting content" and update.completed == 0:
            snapshot.records[0].path.write_text("Changed after exact hashing", encoding="utf-8")

    result = AnalysisService().analyze(snapshot, progress=mutate)
    assert not result.exact_groups
    assert not result.related_groups
    assert any(issue.code == "changed" for issue in result.issues)


def test_malformed_docx_body_is_reported_without_aborting_scan(tmp_path):
    document = Document()
    document._element.remove(document._element.body)
    document.save(tmp_path / "broken-body.docx")
    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())
    assert not result.complete
    assert result.issues[0].code == "unreadable"
