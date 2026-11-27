import os
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from filewise.contracts.models import FileQuery, OperationCancelled, ScanOptions
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def scanner():
    # pytest's temp directory lives under AppData on Windows. Production excludes it.
    return ScanService(ScanPolicy(protected_roots=()))


def test_recursive_metadata_overlapping_roots_and_equal_timestamp_bucket(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (tmp_path / "empty").mkdir()
    paths = (tmp_path / "notes.TXT", nested / "résumé", nested / "zero.txt")
    for path in paths:
        path.write_bytes(b"" if path.name == "zero.txt" else b"example")
        os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    result = scanner().scan(ScanOptions((tmp_path, nested, tmp_path)))
    assert len(result.catalog) == 3
    assert result.catalog.index.node_count == 1
    assert result.catalog.index.record_count == 3
    assert not result.issues
    result.catalog.index.validate()
    for record in result.catalog.query():
        assert record.path.is_absolute()
        assert record.name == record.path.name
        assert record.size_bytes == record.path.stat().st_size
        assert record.modified_ns == record.path.stat().st_mtime_ns
        assert record.scan_id == result.catalog.scan_id
        if os.name == "nt":
            assert record.created_ns is not None


def test_date_then_metadata_filters_and_catalog_lifecycle(tmp_path):
    for name, modified, content in (
        ("old.txt", 10, b"old"),
        ("report.PDF", 20, b"12345"),
        ("new.txt", 30, b"new"),
    ):
        path = tmp_path / name
        path.write_bytes(content)
        os.utime(path, ns=(modified * 1_000_000_000, modified * 1_000_000_000))
    catalog = scanner().scan(ScanOptions((tmp_path,))).catalog
    query = FileQuery(20_000_000_000, 30_000_000_000, frozenset({"PDF"}), 4, 6)
    records = catalog.query(query)
    assert [record.name for record in records] == ["report.PDF"]
    record = records[0]
    revision = catalog.revision
    catalog.add(replace(record, modified_ns=40_000_000_000))
    assert catalog.query(query) == ()
    assert len(catalog) == 3
    assert catalog.revision == revision + 1
    assert catalog.remove(record.file_id)
    assert not catalog.remove(record.file_id)
    catalog.index.validate()
    assert len(catalog) == 2
    with pytest.raises(ValueError, match="different scan"):
        catalog.add(replace(record, scan_id="other-scan"))


def test_protected_locations_and_application_internals_are_excluded(tmp_path):
    protected = tmp_path / "protected"
    for folder in (protected, tmp_path / ".git", tmp_path / ".venv"):
        folder.mkdir()
        (folder / "hidden.txt").write_text("excluded", encoding="utf-8")
    (tmp_path / "visible.txt").write_text("visible", encoding="utf-8")
    service = ScanService(ScanPolicy(protected_roots=(protected,)))
    result = service.scan(ScanOptions((tmp_path,)))
    assert [record.name for record in result.catalog.query()] == ["visible.txt"]
    assert result.excluded_count == 3
    assert len(result.issues) == 3


def test_permission_failure_does_not_lose_other_roots(tmp_path, monkeypatch):
    good = tmp_path / "good"
    blocked = tmp_path / "blocked"
    good.mkdir()
    blocked.mkdir()
    (good / "ok.txt").write_text("ok", encoding="utf-8")
    original = os.scandir

    def fake_scandir(path):
        if Path(path) == blocked:
            raise PermissionError("Access denied for test")
        return original(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    result = scanner().scan(ScanOptions((blocked, good)))
    assert len(result.catalog) == 1
    assert result.issues[0].code == "unreadable"
    assert "Access denied" in result.issues[0].message


def test_shortcuts_are_metadata_only_and_missing_roots_are_reported(tmp_path):
    (tmp_path / "example.lnk").write_bytes(b"shortcut placeholder")
    result = scanner().scan(ScanOptions((tmp_path, tmp_path / "missing")))
    assert not result.catalog.query()[0].comparison_allowed
    assert len(result.issues) == 1


def test_symlink_root_and_children_are_not_followed(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "file.txt").write_text("data", encoding="utf-8")
    link = tmp_path / "link"
    try:
        link.symlink_to(source, target_is_directory=True)
    except OSError:
        pytest.skip("This Windows account cannot create symbolic links")
    result = scanner().scan(ScanOptions((tmp_path, link)))
    assert len(result.catalog) == 1
    assert result.excluded_count >= 1


def test_nonrecursive_and_cooperative_cancellation(tmp_path):
    (tmp_path / "top.txt").write_text("top", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "inner.txt").write_text("inner", encoding="utf-8")
    result = scanner().scan(ScanOptions((tmp_path,), recursive=False))
    assert [record.name for record in result.catalog.query()] == ["top.txt"]
    cancel = Event()
    cancel.set()
    with pytest.raises(OperationCancelled):
        scanner().scan(ScanOptions((tmp_path,)), cancel)


@pytest.mark.parametrize(
    "options",
    [
        {"min_size_bytes": -1},
        {"min_size_bytes": 10, "max_size_bytes": 5},
        {"modified_from_ns": 20, "modified_before_ns": 10},
    ],
)
def test_invalid_filters_are_rejected(options):
    with pytest.raises(ValueError):
        FileQuery(**options)
