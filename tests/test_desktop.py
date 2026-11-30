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
        # Verify that related-file analysis is displayed in the UI.
        related_groups = window.result.analysis.related_groups
        assert window.related_tree.topLevelItemCount() == len(related_groups)
        assert window.tabs.tabText(3) == f"Related files ({len(related_groups)})"
        for position, group in enumerate(related_groups):
            group_item = window.related_tree.topLevelItem(position)
            assert group_item.childCount() == len(group.members)
            assert group_item.text(1) == f"{group.average_similarity:.1%}"
            # Verify that the UI preserves the newest-first order.
            displayed_names = [
                group_item.child(index).text(0)
                for index in range(group_item.childCount())
            ]
            expected_names = [record.name for record in group.members]
            assert displayed_names == expected_names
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


def test_select_older_copies(qapp, tmp_path):
    root = create_demo_folder(tmp_path)
    window = MainWindow(ScanService(ScanPolicy(protected_roots=())))
    window.add_folder(root)
    window.show()

    QTest.mouseClick(window.scan_button, Qt.MouseButton.LeftButton)
    wait_for(qapp, lambda: window._job is None)

    try:
        assert window.result is not None

        groups = window.result.analysis.exact_groups
        assert groups

        expected_older_ids = {
            record.file_id
            for group in groups
            for record in group.members
            if record.modified_ns < max(
                member.modified_ns for member in group.members
            )
        }

        # Make sure the test data contains at least one older copy.
        assert expected_older_ids

        # Select a file first, to verify the button replaces the old selection.
        first_group = groups[0]
        newest_record = max(first_group.members, key=lambda r: r.modified_ns)
        window._file_items[newest_record.file_id][0].setCheckState(
            0, Qt.CheckState.Checked
        )

        QTest.mouseClick(
            window.select_older_button,
            Qt.MouseButton.LeftButton,
        )

        assert window._selected == expected_older_ids

        # Check that selection is consistent in both file trees.
        for file_id, items in window._file_items.items():
            expected_state = (
                Qt.CheckState.Checked
                if file_id in expected_older_ids
                else Qt.CheckState.Unchecked
            )
            assert all(
                item.checkState(0) == expected_state
                for item in items
            )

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
