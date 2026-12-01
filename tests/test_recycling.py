import os
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from filewise.contracts.models import RecycleOutcome, ScanOptions
from filewise.core.recycling.service import RecycleService
from filewise.core.recycling.windows import WindowsRecycleBackend
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


class FakeRecycleBackend:
    """A test-only move to a fixture subfolder, never an OS recycle operation."""

    def __init__(self, fail_names=()):
        self.calls = []
        self.fail_names = fail_names

    def check_supported(self, record):
        pass

    def recycle(self, record):
        self.calls.append(record.file_id)
        if record.name in self.fail_names:
            raise PermissionError("Locked fixture")
        destination = record.path.parent / "fake-bin"
        destination.mkdir(exist_ok=True)
        record.path.rename(destination / record.name)
        return RecycleOutcome(record.file_id, record.path, "recycled", "Moved fixture.")


def fixture_catalog(root, names=("a.txt", "b.txt")):
    for name in names:
        (root / name).write_text("Example file content", encoding="utf-8")
    return ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((root,))).catalog


def service(backend=None):
    return RecycleService(backend or FakeRecycleBackend(), ScanPolicy(protected_roots=()))


def test_prepare_deduplicates_and_never_moves_files(tmp_path):
    catalog = fixture_catalog(tmp_path)
    backend = FakeRecycleBackend()
    recycler = service(backend)
    records = catalog.query()
    plan = recycler.prepare(catalog, [records[0].file_id] * 2 + [records[1].file_id])
    assert len(plan.records) == 2
    assert plan.selected_bytes == sum(record.size_bytes for record in records)
    assert not backend.calls
    assert all(record.path.exists() for record in records)
    with pytest.raises(ValueError, match="explicitly confirmed"):
        recycler.execute(plan)
    assert not backend.calls


def test_replay_and_forged_plans_are_refused(tmp_path):
    catalog = fixture_catalog(tmp_path)
    recycler = service()
    plan = recycler.prepare(catalog, [r.file_id for r in catalog.query()])
    with pytest.raises(ValueError, match="expired"):
        recycler.execute(replace(plan, records=plan.records[:1]), confirmed=True)
    plan = recycler.prepare(catalog, [r.file_id for r in catalog.query()])
    result = recycler.execute(plan, confirmed=True)
    assert len(result.recycled_ids) == 2
    with pytest.raises(ValueError, match="already used"):
        recycler.execute(plan, confirmed=True)


def test_changed_and_missing_inputs_are_not_recycled(tmp_path):
    catalog = fixture_catalog(tmp_path)
    backend = FakeRecycleBackend()
    recycler = service(backend)
    plan = recycler.prepare(catalog, [r.file_id for r in catalog.query()])
    plan.records[0].path.write_text("Changed to different content", encoding="utf-8")
    plan.records[1].path.unlink()
    result = recycler.execute(plan, confirmed=True)
    assert not backend.calls
    assert not result.recycled_ids
    assert all(item.status in {"stale", "failed"} for item in result.outcomes)


def test_partial_failure_and_cancel_preserve_accurate_receipt(tmp_path):
    catalog = fixture_catalog(tmp_path, ("a.txt", "b.txt", "c.txt"))
    backend = FakeRecycleBackend(fail_names={"b.txt"})
    recycler = service(backend)
    plan = recycler.prepare(catalog, [r.file_id for r in catalog.query()])
    result = recycler.execute(plan, confirmed=True)
    assert [item.status for item in result.outcomes] == ["recycled", "failed", "recycled"]
    assert (tmp_path / "b.txt").exists()


def test_cancel_after_one_move_returns_completed_and_unattempted_outcomes(tmp_path):
    catalog = fixture_catalog(tmp_path)
    backend = FakeRecycleBackend()
    recycler = service(backend)
    plan = recycler.prepare(catalog, [r.file_id for r in catalog.query()])
    cancel = Event()

    def stop(update):
        cancel.set()

    result = recycler.execute(plan, confirmed=True, cancel=cancel, progress=stop)
    assert [item.status for item in result.outcomes] == ["recycled", "cancelled"]
    assert plan.records[1].path.exists()
    assert len(backend.calls) == 1


