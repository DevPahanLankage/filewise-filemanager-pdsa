from dataclasses import FrozenInstanceError
from threading import Event
from types import SimpleNamespace

import pytest

from filewise.contracts.models import ScanOptions
from filewise.core.recycling import adapter
from filewise.core.recycling.adapter import (
    RecyclingAdapterError,
    UnsupportedRecyclingPlatformError,
    WindowsRecycleBinAdapter,
)
from filewise.core.recycling.plan import RecyclingPlan
from filewise.core.recycling.service import (
    RecyclingPlanError,
    RecyclingService,
    RecyclingStatus,
)
from filewise.core.recycling.validation import (
    RecyclingValidationError,
    validate_planned_file,
)
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def create_records(tmp_path):
    (tmp_path / "first.txt").write_text("first", encoding="utf-8")
    (tmp_path / "second.txt").write_text("second", encoding="utf-8")

    scanner = ScanService(ScanPolicy(protected_roots=()))
    result = scanner.scan(ScanOptions((tmp_path,)))

    return result.catalog, result.catalog.query()


def test_plan_captures_selected_file_states(tmp_path):
    catalog, records = create_records(tmp_path)

    plan = RecyclingPlan.create(
        catalog.scan_id,
        catalog.revision,
        (records[0],),
    )

    planned = plan.files[0]

    assert plan.scan_id == catalog.scan_id
    assert plan.catalog_revision == catalog.revision
    assert planned.file_id == records[0].file_id
    assert planned.path == records[0].path
    assert planned.state == records[0].state
    assert planned.ctime_ns == records[0].ctime_ns


def test_plan_rejects_empty_selection():
    with pytest.raises(ValueError, match="Select at least one"):
        RecyclingPlan.create("scan-1", 0, ())


def test_plan_rejects_records_from_another_scan(tmp_path):
    catalog, records = create_records(tmp_path)

    with pytest.raises(ValueError, match="same scan"):
        RecyclingPlan.create(
            "another-scan",
            catalog.revision,
            (records[0],),
        )


def test_plan_rejects_duplicate_file_ids(tmp_path):
    catalog, records = create_records(tmp_path)

    with pytest.raises(ValueError, match="duplicate files"):
        RecyclingPlan.create(
            catalog.scan_id,
            catalog.revision,
            (records[0], records[0]),
        )


def test_plan_rejects_negative_catalog_revision(tmp_path):
    catalog, records = create_records(tmp_path)

    with pytest.raises(ValueError, match="cannot be negative"):
        RecyclingPlan.create(
            catalog.scan_id,
            -1,
            (records[0],),
        )


def test_plan_is_immutable(tmp_path):
    catalog, records = create_records(tmp_path)

    plan = RecyclingPlan.create(
        catalog.scan_id,
        catalog.revision,
        (records[0],),
    )

    with pytest.raises(FrozenInstanceError):
        plan.catalog_revision = 100


def create_plan(tmp_path):
    catalog, records = create_records(tmp_path)
    plan = RecyclingPlan.create(
        catalog.scan_id,
        catalog.revision,
        (records[0],),
    )
    return catalog, plan, plan.files[0]


def test_validation_accepts_unchanged_file(tmp_path):
    catalog, plan, planned = create_plan(tmp_path)

    validate_planned_file(
        planned,
        plan.scan_id,
        ScanPolicy(protected_roots=()),
    )


def test_validation_rejects_different_scan(tmp_path):
    _, plan, planned = create_plan(tmp_path)

    with pytest.raises(RecyclingValidationError, match="different scan"):
        validate_planned_file(
            planned,
            "another-scan",
            ScanPolicy(protected_roots=()),
        )


def test_validation_rejects_modified_file(tmp_path):
    _, plan, planned = create_plan(tmp_path)

    planned.path.write_text("changed content", encoding="utf-8")

    with pytest.raises(RecyclingValidationError, match="changed"):
        validate_planned_file(
            planned,
            plan.scan_id,
            ScanPolicy(protected_roots=()),
        )


def test_validation_rejects_missing_file(tmp_path):
    _, plan, planned = create_plan(tmp_path)

    planned.path.unlink()

    with pytest.raises(RecyclingValidationError, match="unavailable"):
        validate_planned_file(
            planned,
            plan.scan_id,
            ScanPolicy(protected_roots=()),
        )


def test_validation_rejects_protected_location(tmp_path):
    protected = tmp_path / "protected"
    protected.mkdir()
    path = protected / "important.txt"
    path.write_text("important", encoding="utf-8")

    catalog = ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((protected,))).catalog

    record = catalog.query()[0]
    plan = RecyclingPlan.create(
        catalog.scan_id,
        catalog.revision,
        (record,),
    )

    policy = ScanPolicy(protected_roots=(protected,))

    with pytest.raises(RecyclingValidationError, match="protected"):
        validate_planned_file(plan.files[0], plan.scan_id, policy)


