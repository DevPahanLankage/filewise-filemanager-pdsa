from time import monotonic

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from filewise.contracts.models import OperationCancelled
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder
from filewise.ui.window import MainWindow


def wait_for(qapp, condition, timeout=10):
    deadline = monotonic() + timeout
    while not condition():
        qapp.processEvents()
        QTest.qWait(5)
        assert monotonic() < deadline, "Desktop background job did not finish"


def test_desktop_real_scan_filter_selection_sync_and_avl(qapp, tmp_path):
    root = create_demo_folder(tmp_path)
    window = MainWindow(ScanService(ScanPolicy(protected_roots=())))
    window.add_folder(root)
    window.show()
    QTest.mouseClick(window.scan_button, Qt.MouseButton.LeftButton)
    wait_for(qapp, lambda: window._job is None)
    try:
        assert window.result is not None
        assert window.result.analysis.related_groups
        assert window.files_tree.topLevelItemCount() == 6
        assert window.duplicates_tree.topLevelItemCount() == 2
        assert window.avl_tree.topLevelItemCount() == 1
        duplicate = window.duplicates_tree.topLevelItem(0).child(0)
        duplicate.setCheckState(0, Qt.CheckState.Checked)
        file_id = duplicate.data(0, Qt.ItemDataRole.UserRole)
        assert window._selected == {file_id}
        assert all(
            item.checkState(0) == Qt.CheckState.Checked for item in window._file_items[file_id]
        )
        assert window.selection_text.text().startswith("1 selected")
        window.extensions.setText(".txt")
        QTest.mouseClick(window.apply_button, Qt.MouseButton.LeftButton)
        wait_for(qapp, lambda: window._job is None)
        assert window.files_tree.topLevelItemCount() == 5
        assert window.duplicates_tree.topLevelItemCount() == 1
        assert not window._selected
        # Applying filters preserves the complete AVL index, not just visible records.
        assert window.result.scan.catalog.index.record_count == 6
    finally:
        window.close()
        qapp.processEvents()


def test_close_cancels_worker_before_destroying_window(qapp, tmp_path):
    class WaitingScanner:
        def scan(self, options, cancel, progress):
            cancel.wait(5)
            raise OperationCancelled

    window = MainWindow(WaitingScanner())
    window.add_folder(tmp_path)
    window.show()
    window.start_scan()
    assert window._job is not None
    window.close()
    wait_for(qapp, lambda: window._job is None and not window.isVisible())
    assert window.result is None