def test_protected_or_unscanned_selections_cannot_be_reviewed(tmp_path):
    catalog = fixture_catalog(tmp_path)
    recycler = RecycleService(FakeRecycleBackend(), ScanPolicy(protected_roots=(tmp_path,)))
    with pytest.raises(ValueError, match="excluded"):
        recycler.prepare(catalog, [catalog.query()[0].file_id])
    with pytest.raises(ValueError):
        service().prepare(catalog, ["not-in-catalog"])
    with pytest.raises(ValueError):
        service().prepare(catalog, [])


def test_error_after_move_is_indeterminate_not_a_false_failure(tmp_path):
    class UnknownOutcome(FakeRecycleBackend):
        def recycle(self, record):
            super().recycle(record)
            raise OSError("Native receipt unavailable")

    catalog = fixture_catalog(tmp_path, ("one.txt",))
    recycler = service(UnknownOutcome())
    plan = recycler.prepare(catalog, [catalog.query()[0].file_id])
    result = recycler.execute(plan, confirmed=True)
    assert result.outcomes[0].status == "indeterminate"
    assert not result.recycled_ids
    assert len(catalog) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing semantics")
def test_file_open_for_writing_is_not_recycled(tmp_path, monkeypatch):
    import win32con
    import win32file

    catalog = fixture_catalog(tmp_path, ("locked.txt",))
    record = catalog.query()[0]
    backend = WindowsRecycleBackend()
    monkeypatch.setattr(backend, "check_supported", lambda record: None)
    recycler = service(backend)
    plan = recycler.prepare(catalog, [record.file_id])
    handle = win32file.CreateFile(
        str(record.path),
        win32con.GENERIC_WRITE,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
        None,
        win32con.OPEN_EXISTING,
        0,
        None,
    )
    try:
        result = recycler.execute(plan, confirmed=True)
        assert result.outcomes[0].status == "failed"
        assert record.path.exists()
    finally:
        handle.Close()


@pytest.mark.skipif(os.name != "nt", reason="Windows COM adapter")
def test_native_adapter_vetoes_permanent_deletion(tmp_path, monkeypatch):
    import pythoncom
    from win32com.shell import shell

    record = fixture_catalog(tmp_path).query()[0]
    backend = WindowsRecycleBackend()
    monkeypatch.setattr(backend, "check_supported", lambda record: None)

    class Operation:
        def SetOperationFlags(self, flags):
            assert flags & 0x00080000  # FOFX_RECYCLEONDELETE
            assert flags & 0x20000000  # FOFX_ADDUNDORECORD
            assert flags & 0x2000  # FOF_NO_CONNECTED_ELEMENTS: reviewed paths only

        def DeleteItem(self, item, sink):
            self.sink = sink

        def PerformOperations(self):
            self.sink.PreDeleteItem(0, object())
            raise AssertionError("Permanent-deletion veto did not run")

    monkeypatch.setattr(pythoncom, "CoCreateInstance", lambda *args: Operation())
    monkeypatch.setattr(pythoncom, "WrapObject", lambda sink, interface: sink)
    monkeypatch.setattr(shell, "SHCreateItemFromParsingName", lambda *args: object())
    result = backend.recycle(record)
    assert result.status == "failed"
    assert record.path.exists()


@pytest.mark.windows_recycle
def test_real_windows_recycle_of_disposable_file():
    """Opt-in only. Never empty the bin or touch existing user documents."""
    from tempfile import TemporaryDirectory

    base = Path(__file__).resolve().parents[1] / "artifacts" / "native-recycle"
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="filewise-disposable-", dir=base) as folder:
        root = Path(folder)
        assert root.resolve().is_relative_to(base.resolve())
        catalog = fixture_catalog(root, ("FileWise disposable native test.txt",))
        recycler = RecycleService()
        record = catalog.query()[0]
        plan = recycler.prepare(catalog, [record.file_id])
        result = recycler.execute(plan, confirmed=True)
        assert result.outcomes[0].status == "recycled", result.outcomes[0].detail
        assert not record.path.exists()
