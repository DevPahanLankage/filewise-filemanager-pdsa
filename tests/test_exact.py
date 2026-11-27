from threading import Event
from types import SimpleNamespace

import pytest

from filewise.contracts.models import FileQuery, OperationCancelled, ScanOptions
from filewise.core.analysis import exact
from filewise.core.analysis.exact import ExactDuplicateService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder


def scan(root):
    return ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((root,))).catalog


def test_demo_end_to_end_and_extension_filter(tmp_path):
    root = create_demo_folder(tmp_path)
    catalog = scan(root)
    result = ExactDuplicateService().analyze(catalog.snapshot())
    assert len(catalog) == 6
    assert len(result.exact_groups) == 2
    assert result.files_hashed == 4
    assert not result.issues
    cross_extension = next(
        group
        for group in result.exact_groups
        if any(record.extension == ".md" for record in group.members)
    )
    assert {record.extension for record in cross_extension.members} == {".txt", ".md"}
    for group in result.exact_groups:
        assert group.members[0].modified_ns >= group.members[1].modified_ns
        assert group.recommended_file_id == group.members[0].file_id
        assert len(group.sha256) == 64
    filtered = ExactDuplicateService().analyze(
        catalog.snapshot(FileQuery(extensions=frozenset({"txt"})))
    )
    assert len(filtered.exact_groups) == 1


def test_equal_size_different_content_empty_files_and_shortcuts(tmp_path):
    for name, content in {
        "a.bin": b"abc",
        "renamed.data": b"abc",
        "different.bin": b"xyz",
        "empty.txt": b"",
        "empty.other": b"",
        "shortcut.lnk": b"abc",
    }.items():
        (tmp_path / name).write_bytes(content)
    result = ExactDuplicateService().analyze(scan(tmp_path).snapshot())
    assert len(result.exact_groups) == 2
    groups = [{record.name for record in group.members} for group in result.exact_groups]
    assert {"a.bin", "renamed.data"} in groups
    assert {"empty.txt", "empty.other"} in groups
    assert result.files_hashed == 5


def test_changed_file_never_becomes_a_confirmed_duplicate(tmp_path):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_bytes(b"same")
    catalog = scan(tmp_path)
    (tmp_path / "b.txt").write_bytes(b"changed after scanning")
    result = ExactDuplicateService().analyze(catalog.snapshot())
    assert result.exact_groups == ()
    assert any(issue.code == "changed" for issue in result.issues)


def test_path_and_descriptor_ctime_difference_does_not_reject_stable_file(tmp_path, monkeypatch):
    """Regression: Windows stat/fstat may expose different ctime semantics."""
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_bytes(b"identical content")
    catalog = scan(tmp_path)
    original = exact.os.fstat

    def descriptor_stat(fd):
        info = original(fd)
        return SimpleNamespace(
            st_size=info.st_size,
            st_mtime_ns=info.st_mtime_ns,
            st_ctime_ns=info.st_ctime_ns + 123_456,
            st_dev=info.st_dev,
            st_ino=info.st_ino,
            st_mode=info.st_mode,
        )

    monkeypatch.setattr(exact.os, "fstat", descriptor_stat)
    result = ExactDuplicateService().analyze(catalog.snapshot())
    assert len(result.exact_groups) == 1
    assert not result.issues


def test_file_changed_after_its_hash_is_revalidated(tmp_path, monkeypatch):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_bytes(b"same")
    catalog = scan(tmp_path)
    original = exact.hash_record
    already_hashed = []

    def hash_then_change_previous(record, cancel):
        digest = original(record, cancel)
        if already_hashed:
            already_hashed[0].path.write_bytes(b"later change")
        already_hashed.append(record)
        return digest

    monkeypatch.setattr(exact, "hash_record", hash_then_change_previous)
    result = ExactDuplicateService().analyze(catalog.snapshot())
    assert not result.exact_groups
    assert any(issue.code == "changed" for issue in result.issues)


def test_missing_file_is_warning_and_other_duplicate_group_survives(tmp_path):
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_bytes(b"same")
    catalog = scan(tmp_path)
    (tmp_path / "c.txt").unlink()
    result = ExactDuplicateService().analyze(catalog.snapshot())
    assert len(result.exact_groups) == 1
    assert len(result.exact_groups[0].members) == 2
    assert len(result.issues) == 1


def test_cancel_during_comparison_discards_partial_result(tmp_path):
    root = create_demo_folder(tmp_path)
    catalog = scan(root)
    cancel = Event()

    def stop_after_first(update):
        if update.completed == 1:
            cancel.set()

    with pytest.raises(OperationCancelled):
        ExactDuplicateService().analyze(catalog.snapshot(), cancel, stop_after_first)