def test_windows_adapter_rejects_unsupported_platform(monkeypatch, tmp_path):
    path = tmp_path / "important.txt"
    path.write_text("keep this file", encoding="utf-8")

    monkeypatch.setattr(
        adapter,
        "os",
        SimpleNamespace(name="posix"),
    )

    with pytest.raises(UnsupportedRecyclingPlatformError):
        WindowsRecycleBinAdapter().recycle(path)

    assert path.exists()
    assert path.read_text(encoding="utf-8") == "keep this file"


def test_windows_adapter_calls_send2trash(monkeypatch, tmp_path):
    path = tmp_path / "important.txt"
    path.write_text("keep this file", encoding="utf-8")

    calls = []

    def fake_send2trash(file_path):
        calls.append(file_path)

    monkeypatch.setattr(
        adapter,
        "os",
        SimpleNamespace(name="nt"),
    )
    monkeypatch.setattr("send2trash.send2trash", fake_send2trash)

    WindowsRecycleBinAdapter().recycle(path)

    assert calls == [str(path)]
    assert path.exists()


def test_windows_adapter_reports_recycling_failure(monkeypatch, tmp_path):
    path = tmp_path / "important.txt"
    path.write_text("keep this file", encoding="utf-8")

    def fake_send2trash(file_path):
        raise OSError("Recycle Bin unavailable")

    monkeypatch.setattr(
        adapter,
        "os",
        SimpleNamespace(name="nt"),
    )
    monkeypatch.setattr("send2trash.send2trash", fake_send2trash)

    with pytest.raises(RecyclingAdapterError, match="Recycle Bin unavailable"):
        WindowsRecycleBinAdapter().recycle(path)

    assert path.exists()
    assert path.read_text(encoding="utf-8") == "keep this file"


def test_service_rejects_changed_catalogue(tmp_path):
    catalog, plan, _ = create_plan(tmp_path)

    catalog.add(catalog.query()[0])

    service = RecyclingService(
        policy=ScanPolicy(protected_roots=()),
    )

    with pytest.raises(RecyclingPlanError):
        service.recycle(plan, catalog)


def test_service_recycles_file_and_updates_catalogue(tmp_path):
    catalog, plan, planned = create_plan(tmp_path)
    recycled_paths = []

    class FakeAdapter:
        def recycle(self, path):
            recycled_paths.append(path)

    service = RecyclingService(
        policy=ScanPolicy(protected_roots=()),
        adapter=FakeAdapter(),
    )

    result = service.recycle(plan, catalog)

    assert result.recycled_count == 1
    assert result.failed_count == 0
    assert result.outcomes[0].status is RecyclingStatus.RECYCLED
    assert recycled_paths == [planned.path]
    with pytest.raises(KeyError):
        catalog.get(planned.file_id)
    assert planned.path.exists()


def test_service_keeps_catalogue_entry_when_recycling_fails(tmp_path):
    catalog, plan, planned = create_plan(tmp_path)

    class FailingAdapter:
        def recycle(self, path):
            raise RecyclingAdapterError("Simulated recycling failure.")

    service = RecyclingService(
        policy=ScanPolicy(protected_roots=()),
        adapter=FailingAdapter(),
    )

    result = service.recycle(plan, catalog)

    assert result.recycled_count == 0
    assert result.failed_count == 1
    assert result.outcomes[0].status is RecyclingStatus.FAILED
    assert catalog.get(planned.file_id) == catalog.query()[0]
    assert planned.path.exists()


def test_service_cancellation_keeps_files_untouched(tmp_path):
    catalog, plan, planned = create_plan(tmp_path)
    cancel = Event()
    cancel.set()

    class FakeAdapter:
        def recycle(self, path):
            pytest.fail("Adapter must not run after cancellation.")

    service = RecyclingService(
        policy=ScanPolicy(protected_roots=()),
        adapter=FakeAdapter(),
    )

    result = service.recycle(plan, catalog, cancel=cancel)

    assert result.cancelled is True
    assert result.cancelled_count == 1
    assert result.recycled_count == 0
    assert planned.path.exists()
    assert catalog.get(planned.file_id) == catalog.query()[0]


def test_service_preserves_partial_results_when_cancelled(tmp_path):
    catalog, records = create_records(tmp_path)
    plan = RecyclingPlan.create(
        catalog.scan_id,
        catalog.revision,
        records,
    )
    cancel = Event()
    recycled_paths = []

    class FakeAdapter:
        def recycle(self, path):
            recycled_paths.append(path)
            cancel.set()

    service = RecyclingService(
        policy=ScanPolicy(protected_roots=()),
        adapter=FakeAdapter(),
    )

    result = service.recycle(plan, catalog, cancel=cancel)

    assert result.cancelled is True
    assert result.recycled_count == 1
    assert result.cancelled_count == 1
    assert recycled_paths == [records[0].path]
    assert records[0].path.exists()
    assert records[1].path.exists()

    with pytest.raises(KeyError):
        catalog.get(records[0].file_id)

    assert catalog.get(records[1].file_id) == records[1]
