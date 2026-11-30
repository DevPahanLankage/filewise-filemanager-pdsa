from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from filewise.application.workers import (
    ComparisonJob,
    JobResult,
    RecyclingJob,
    ScanJob,
)
from filewise.contracts.models import (
    DocumentDiff,
    FileQuery,
    FileRecord,
    Progress,
    ScanOptions,
    path_key,
)
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.indexing.avl import AVLNode
from filewise.core.indexing.demo import operation_demo
from filewise.core.recycling.plan import RecyclingPlan
from filewise.core.recycling.service import RecyclingResult
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder
from filewise.ui.theme import STYLESHEET

USER_ROLE = Qt.ItemDataRole.UserRole


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:,.0f} {unit}" if unit == "B" else f"{value:,.1f} {unit}"
        value /= 1024
    raise AssertionError("Unreachable")


def format_date(timestamp_ns: int | None) -> str:
    if timestamp_ns is None:
        return "Unavailable"
    return datetime.fromtimestamp(timestamp_ns / 1_000_000_000).strftime("%d %b %Y, %H:%M")


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


class FileItem(QTreeWidgetItem):
    def __lt__(self, other: QTreeWidgetItem) -> bool:
        column = self.treeWidget().sortColumn()
        left = self.data(column, USER_ROLE + 1)
        right = other.data(column, USER_ROLE + 1)
        if left is not None and right is not None:
            return left < right
        return self.text(column).casefold() < other.text(column).casefold()


