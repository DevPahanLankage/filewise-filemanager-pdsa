from dataclasses import replace

from PySide6.QtCore import Qt
from test_desktop import wait_for
from test_recycling import FakeRecycleBackend

from filewise.contracts.models import DiffBlock, DocumentDiff, Issue, OperationCancelled
from filewise.core.recycling.service import RecycleService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder
from filewise.ui.review import RecycleReview
from filewise.ui.window import MainWindow


def window_with_scan(qapp, tmp_path, backend=None):
    root = create_demo_folder(tmp_path)
    window = MainWindow(
        ScanService(ScanPolicy(protected_roots=())),
        RecycleService(backend or FakeRecycleBackend(), ScanPolicy(protected_roots=())),
    )
    window.add_folder(root)
    window.show()
    window.start_scan()
    wait_for(qapp, lambda: window._job is None)
    return window


def test_related_selection_and_pair_evidence(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        group = window.related_tree.topLevelItem(0)
        window.related_tree.setCurrentItem(group)
        assert window.pairs_tree.topLevelItemCount() == len(
            window.result.analysis.related_groups[0].matches
        )
        leaf = group.child(0)
        leaf.setCheckState(0, Qt.CheckState.Checked)
        file_id = leaf.data(0, Qt.ItemDataRole.UserRole)
        assert all(
            item.checkState(0) == Qt.CheckState.Checked for item in window._file_items[file_id]
        )
        assert window.selection_text.text().startswith("1 selected")
        assert window.recycle_button.isEnabled()
    finally:
        window.close()


def test_comparison_workflow_and_filter_invalidation(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        records = {record.name: record for record in window.result.records}
        window.compare_left.setCurrentIndex(
            window.compare_left.findData(records["project-notes.txt"].file_id)
        )
        window.compare_right.setCurrentIndex(
            window.compare_right.findData(records["project-notes-v2.txt"].file_id)
        )
        assert window.compare_button.isEnabled()
        window._start_comparison()
        assert not window.scan_button.isEnabled()
        wait_for(qapp, lambda: window._comparison_job is None)
        assert "ADDED" in window.compare_right_output.toPlainText()
        assert "Next: add document similarity." in window.compare_right_output.toPlainText()
        other_id = records["project-notes-copy.txt"].file_id
        window.compare_right.setCurrentIndex(window.compare_right.findData(other_id))
        assert not window.compare_right_output.toPlainText()
        assert window._last_diff is None
        window.compare_right.setCurrentIndex(
            window.compare_right.findData(records["project-notes-v2.txt"].file_id)
        )
        window._start_comparison()
        wait_for(qapp, lambda: window._comparison_job is None)
        assert "ADDED" in window.compare_right_output.toPlainText()
        window.extensions.setText(".txt")
        window.apply_filters()
        wait_for(qapp, lambda: window._job is None)
        assert window._last_diff is None
        assert not window.compare_right_output.toPlainText()
    finally:
        window.close()


def test_partial_diff_shows_available_blocks_and_coverage_warning(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        issue = Issue(tmp_path / "example.pdf", "partial_text", "One page has no text layer")
        diff = DocumentDiff(
            "left", "right", (DiffBlock("added", 0, 0, (), ("Available text\n",)),), (issue,), False
        )
        window._on_comparison_completed(diff)
        assert "Available text" in window.compare_right_output.toPlainText()
        assert "no text layer" in window.comparison_notice.text()
        assert window.status_pill.text() == "Comparison incomplete"
    finally:
        window.close()


def test_review_cancel_does_not_move_any_file(qapp, tmp_path, monkeypatch):
    backend = FakeRecycleBackend()
    window = window_with_scan(qapp, tmp_path, backend)
    try:
        window._select_older_copies()
        monkeypatch.setattr(RecycleReview, "exec", lambda dialog: 0)
        window._review_selection()
        assert not backend.calls
        assert all(record.path.exists() for record in window.result.records)
    finally:
        window.close()


def test_review_requires_checkbox_and_explicit_action(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        window._select_older_copies()
        plan = window.recycler.prepare(window.result.scan.catalog, window._selected)
        dialog = RecycleReview(plan, str(plan.selected_bytes), parent=window)
        assert not dialog.confirm_button.isEnabled()
        dialog.reviewed.setChecked(True)
        assert dialog.confirm_button.isEnabled()
        assert all(record.path.exists() for record in plan.records)
        dialog.reject()
    finally:
        window.close()


def test_recycling_updates_catalog_avl_groups_and_receipt(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        window._select_older_copies()
        selected = set(window._selected)
        assert len(selected) == 2
        plan = window.recycler.prepare(window.result.scan.catalog, selected)
        window._start_recycling(plan)
        wait_for(qapp, lambda: window._recycle_job is None)
        assert len(window.result.scan.catalog) == 4
        assert window.result.scan.catalog.index.record_count == 4
        window.result.scan.catalog.index.validate()
        assert not window.result.analysis.exact_groups
        assert not window._selected
        assert window.recycle_results.topLevelItemCount() == 2
        assert all(window.recycle_results.topLevelItem(i).text(1) == "recycled" for i in range(2))
        assert len(window.result.analysis.related_groups[0].members) == 2
    finally:
        window.close()


def test_missing_related_results_have_an_explicit_empty_state(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        window.result = replace(
            window.result,
            analysis=replace(window.result.analysis, related_groups=(), related_complete=False),
        )
        window._render_results()
        assert window.related_tree.topLevelItemCount() == 1
        assert "incomplete" in window.related_notice.text().lower()
        assert "incomplete" in window.related_tree.topLevelItem(0).text(0).lower()
    finally:
        window.close()


def test_close_during_comparison_waits_for_worker(qapp, tmp_path, monkeypatch):
    from filewise.application import workers

    class WaitingComparison:
        def compare(self, left, right, cancel, progress):
            cancel.wait(5)
            raise OperationCancelled

    monkeypatch.setattr(workers, "ComparisonService", WaitingComparison)
    window = window_with_scan(qapp, tmp_path)
    window.compare_left.setCurrentIndex(1)
    window.compare_right.setCurrentIndex(2)
    window._start_comparison()
    window.close()
    wait_for(qapp, lambda: window._comparison_job is None and not window.isVisible())


def test_partial_recycling_failure_keeps_failed_file_and_correct_groups(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path, FakeRecycleBackend({"project-notes.txt"}))
    try:
        window._select_older_copies()
        plan = window.recycler.prepare(window.result.scan.catalog, window._selected)
        window._start_recycling(plan)
        wait_for(qapp, lambda: window._recycle_job is None)
        assert len(window.result.scan.catalog) == 5
        window.result.scan.catalog.index.validate()
        assert len(window.result.analysis.exact_groups) == 1
        assert {window.recycle_results.topLevelItem(i).text(1) for i in range(2)} == {
            "recycled",
            "failed",
        }
    finally:
        window.close()


def test_close_during_partial_recycling_preserves_receipt_and_waits(qapp, tmp_path):
    from threading import Event

    class WaitingBackend(FakeRecycleBackend):
        entered = Event()
        release = Event()

        def recycle(self, record):
            result = super().recycle(record)
            self.entered.set()
            self.release.wait(5)
            return result

    backend = WaitingBackend()
    window = window_with_scan(qapp, tmp_path, backend)
    window._select_older_copies()
    plan = window.recycler.prepare(window.result.scan.catalog, window._selected)
    window._start_recycling(plan)
    wait_for(qapp, backend.entered.is_set)
    window.close()
    assert window._recycle_job is not None
    backend.release.set()
    wait_for(qapp, lambda: window._recycle_job is None and not window.isVisible())
    assert len(window.result.scan.catalog) == 5
    assert window._needs_rescan
    assert {window.recycle_results.topLevelItem(i).text(1) for i in range(2)} == {
        "recycled",
        "cancelled",
    }


def test_numeric_sorting_and_filtered_selection_size(qapp, tmp_path):
    window = window_with_scan(qapp, tmp_path)
    try:
        window.files_tree.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        sizes = [
            window.files_tree.topLevelItem(i).data(1, Qt.ItemDataRole.UserRole + 1)
            for i in range(window.files_tree.topLevelItemCount())
        ]
        assert sizes == sorted(sizes)
        window._select_older_copies()
        assert len(window._selected) == 2
        expected = sum(
            window.result.scan.catalog.get(file_id).size_bytes for file_id in window._selected
        )
        from filewise.ui.window import format_size

        assert format_size(expected) in window.selection_text.text()
    finally:
        window.close()


def test_historical_file_date_does_not_break_results(qapp, tmp_path):
    import os

    from filewise.application.workers import JobResult
    from filewise.contracts.models import ScanOptions
    from filewise.core.analysis.service import AnalysisService

    path = tmp_path / "historical.txt"
    path.write_text("A historical document", encoding="utf-8")
    os.utime(path, ns=(-1_000_000_000, -1_000_000_000))
    scan = ScanService(ScanPolicy(protected_roots=())).scan(ScanOptions((tmp_path,)))
    snapshot = scan.catalog.snapshot()
    window = MainWindow()
    try:
        window._on_completed(
            JobResult(scan, snapshot.records, AnalysisService().analyze(snapshot), 0)
        )
        assert window.files_tree.topLevelItemCount() == 1
        assert "1969" in window.files_tree.topLevelItem(0).text(2) or "1970" in (
            window.files_tree.topLevelItem(0).text(2)
        )
    finally:
        window.close()


def test_extreme_date_filter_is_reported_without_starting_worker(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QMessageBox

    window = MainWindow()
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    try:
        window.add_folder(tmp_path)
        window.use_dates.setChecked(True)
        window.date_to.setDate(QDate(9999, 12, 31))
        window.start_scan()
        assert window._job is None
        assert warnings
    finally:
        window.close()
