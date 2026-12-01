"""Phase 3 plan/validation regressions adapted to the consolidated recycle API."""

from dataclasses import FrozenInstanceError
from threading import Event
from types import SimpleNamespace

import pytest
from test_desktop import wait_for
from test_full_desktop import window_with_scan
from test_recycling import FakeRecycleBackend, fixture_catalog, service

from filewise.core.recycling import windows
from filewise.core.recycling.windows import UnsupportedRecycleError, WindowsRecycleBackend


def test_reviewed_plan_captures_state_and_is_immutable(tmp_path):
    catalog = fixture_catalog(tmp_path)
    record = catalog.query()[0]
    plan = service().prepare(catalog, [record.file_id])
    assert plan.scan_id == catalog.scan_id
    assert plan.catalog_revision == catalog.revision
    assert plan.records == (record,)
    assert plan.records[0].state == record.state
    assert plan.records[0].ctime_ns == record.ctime_ns
    with pytest.raises(FrozenInstanceError):
        plan.catalog_revision = 100


def test_new_review_invalidates_previous_plan(tmp_path):
    catalog = fixture_catalog(tmp_path)
    recycler = service()
    records = catalog.query()
    first = recycler.prepare(catalog, [records[0].file_id])
    second = recycler.prepare(catalog, [records[1].file_id])
    with pytest.raises(ValueError, match="expired"):
        recycler.execute(first, confirmed=True)
    receipt = recycler.execute(second, confirmed=True)
    assert receipt.recycled_ids == (records[1].file_id,)
    assert records[0].path.exists()


def test_cancellation_before_execution_never_calls_backend(tmp_path):
    catalog = fixture_catalog(tmp_path)
    backend = FakeRecycleBackend()
    recycler = service(backend)
    plan = recycler.prepare(catalog, [record.file_id for record in catalog.query()])
    cancel = Event()
    cancel.set()
    receipt = recycler.execute(plan, confirmed=True, cancel=cancel)
    assert not backend.calls
    assert all(outcome.status == "cancelled" for outcome in receipt.outcomes)
    assert all(record.path.exists() for record in plan.records)


def test_file_replaced_with_directory_is_not_recycled(tmp_path):
    catalog = fixture_catalog(tmp_path)
    backend = FakeRecycleBackend()
    recycler = service(backend)
    record = catalog.query()[0]
    plan = recycler.prepare(catalog, [record.file_id])
    record.path.unlink()
    record.path.mkdir()
    receipt = recycler.execute(plan, confirmed=True)
    assert not backend.calls
    assert receipt.outcomes[0].status == "stale"
    assert record.path.is_dir()


def test_linked_ancestor_is_refused_before_review(tmp_path, monkeypatch):
    catalog = fixture_catalog(tmp_path)
    monkeypatch.setattr("filewise.core.recycling.service.has_link_ancestor", lambda path: True)
    with pytest.raises(UnsupportedRecycleError, match="Linked"):
        service().prepare(catalog, [catalog.query()[0].file_id])


def test_native_adapter_rejects_unsupported_platform(tmp_path, monkeypatch):
    record = fixture_catalog(tmp_path).query()[0]
    monkeypatch.setattr(windows, "os", SimpleNamespace(name="posix"))
    with pytest.raises(UnsupportedRecycleError, match="Windows"):
        WindowsRecycleBackend().check_supported(record)
    assert record.path.exists()


@pytest.mark.parametrize("change", ["revision", "scan"])
def test_changed_catalog_requires_new_review(qapp, tmp_path, monkeypatch, change):
    from PySide6.QtWidgets import QMessageBox

    window = window_with_scan(qapp, tmp_path)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    try:
        window._select_older_copies()
        catalog = window.result.scan.catalog
        plan = window.recycler.prepare(catalog, window._selected)
        if change == "revision":
            catalog.add(catalog.query()[0])
        else:
            window.start_scan()
            wait_for(qapp, lambda: window._job is None)
        window._start_recycling(plan)
        assert window._recycle_job is None
        assert not window.recycler.backend.calls
        assert warnings and "Results changed" in warnings[0]
    finally:
        window.close()
