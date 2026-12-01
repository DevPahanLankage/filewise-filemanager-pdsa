from threading import Event

import pytest

from filewise.contracts.models import (
    AnalysisOptions,
    OperationCancelled,
    ScanOptions,
)
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def test_comparison_identifies_added_lines(tmp_path):
    original = tmp_path / "original.txt"
    updated = tmp_path / "updated.txt"

    original.write_text("Hello\nWorld\n", encoding="utf-8", newline="\n")
    updated.write_text("Hello\nWorld\nNew line\n", encoding="utf-8", newline="\n")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()

    records = {record.name: record for record in snapshot.records}

    result = ComparisonService().compare(
        records["original.txt"],
        records["updated.txt"],
    )

    assert result.complete
    assert not result.issues

    added_blocks = [block for block in result.blocks if block.kind == "added"]

    assert added_blocks
    assert "New line\n" in added_blocks[0].right_lines


def test_comparison_identifies_removed_lines(tmp_path):
    original = tmp_path / "original.txt"
    updated = tmp_path / "updated.txt"

    original.write_text("Hello\nWorld\nGoodbye\n", encoding="utf-8", newline="\n")
    updated.write_text("Hello\nWorld\n", encoding="utf-8", newline="\n")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()

    records = {record.name: record for record in snapshot.records}

    result = ComparisonService().compare(
        records["original.txt"],
        records["updated.txt"],
    )

    assert result.complete
    assert not result.issues

    removed_blocks = [block for block in result.blocks if block.kind == "removed"]

    assert removed_blocks
    assert "Goodbye\n" in removed_blocks[0].left_lines


def test_comparison_identifies_changed_lines(tmp_path):
    original = tmp_path / "original.txt"
    updated = tmp_path / "updated.txt"

    original.write_text("Project status: pending\n", encoding="utf-8", newline="\n")
    updated.write_text("Project status: completed\n", encoding="utf-8", newline="\n")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()

    records = {record.name: record for record in snapshot.records}

    result = ComparisonService().compare(
        records["original.txt"],
        records["updated.txt"],
    )

    assert result.complete
    assert not result.issues

    changed_blocks = [block for block in result.blocks if block.kind == "changed"]

    assert changed_blocks
    assert "Project status: pending\n" in changed_blocks[0].left_lines
    assert "Project status: completed\n" in changed_blocks[0].right_lines


def test_comparison_identifies_equal_documents(tmp_path):
    original = tmp_path / "original.txt"
    duplicate = tmp_path / "duplicate.txt"

    content = "FileWise comparison test\nEverything is unchanged\n"

    original.write_text(content, encoding="utf-8", newline="\n")
    duplicate.write_text(content, encoding="utf-8", newline="\n")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()

    records = {record.name: record for record in snapshot.records}

    result = ComparisonService().compare(
        records["original.txt"],
        records["duplicate.txt"],
    )

    assert result.complete
    assert not result.issues
    assert result.blocks

    assert all(block.kind == "equal" for block in result.blocks)

    compared_text = "".join(line for block in result.blocks for line in block.right_lines)
    assert compared_text == content


def test_comparison_handles_unsupported_file_type(tmp_path):
    original = tmp_path / "original.txt"
    unsupported = tmp_path / "image.png"

    original.write_text("Some document text\n", encoding="utf-8")
    unsupported.write_bytes(b"not a real image")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()
    records = {record.name: record for record in snapshot.records}

    result = ComparisonService().compare(
        records["original.txt"],
        records["image.png"],
    )

    assert not result.complete
    assert result.blocks == ()
    assert any(issue.code == "unsupported" for issue in result.issues)


def test_comparison_handles_diff_line_limit(tmp_path):
    original = tmp_path / "original.txt"
    updated = tmp_path / "updated.txt"

    original.write_text("Line 1\nLine 2\nLine 3\n", encoding="utf-8")
    updated.write_text("Line 1\nLine 2\nLine 4\n", encoding="utf-8")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()
    records = {record.name: record for record in snapshot.records}

    service = ComparisonService(AnalysisOptions(max_diff_lines=2))

    result = service.compare(
        records["original.txt"],
        records["updated.txt"],
    )

    assert not result.complete
    assert result.blocks == ()
    assert any(issue.code == "resource_limit" for issue in result.issues)


def test_comparison_respects_cancellation(tmp_path):
    original = tmp_path / "original.txt"
    updated = tmp_path / "updated.txt"

    original.write_text("Original content\n", encoding="utf-8")
    updated.write_text("Updated content\n", encoding="utf-8")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    snapshot = scanner.scan(ScanOptions((tmp_path,))).catalog.snapshot()
    records = {record.name: record for record in snapshot.records}

    cancel = Event()
    cancel.set()

    with pytest.raises(OperationCancelled):
        ComparisonService().compare(
            records["original.txt"],
            records["updated.txt"],
            cancel=cancel,
        )


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_comparison_preserves_original_line_endings(tmp_path, ending):
    left = f"Header{ending}Original{ending}"
    right = f"Header{ending}Updated{ending}"
    (tmp_path / "left.txt").write_bytes(left.encode("utf-8"))
    (tmp_path / "right.txt").write_bytes(right.encode("utf-8"))
    catalog = ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((tmp_path,))).catalog
    records = {record.name: record for record in catalog.query()}
    result = ComparisonService().compare(records["left.txt"], records["right.txt"])
    assert result.complete
    assert "".join(line for block in result.blocks for line in block.left_lines) == left
    assert "".join(line for block in result.blocks for line in block.right_lines) == right