class MainWindow(QMainWindow):
    def __init__(self, scanner: ScanService | None = None) -> None:
        super().__init__()
        self.setWindowTitle("FileWise — File discovery and duplicate review")
        self.resize(1320, 930)
        self.setMinimumSize(1050, 720)
        self.setStyleSheet(STYLESHEET)
        self.scanner = scanner or ScanService()
        self.result: JobResult | None = None
        self._job: ScanJob | None = None
        self._comparison_job: ComparisonJob | None = None
        self._recycling_job: RecyclingJob | None = None
        self._last_recycling_result: RecyclingResult | None = None
        self._selected: set[str] = set()
        self._file_items: dict[str, list[QTreeWidgetItem]] = {}
        self._syncing = False
        self._close_when_done = False
        root = QWidget()
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.pages = QStackedWidget()
        outer.addWidget(self._build_sidebar())
        self.pages.addWidget(self._build_workspace())
        self.pages.addWidget(self._build_avl_page())
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.extensions.textChanged.connect(self._filters_changed)
        self.min_size.valueChanged.connect(self._filters_changed)
        self.max_size.valueChanged.connect(self._filters_changed)
        self.use_dates.toggled.connect(self._filters_changed)
        self.date_from.dateChanged.connect(self._filters_changed)
        self.date_to.dateChanged.connect(self._filters_changed)
        self._update_controls()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(202)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 28, 20, 23)
        brand = QHBoxLayout()
        brand.addWidget(label("▱", "brandMark"))
        brand.addWidget(label("FileWise", "brand"))
        brand.addStretch()
        layout.addLayout(brand)
        layout.addWidget(label("A little order. A lot more clarity.", "sidebarSubtitle"))
        layout.addSpacing(38)
        layout.addWidget(label("YOUR WORKSPACE", "navLabel"))
        layout.addSpacing(9)
        group = QButtonGroup(self)
        for index, title in enumerate(("Folder scan", "AVL explorer")):
            button = QPushButton(title)
            button.setObjectName("navButton")
            button.setCheckable(True)
            group.addButton(button, index)
            layout.addWidget(button)
            if index == 0:
                button.setChecked(True)
        group.idClicked.connect(self.pages.setCurrentIndex)
        layout.addStretch()
        layout.addWidget(label("LOCAL BY DESIGN", "navLabel"))
        layout.addSpacing(8)
        layout.addWidget(label("Your files stay\non your computer.", "sidebarFoot"))
        layout.addSpacing(20)
        layout.addWidget(label("FileWise  /  v0.1\nPDSA coursework", "sidebarFoot"))
        return sidebar

    def _build_workspace(self) -> QWidget:
        page = QWidget()
        page.setObjectName("workspace")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 25, 28, 20)
        layout.setSpacing(15)
        heading = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("FILE DISCOVERY", "eyebrow"))
        titles.addWidget(label("Find duplicates. Keep what matters.", "pageTitle"))
        titles.addWidget(label("Choose folders and review exact copies side by side.", "subtitle"))
        heading.addLayout(titles, 1)
        self.status_pill = label("Ready to scan", "statusPill")
        heading.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(heading)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self.metric_values: list[QLabel] = []
        for title, value, note in (
            ("FILES IN CATALOG", "—", "Across your selected folders"),
            ("EXACT DUPLICATE GROUPS", "—", "Matching size + SHA-256"),
            ("DUPLICATE FILE SIZE", "—", "Extra copies, keeping one per group"),
            ("AVL TREE HEIGHT", "—", "Balanced by modification time"),
        ):
            card = QFrame()
            card.setObjectName("card")
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 13, 16, 13)
            box.addWidget(label(title, "cardLabel"))
            number = label(value, "cardValue")
            self.metric_values.append(number)
            box.addWidget(number)
            box.addWidget(label(note, "cardNote", True))
            metrics.addWidget(card, 1)
        layout.addLayout(metrics)

        controls = QFrame()
        controls.setObjectName("card")
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(17, 14, 17, 14)
        controls_layout.setSpacing(10)
        folder_heading = QHBoxLayout()
        folder_heading.addWidget(label("Folders to scan", "sectionTitle"))
        folder_heading.addStretch()
        self.demo_button = QPushButton("Try demo files")
        self.demo_button.setObjectName("subtle")
        self.demo_button.clicked.connect(self.load_demo)
        self.add_button = QPushButton("+ Add folder")
        self.add_button.clicked.connect(self._choose_folder)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self._remove_folders)
        folder_heading.addWidget(self.demo_button)
        folder_heading.addWidget(self.add_button)
        folder_heading.addWidget(self.remove_button)
        controls_layout.addLayout(folder_heading)
        self.folder_list = QListWidget()
        self.folder_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.folder_list.setMaximumHeight(67)
        self.folder_list.setMinimumHeight(54)
        controls_layout.addWidget(self.folder_list)
        controls_layout.addWidget(
            label(
                "Includes subfolders. Protected locations, links, "
                "and app environments are skipped.",
                "hint",
            )
        )

        self.filter_panel = QWidget()
        filters = QGridLayout(self.filter_panel)
        filters.setContentsMargins(0, 1, 0, 0)
        filters.setHorizontalSpacing(12)
        filters.setVerticalSpacing(6)
        filters.addWidget(label("File types", "hint"), 0, 0)
        self.extensions = QLineEdit()
        self.extensions.setPlaceholderText("All types, or .txt, .pdf, .png")
        filters.addWidget(self.extensions, 1, 0)
        filters.addWidget(label("Minimum size (MB)", "hint"), 0, 1)
        self.min_size = self._size_input()
        filters.addWidget(self.min_size, 1, 1)
        filters.addWidget(label("Maximum size (MB)", "hint"), 0, 2)
        self.max_size = self._size_input()
        self.max_size.setSpecialValueText("No limit")
        filters.addWidget(self.max_size, 1, 2)
        self.use_dates = QCheckBox("Modified between")
        filters.addWidget(self.use_dates, 0, 3, 1, 2)
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd MMM yyyy")
            edit.setEnabled(False)
        self.use_dates.toggled.connect(self.date_from.setEnabled)
        self.use_dates.toggled.connect(self.date_to.setEnabled)
        filters.addWidget(self.date_from, 1, 3)
        filters.addWidget(self.date_to, 1, 4)
        filters.setColumnStretch(0, 2)
        controls_layout.addWidget(self.filter_panel)
        actions = QHBoxLayout()
        self.scope_note = label("Filters apply to the files being compared.", "hint")
        actions.addWidget(self.scope_note, 1)
        self.reset_button = QPushButton("Reset filters")
        self.reset_button.setObjectName("subtle")
        self.reset_button.clicked.connect(self._reset_filters)
        self.apply_button = QPushButton("Apply filters")
        self.apply_button.clicked.connect(self.apply_filters)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_job)
        self.cancel_button.hide()
        self.scan_button = QPushButton("Scan folders")
        self.scan_button.setObjectName("primary")
        self.scan_button.clicked.connect(self.start_scan)
        for button in (self.reset_button, self.apply_button, self.cancel_button, self.scan_button):
            actions.addWidget(button)
        controls_layout.addLayout(actions)
        layout.addWidget(controls)

        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(220)
        duplicate_page = QWidget()
        duplicate_layout = QVBoxLayout(duplicate_page)
        duplicate_layout.setContentsMargins(10, 8, 10, 8)
        self.duplicate_stack = QStackedWidget()
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch()
        self.empty_title = label("A fresh start for your folders.", "sectionTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_note = label(
            "Add a folder above, or try the demo to see FileWise in action.", "hint"
        )
        self.empty_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_note.setWordWrap(True)
        empty_layout.addWidget(self.empty_note)
        empty_layout.addStretch()
        self.duplicate_stack.addWidget(empty)
        self.duplicates_tree = self._file_tree()
        self.duplicate_stack.addWidget(self.duplicates_tree)
        
        duplicate_actions = QHBoxLayout()
        self.select_older_button = QPushButton("Select older copies")
        self.select_older_button.setObjectName("subtle")
        self.select_older_button.clicked.connect(self._select_older_copies)
        duplicate_actions.addStretch()
        duplicate_actions.addWidget(self.select_older_button)
        duplicate_layout.addLayout(duplicate_actions)
        
        duplicate_layout.addWidget(self.duplicate_stack)

        self.tabs.addTab(duplicate_page, "Exact duplicates")
        self.files_tree = self._file_tree()
        self.files_tree.setRootIsDecorated(False)
        self.files_tree.setSortingEnabled(True)
        self.files_tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tabs.addTab(self.files_tree, "All files")
        self.issues_tree = QTreeWidget()
        self.issues_tree.setHeaderLabels(["Status", "File or folder", "Details"])
        self.issues_tree.setRootIsDecorated(False)
        self.issues_tree.header().setStretchLastSection(True)
        self.tabs.addTab(self.issues_tree, "Warnings")
        # Related files tab
        self.related_tree = QTreeWidget()
        self.related_tree.setHeaderLabels(
            ["File / group", "Similarity / size", "Type / extension", "Count / modified"]
        )
        self.related_tree.setRootIsDecorated(True)
        self.related_tree.header().setStretchLastSection(True)
        self.tabs.addTab(self.related_tree, "Related files")

        # Compare documents tab
        compare_widget = QWidget()
        compare_layout = QVBoxLayout(compare_widget)

        compare_controls = QHBoxLayout()

        self.compare_left = QComboBox()
        self.compare_right = QComboBox()

        self.compare_left.currentIndexChanged.connect(
            self._update_compare_button
        )
        self.compare_right.currentIndexChanged.connect(
            self._update_compare_button
        )

        compare_controls.addWidget(label("Original document", "hint"))
        compare_controls.addWidget(self.compare_left, 1)
        compare_controls.addWidget(label("Compare with", "hint"))
        compare_controls.addWidget(self.compare_right, 1)

        self.compare_button = QPushButton("Compare documents")
        self.compare_button.setEnabled(False)
        self.compare_button.clicked.connect(self._start_comparison)
        compare_controls.addWidget(self.compare_button)

        compare_layout.addLayout(compare_controls)

        compare_results = QHBoxLayout()

        self.compare_left_output = QPlainTextEdit()
        self.compare_left_output.setReadOnly(True)
        self.compare_left_output.setPlaceholderText(
            "Original document differences will appear here."
        )

        self.compare_right_output = QPlainTextEdit()
        self.compare_right_output.setReadOnly(True)
        self.compare_right_output.setPlaceholderText(
            "Comparison document differences will appear here."
        )

        compare_results.addWidget(self.compare_left_output)
        compare_results.addWidget(self.compare_right_output)

        compare_layout.addLayout(compare_results, 1)

        self.tabs.addTab(compare_widget, "Compare documents")
        
        layout.addWidget(self.tabs, 1)
        footer = QHBoxLayout()
        self.status_text = label("Ready when you are.", "hint")
        self.status_text.setWordWrap(True)
        self.selection_text = label("0 selected · 0 B", "hint")
        self.recycle_button = QPushButton("Recycle selected")
        self.recycle_button.clicked.connect(self._review_recycling)
        self.recycle_button.setEnabled(False)

        self.clear_button = QPushButton("Clear selection")
        self.clear_button.setObjectName("subtle")
        self.clear_button.clicked.connect(self._clear_selection)
        footer.addWidget(self.status_text, 1)
        footer.addWidget(self.selection_text)
        footer.addWidget(self.recycle_button)
        footer.addWidget(self.clear_button)
        layout.addLayout(footer)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)
        layout.addWidget(
            label(
                "Files are read only. This screen shows exact copies; "
                "related-file and comparison views are coming next.",
                "hint",
                True,
            )
        )
        # Keep the results usable on shorter laptop displays instead of squeezing
        # the entire file table down to a single row. The workspace can scroll.
        page.setMinimumHeight(880)
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_scroll.setWidget(page)
        return self.workspace_scroll

    def _build_avl_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("avlPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.addWidget(label("THE DATA STRUCTURE", "eyebrow"))
        layout.addWidget(label("Your files, in balance.", "pageTitle"))
        layout.addWidget(
            label(
                "The live index uses full modification timestamps as keys. "
                "Files sharing a timestamp stay together in one node.",
                "subtitle",
                True,
            )
        )
        layout.addSpacing(12)
        self.avl_summary = label("Scan a folder to inspect its AVL index.", "sectionTitle")
        layout.addWidget(self.avl_summary)
        self.avl_tree = QTreeWidget()
        self.avl_tree.setHeaderLabels(["Position / modified time", "Files", "Height", "Balance"])
        self.avl_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.avl_tree.setColumnWidth(1, 70)
        self.avl_tree.setColumnWidth(2, 70)
        self.avl_tree.setColumnWidth(3, 70)
        self.demo_output = QPlainTextEdit()
        self.demo_output.setReadOnly(True)
        self.demo_output.setFont(QFont("Consolas", 10))
        self.demo_output.setPlaceholderText(
            "Run the operation demo to inspect insertion, search, deletion, "
            "timestamp buckets, and all four balancing cases."
        )
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.avl_tree)
        split.addWidget(self.demo_output)
        split.setSizes([420, 230])
        layout.addWidget(split, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(label("Date range: O(log u + k), where k files are returned.", "hint"), 1)
        demo = QPushButton("Run operation demo")
        demo.setObjectName("primary")
        demo.clicked.connect(lambda: self.demo_output.setPlainText(operation_demo()))
        bottom.addWidget(demo)
        layout.addLayout(bottom)
        return page

    @staticmethod
    def _size_input() -> QDoubleSpinBox:
        widget = QDoubleSpinBox()
        widget.setDecimals(3)
        widget.setRange(0, 1_000_000_000)
        widget.setSingleStep(1)
        return widget

    def _file_tree(self) -> QTreeWidget:
        tree = QTreeWidget()
        tree.setHeaderLabels(["File / group", "Size", "Modified", "Created", "Type", "Location"])
        tree.setAlternatingRowColors(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for column, width in enumerate((240, 90, 155, 155, 75)):
            tree.setColumnWidth(column, width)
        tree.header().setStretchLastSection(True)
        tree.itemChanged.connect(self._selection_changed)
        tree.itemDoubleClicked.connect(self._open_folder)
        return tree

    def add_folder(self, path: Path) -> None:
        key = path_key(path)
        existing = {
            path_key(Path(self.folder_list.item(i).text())) for i in range(self.folder_list.count())
        }
        if key not in existing:
            self.folder_list.addItem(str(path.absolute()))
        self._update_controls()

    @Slot()
    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose a folder to scan")
        if path:
            self.add_folder(Path(path))

    @Slot()
    def _remove_folders(self) -> None:
        for item in self.folder_list.selectedItems():
            self.folder_list.takeItem(self.folder_list.row(item))
        self._update_controls()

    @Slot()
    def load_demo(self) -> None:
        try:
            root = create_demo_folder()
        except OSError as error:
            QMessageBox.warning(self, "Could not create demo", str(error))
            return
        self.folder_list.clear()
        self.add_folder(root)
        self._reset_filters()
        self.start_scan()

    def _query(self) -> FileQuery:
        start = stop = None
        if self.use_dates.isChecked():
            start_date = self.date_from.date().toPython()
            end_date = self.date_to.date().toPython()
            start = int(datetime.combine(start_date, time.min).timestamp()) * 1_000_000_000
            stop = int(datetime.combine(end_date + timedelta(days=1), time.min).timestamp())
            stop *= 1_000_000_000
        extensions = frozenset(ext for ext in re.split(r"[,;\s]+", self.extensions.text()) if ext)
        return FileQuery(
            modified_from_ns=start,
            modified_before_ns=stop,
            extensions=extensions,
            min_size_bytes=round(self.min_size.value() * 1024 * 1024),
            max_size_bytes=(
                round(self.max_size.value() * 1024 * 1024) if self.max_size.value() else None
            ),
        )

    @Slot()
    def _filters_changed(self) -> None:
        if self.result is not None and self._job is None:
            self.scope_note.setText("Filters changed. Click Apply filters to update results.")

    @Slot()
    def _reset_filters(self) -> None:
        self.extensions.clear()
        self.min_size.setValue(0)
        self.max_size.setValue(0)
        self.use_dates.setChecked(False)
        if self.result:
            self.scope_note.setText("Filters reset. Click Apply filters to update results.")

    @Slot()
    def start_scan(self) -> None:
        if self._job is not None or not self.folder_list.count():
            return
        roots = tuple(
            Path(self.folder_list.item(i).text()) for i in range(self.folder_list.count())
        )
        self._start_job(ScanOptions(roots))

    @Slot()
    def apply_filters(self) -> None:
        if self.result is not None and self._job is None:
            self._start_job(None)

    def _start_job(self, options: ScanOptions | None) -> None:
        try:
            query = self._query()
        except ValueError as error:
            QMessageBox.warning(self, "Check your filters", str(error))
            return
        self._job = ScanJob(
            query, options, self.result.scan if self.result else None, self.scanner, self
        )
        self._job.progress.connect(self._on_progress)
        self._job.completed.connect(self._on_completed)
        self._job.failed.connect(self._on_failed)
        self._job.cancelled.connect(self._on_cancelled)
        self._job.finished.connect(self._on_finished)
        self.status_pill.setText("Working…")
        self.status_text.setText(
            "Scanning folders…" if options else "Applying filters and comparing…"
        )
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        self._update_controls()
        self._job.start()

    @Slot(object)
    def _on_progress(self, update: Progress) -> None:
        self.status_pill.setText(f"{update.stage}…")
        if update.total:
            self.progress_bar.setRange(0, update.total)
            self.progress_bar.setValue(update.completed)
            text = f"{update.stage}: {update.completed:,} / {update.total:,} files"
        else:
            self.progress_bar.setRange(0, 0)
            text = f"{update.stage}: {update.completed:,} files"
        self.status_text.setText(text)
        self.status_text.setToolTip(update.detail)

    @Slot(object)
    def _on_completed(self, result: JobResult) -> None:
        self.result = result
        self._selected.clear()
        self._render_results()
        self.status_pill.setText("Scan complete")
        excluded = result.scan.excluded_count
        self.status_text.setText(
            f"{len(result.records):,} matching files · {result.analysis.files_hashed:,} hashed · "
            f"{excluded:,} excluded paths · {result.elapsed_seconds:.2f}s"
        )
        self.status_text.setToolTip(
            "Results are a snapshot. Scan again to discover new or changed files. "
            "Excluded paths counts entries or directories, not their descendants."
        )
        self.scope_note.setText("Showing matches within the applied filters.")
        if self.height() < 850:
            QTimer.singleShot(
                0, lambda: self.workspace_scroll.ensureWidgetVisible(self.tabs, 0, 12)
            )

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self.status_pill.setText("Scan failed")
        self.status_text.setText("Previous results kept. " + message)
        if not self._close_when_done:
            QMessageBox.warning(self, "Could not complete scan", message)

    @Slot()
    def _on_cancelled(self) -> None:
        self.status_pill.setText("Cancelled")
        self.status_text.setText(
            "Operation cancelled. Previous results kept; files were unchanged."
        )

    @Slot()
    def _on_finished(self) -> None:
        job = self._job
        self._job = None
        if job:
            job.deleteLater()
        self.progress_bar.hide()
        self._update_controls()
        if self._close_when_done:
            QTimer.singleShot(0, self.close)

    
    @Slot()
    def _start_comparison(self) -> None:
        if (
            self.result is None
            or self._job is not None
            or self._comparison_job is not None
        ):
            return

        left_id = self.compare_left.currentData()
        right_id = self.compare_right.currentData()

        if left_id is None or right_id is None or left_id == right_id:
            return

        records = {
            record.file_id: record for record in self.result.records
        }

        left = records.get(left_id)
        right = records.get(right_id)

        if left is None or right is None:
            self.status_text.setText(
                "One of the selected documents is no longer available."
            )
            return

        self.compare_left_output.clear()
        self.compare_right_output.clear()

        self._comparison_job = ComparisonJob(left, right, self)

        self._comparison_job.progress.connect(self._on_progress)
        self._comparison_job.completed.connect(self._on_comparison_completed)
        self._comparison_job.failed.connect(self._on_comparison_failed)
        self._comparison_job.cancelled.connect(self._on_comparison_cancelled)
        self._comparison_job.finished.connect(self._on_comparison_finished)

        self.status_pill.setText("Comparing documents…")
        self.status_text.setText("Extracting and comparing document content…")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()

        self._update_compare_button()
        self._update_controls()

        self._comparison_job.start()

    @Slot(object)
    def _on_comparison_completed(self, result: DocumentDiff) -> None:
        self.compare_left_output.clear()
        self.compare_right_output.clear()

        if result.issues:
            self.compare_left_output.appendPlainText("Comparison warnings:")
            for issue in result.issues:
                self.compare_left_output.appendPlainText(
                    f"{issue.code}: {issue.message}\nFile: {issue.path}"
                )

        if not result.complete:
            self.compare_right_output.setPlainText(
                "Comparison incomplete. Please review the warnings."
            )
            self.status_pill.setText("Comparison incomplete")
            self.status_text.setText(
                "The documents could not be fully compared. Review the warnings."
            )
            return

        for block in result.blocks:
            heading = block.kind.upper()

            self.compare_left_output.appendPlainText(
                f"--- {heading} (line {block.left_start + 1}) ---"
            )
            self.compare_left_output.appendPlainText(
                "".join(block.left_lines) or "—"
            )

            self.compare_right_output.appendPlainText(
                f"--- {heading} (line {block.right_start + 1}) ---"
            )
            self.compare_right_output.appendPlainText(
                "".join(block.right_lines) or "—"
            )

        self.status_pill.setText("Comparison complete")
        self.status_text.setText(
            f"Document comparison complete · {len(result.blocks)} difference blocks"
        )

    @Slot(str)
    def _on_comparison_failed(self, message: str) -> None:
        self.compare_left_output.clear()
        self.compare_right_output.setPlainText(
            f"Comparison failed:\n{message}"
        )
        self.status_pill.setText("Comparison failed")
        self.status_text.setText(
            "The documents could not be compared. Your files were not modified."
        )

    @Slot()
    def _on_comparison_cancelled(self) -> None:
        self.compare_right_output.setPlainText(
            "Document comparison was cancelled."
        )
        self.status_pill.setText("Comparison cancelled")
        self.status_text.setText(
            "Comparison cancelled. Your files were not modified."
        )
    
    @Slot()
    def _on_comparison_finished(self) -> None:
        job = self._comparison_job
        self._comparison_job = None

        if job:
            job.deleteLater()

        self.progress_bar.hide()
        result = self._last_recycling_result

        if result is not None and result.recycled_count > 0:
            self._clear_selection()

        self._update_controls()
        self._update_selection_text()

        if self._close_when_done:
            QTimer.singleShot(0, self.close)

    @Slot()
    def cancel_job(self) -> None:
        if self._job:
            self._job.cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.status_text.setText("Stopping safely…")
        elif self._comparison_job:
            self._comparison_job.cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.status_text.setText("Stopping comparison safely…")
        elif self._recycling_job:
            self._recycling_job.cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.status_text.setText("Stopping recycling safely…")
    
    def _update_controls(self) -> None:
        busy = (
            self._job is not None
            or self._comparison_job is not None
            or self._recycling_job is not None
        )
        for widget in (
            self.add_button,
            self.remove_button,
            self.demo_button,
            self.folder_list,
            self.filter_panel,
            self.reset_button,
        ):
            widget.setEnabled(not busy)
        self.scan_button.setEnabled(not busy and self.folder_list.count() > 0)
        self.apply_button.setEnabled(not busy and self.result is not None)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.recycle_button.setEnabled(bool(self._selected) and not busy)

    def _record_item(self, record: FileRecord, parent, recommendation: str = "") -> FileItem:
        item = FileItem(
            parent,
            [
                record.name + recommendation,
                format_size(record.size_bytes),
                format_date(record.modified_ns),
                format_date(record.created_ns),
                record.extension or "—",
                str(record.path.parent),
            ],
        )
        item.setData(0, USER_ROLE, record.file_id)
        item.setData(1, USER_ROLE + 1, record.size_bytes)
        item.setData(2, USER_ROLE + 1, record.modified_ns)
        item.setData(3, USER_ROLE + 1, record.created_ns or 0)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.Unchecked)
        item.setToolTip(0, str(record.path))
        item.setToolTip(5, str(record.path))
        if not record.comparison_allowed:
            item.setToolTip(4, "Windows shortcut: metadata only, excluded from content comparison.")
        self._file_items.setdefault(record.file_id, []).append(item)
        return item

    def _update_compare_button(self) -> None:
        left_id = self.compare_left.currentData()
        right_id = self.compare_right.currentData()
        can_compare = (
            left_id is not None
            and right_id is not None
            and left_id != right_id
            and self._comparison_job is None
        )
        self.compare_button.setEnabled(can_compare)
    
    def _render_results(self) -> None:
        assert self.result is not None
        result = self.result
        self._syncing = True
        self._file_items.clear()
        self.duplicates_tree.clear()
        self.files_tree.clear()
        self.issues_tree.clear()
        self.files_tree.setSortingEnabled(False)
        self.related_tree.clear()
        for position, group in enumerate(result.analysis.exact_groups, 1):
            parent = QTreeWidgetItem(
                self.duplicates_tree,
                [
                    f"Group {position:02d} · {len(group.members)} exact copies",
                    format_size(group.duplicate_bytes) + " extra",
                    "",
                    "",
                    "SHA-256",
                    "",
                ],
            )
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            parent.setToolTip(
                0,
                "Exact binary copies: matching size and SHA-256. "
                "The newest modified file is suggested to keep. "
                "This recommendation is based on timestamps, not content quality. "
                "SHA-256: " + group.sha256,
            )
            parent.setToolTip(
                1,
                "Estimated logical size of the extra exact copies. "
                "This is not guaranteed physical disk space savings.",
            )
            font = parent.font(0)
            font.setBold(True)
            parent.setFont(0, font)
            parent.setForeground(0, QColor("#246f52"))
            newest = group.members[0].modified_ns
            ties = sum(record.modified_ns == newest for record in group.members)
            for record in group.members:
                recommendation = ""
                if record.modified_ns == newest:
                    recommendation = "  · newest" if ties == 1 else "  · newest (tie)"
                self._record_item(record, parent, recommendation)
            parent.setExpanded(True)
        for record in result.records:
            self._record_item(record, self.files_tree)
        for group in result.analysis.related_groups:
            group_item = QTreeWidgetItem(
                self.related_tree,
                [
                    f"{group.similarity_type.title()} group · {len(group.members)} files",
                    f"{group.average_similarity:.1%}",
                    group.similarity_type.title(),
                    str(len(group.members)),
                ],
            )
            group_item.setExpanded(True)
            group_item.setToolTip(
            0,
            "Files are grouped by content similarity, not confirmed duplicates. "
            "Similarity does not guarantee that the documents are interchangeable.",
            )
            for record in group.members:
                file_item = QTreeWidgetItem(
                    group_item,
                    [
                        record.name,
                        format_size(record.size_bytes),
                        record.extension or "—",
                        format_date(record.modified_ns),
                    ],
                )
                file_item.setToolTip(0, str(record.path))
                file_item.setToolTip(1, str(record.path))
                if not result.analysis.related_groups:
                    message = (
                        "Related-file analysis incomplete"
                        if not result.analysis.related_complete
                        else "No related files found"
                    )
                    empty_item = QTreeWidgetItem(
                        self.related_tree,
                        [message, "—", "—", "—"],
                    )
                    empty_item.setFlags(
                        empty_item.flags() & ~Qt.ItemFlag.ItemIsSelectable
                    )
                elif not result.analysis.related_complete:
                    warning_item = QTreeWidgetItem(
                        self.related_tree,
                        [
                            "Analysis incomplete — some comparisons were not completed",
                            "—",
                            "Warning",
                            "—",
                        ],
                    )
                    warning_item.setFlags(
                        warning_item.flags() & ~Qt.ItemFlag.ItemIsSelectable
                    )
                    warning_item.setToolTip(
                    0,
                    "Some related-file comparisons could not be completed. "
                    "The displayed groups may not include every possible relationship.",
                    )
                # Populate document comparison selectors
        self.compare_left.clear()
        self.compare_right.clear()

        self.compare_left.addItem("Select a document...", None)
        self.compare_right.addItem("Select a document...", None)

        for record in result.records:
            if (
                record.comparison_allowed
                and record.extension in TextExtractionService.SUPPORTED_EXTENSIONS
            ):
                self.compare_left.addItem(record.name, record.file_id)
                self.compare_right.addItem(record.name, record.file_id)

                index_left = self.compare_left.count() - 1
                index_right = self.compare_right.count() - 1

                self.compare_left.setItemData(
                    index_left, str(record.path), Qt.ItemDataRole.ToolTipRole
                )
                self.compare_right.setItemData(
                    index_right, str(record.path), Qt.ItemDataRole.ToolTipRole
                )
        self.files_tree.setSortingEnabled(True)
        issues = result.scan.issues + result.analysis.issues
        for issue in issues:
            QTreeWidgetItem(self.issues_tree, [issue.code, str(issue.path), issue.message])
        self.tabs.setTabText(0, f"Exact duplicates ({len(result.analysis.exact_groups)})")
        self.tabs.setTabText(1, f"All files ({len(result.records)})")
        self.tabs.setTabText(2, f"Warnings ({len(issues)})")
        self.tabs.setTabText(3,f"Related files ({len(result.analysis.related_groups)})",)
        self.duplicate_stack.setCurrentIndex(1 if result.analysis.exact_groups else 0)
        self.empty_title.setText("No exact duplicates in this selection.")
        self.empty_note.setText(
            "Review All files or change the filters. This view shows exact copies only."
        )
        values = (
            f"{len(result.scan.catalog):,}",
            f"{len(result.analysis.exact_groups):,}",
            format_size(sum(group.duplicate_bytes for group in result.analysis.exact_groups)),
            str(result.scan.catalog.index.height),
        )
        for widget, value in zip(self.metric_values, values, strict=True):
            widget.setText(value)
        self.metric_values[2].setToolTip(
            "Logical size of extra exact copies, retaining one per group. "
            "Recycling does not immediately free disk space. Hard links are not physical savings."
        )
        self._render_avl()
        self._syncing = False
        self._update_selection_text()

    def _render_avl(self) -> None:
        assert self.result is not None
        tree = self.result.scan.catalog.index
        self.avl_tree.clear()
        self.avl_summary.setText(
            f"{tree.node_count:,} timestamp nodes · {tree.record_count:,} files · "
            f"height {tree.height} · {tree.left_rotations + tree.right_rotations:,} rotations"
        )

        def add(node: AVLNode[FileRecord] | None, parent, position: str) -> None:
            if node is None:
                return
            item = QTreeWidgetItem(
                parent,
                [
                    f"{position} · {format_date(node.key)}",
                    str(len(node.records)),
                    str(node.height),
                    str(node.balance),
                ],
            )
            item.setToolTip(
                0,
                f"Timestamp: {node.key} ns\n"
                + "\n".join(str(record.path) for record in node.records.values()),
            )
            add(node.left, item, "Left")
            add(node.right, item, "Right")

        add(tree.root, self.avl_tree, "Root")
        self.avl_tree.expandToDepth(2)

    @Slot(QTreeWidgetItem, int)
    def _selection_changed(self, item: QTreeWidgetItem, column: int) -> None:
        file_id = item.data(0, USER_ROLE)
        if self._syncing or column != 0 or not file_id:
            return
        checked = item.checkState(0) == Qt.CheckState.Checked
        if checked:
            self._selected.add(file_id)
        else:
            self._selected.discard(file_id)
        self._syncing = True
        for other in self._file_items[file_id]:
            other.setCheckState(0, item.checkState(0))
        self._syncing = False
        self._update_selection_text()

    @Slot()
    def _select_older_copies(self) -> None:
        if not self.result or not self.result.analysis.exact_groups:
            return
        
        older_file_ids = set()
        
        for group in self.result.analysis.exact_groups:
            newest = max(record.modified_ns for record in group.members)
            
            for record in group.members:
                if record.modified_ns < newest:
                    older_file_ids.add(record.file_id)
                    
        self._syncing = True
        self._selected.clear()
        self._selected.update(older_file_ids)
        
        for file_id, items in self._file_items.items():
            state = (
                Qt.CheckState.Checked
                if file_id in older_file_ids
                else Qt.CheckState.Unchecked
            )
            for item in items:
                item.setCheckState(0, state)
            
        self._syncing = False
        self._update_selection_text()

    @Slot()
    def _clear_selection(self) -> None:
        self._syncing = True
        for items in self._file_items.values():
            for item in items:
                item.setCheckState(0, Qt.CheckState.Unchecked)
        self._selected.clear()
        self._syncing = False
        self._update_selection_text()

    
    @Slot()
    def _review_recycling(self) -> None:
        if self.result is None or not self._selected:
            return

        catalog = self.result.scan.catalog

        try:
            records = tuple(
                catalog.get(file_id)
                for file_id in sorted(self._selected)
            )
            plan = RecyclingPlan.create(
                catalog.scan_id,
                catalog.revision,
                records,
            )
        except (KeyError, ValueError) as error:
            QMessageBox.warning(
                self,
                "Recycling review unavailable",
                f"Your selection needs to be reviewed again.\n\n{error}",
            )
            return
        
        total_size = sum(record.size_bytes for record in records)

        dialog = QDialog(self)
        dialog.setWindowTitle("Review files before recycling")
        dialog.setMinimumSize(520, 420)
        dialog.setModal(True)

        dialog.setStyleSheet("""
            QDialog {
                background-color: #f4f6f8;
                color: #253447;
            }
            QDialog QLabel {
                color: #253447;
                background-color: transparent;
            }
            QDialog QScrollArea {
                background-color: #ffffff;
                border: 1px solid #e0e5eb;
                border-radius: 6px;
            }
            QDialog QScrollArea QWidget {
                background-color: #ffffff;
            }
        """)

        layout = QVBoxLayout(dialog)

        heading = QLabel(f"Review {len(records)} selected file(s)")
        heading.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(heading)

        summary = QLabel(
            f"Total size: {format_size(total_size)}\n"
            "The files will be moved to the Windows Recycle Bin."
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        file_list = QScrollArea()
        file_list.setWidgetResizable(True)

        file_container = QWidget()
        file_layout = QVBoxLayout(file_container)

        for record in records:
            item = QLabel(
                f"{record.name} — {format_size(record.size_bytes)}"
            )
            item.setWordWrap(True)
            file_layout.addWidget(item)

        file_layout.addStretch()

        file_list.setWidget(file_container)
        layout.addWidget(file_list)

        buttons = QHBoxLayout()

        cancel_button = QPushButton("Cancel")
        confirm_button = QPushButton("Move to Recycle Bin")

        buttons.addWidget(cancel_button)
        buttons.addWidget(confirm_button)
        layout.addLayout(buttons)

        cancel_button.clicked.connect(dialog.reject)
        confirm_button.clicked.connect(dialog.accept)
        cancel_button.setDefault(True)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        
        self._recycling_job = RecyclingJob(
            plan,
            catalog,
            policy=self.scanner.policy,
            parent=self,
        )

        self._recycling_job.completed.connect(
            self._on_recycling_completed
        )
        self._recycling_job.cancelled.connect(
            self._on_recycling_cancelled
        )        
        self._recycling_job.failed.connect(
            self._on_recycling_failed
        )
        self._recycling_job.finished.connect(
            self._on_recycling_finished
        )

        self.status_pill.setText("Recycling files…")
        self.status_text.setText(
            "Moving reviewed files to the Windows Recycle Bin…"
        )
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()

        self._update_controls()
        self._recycling_job.start()


    
    @Slot(object)
    def _show_recycling_message(
        self,
        title: str,
        heading_text: str,
        details: str,
    ) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setMinimumSize(520, 420)
        dialog.setModal(True)

        dialog.setStyleSheet("""
            QDialog {
                background-color: #f4f6f8;
                color: #253447;
            }
            QDialog QLabel {
                color: #253447;
                background-color: transparent;
            }
            QDialog QScrollArea {
                background-color: #ffffff;
                border: 1px solid #e0e5eb;
                border-radius: 6px;
            }
            QDialog QScrollArea QWidget {
                background-color: #ffffff;
            }
        """)

        layout = QVBoxLayout(dialog)

        heading = QLabel(heading_text)
        heading.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        layout.addWidget(heading)

        details_label = QLabel(details)
        details_label.setWordWrap(True)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.addWidget(details_label)
        content_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button)

        dialog.exec()
    def _on_recycling_completed(self, result: RecyclingResult) -> None:
        self._last_recycling_result = result

        self.status_pill.setText("Recycling complete")
        self.status_text.setText(
            f"{result.recycled_count} recycled · "
            f"{result.failed_count} failed"
        )

        details = "\n".join(
            f"{outcome.status.value.upper()}: "
            f"{outcome.path.name} — {outcome.message}"
            for outcome in result.outcomes
        )

        self._show_recycling_message(
            "Recycling results",
            "Recycling operation completed",
            (
                f"Successfully recycled: {result.recycled_count}\n"
                f"Failed: {result.failed_count}\n\n"
                f"{details}"
            ),
        )
    
    @Slot(object)
    def _on_recycling_cancelled(self, result: RecyclingResult) -> None:
        self._last_recycling_result = result

        self.status_pill.setText("Recycling cancelled")
        self.status_text.setText(
            f"Cancelled · {result.recycled_count} recycled · "
            f"{result.failed_count} failed · "
            f"{result.cancelled_count} not attempted"
        )

        details = "\n".join(
            f"{outcome.status.value.upper()}: "
            f"{outcome.path.name} — {outcome.message}"
            for outcome in result.outcomes
        )

        self._show_recycling_message(
            "Recycling cancelled",
            "Recycling operation cancelled",
            (
                f"Successfully recycled: {result.recycled_count}\n"
                f"Failed: {result.failed_count}\n"
                f"Not attempted: {result.cancelled_count}\n\n"
                f"{details}"
            ),
        )

    
    @Slot(str)
    def _on_recycling_failed(self, message: str) -> None:
        self._last_recycling_result = None

        self.status_pill.setText("Recycling failed")
        self.status_text.setText(
            "The recycling operation could not be completed. "
            "Check the error message."
        )

        self._show_recycling_message(
            "Recycling failed",
            "Recycling operation could not be completed",
            message,
        )

    
    @Slot()
    def _on_recycling_finished(self) -> None:
        job = self._recycling_job
        self._recycling_job = None

        if job:
            job.deleteLater()

        self.progress_bar.hide()
        self._update_controls()
        self._update_selection_text()

        result = self._last_recycling_result
        self._last_recycling_result = None

        if self._close_when_done:
            QTimer.singleShot(0, self.close)
            return

        if result is not None and result.recycled_count > 0:
            self._start_job(None)




    def _update_selection_text(self) -> None:
        size = 0
        if self.result:
            size = sum(self.result.scan.catalog.get(key).size_bytes for key in self._selected)
        self.selection_text.setText(f"{len(self._selected):,} selected · {format_size(size)}")
        busy = (
            self._job is not None
            or self._comparison_job is not None
            or self._recycling_job is not None
        )
        self.recycle_button.setEnabled(bool(self._selected) and not busy)
        self.selection_text.setToolTip(
            "Logical size of unique selected files. No files are removed."
        )

    @Slot(QTreeWidgetItem, int)
    def _open_folder(self, item: QTreeWidgetItem, column: int) -> None:
        file_id = item.data(0, USER_ROLE)
        if self.result and file_id:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.result.scan.catalog.get(file_id).path.parent))
            )

    def closeEvent(self, event) -> None:
        if (
            self._job is not None
            or self._comparison_job is not None
            or self._recycling_job is not None
        ):
            self._close_when_done = True
            self.cancel_job()

            if self._comparison_job is not None:
                self._comparison_job.cancel_event.set()

            if self._recycling_job is not None:
                self._recycling_job.cancel_event.set()

            event.ignore()
            return

        event.accept()


def run_app(demo: bool = False, folders: tuple[Path, ...] = ()) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("FileWise")
    app.setOrganizationName("FileWise Coursework")
    app.setStyle("Fusion")
    window = MainWindow()
    for folder in folders:
        window.add_folder(folder)
    window.show()
    if demo:
        QTimer.singleShot(0, window.load_demo)
    return app.exec()
