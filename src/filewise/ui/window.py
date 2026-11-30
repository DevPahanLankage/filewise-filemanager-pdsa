from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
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
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from filewise import __version__
from filewise.application.workers import (
    ComparisonJob,
    JobResult,
    RecycleJob,
    RecycleJobResult,
    ScanJob,
)
from filewise.contracts.models import (
    AnalysisResult,
    DocumentDiff,
    FileQuery,
    FileRecord,
    Issue,
    Progress,
    ScanOptions,
    path_key,
)
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.indexing.avl import AVLNode
from filewise.core.indexing.demo import operation_demo
from filewise.core.recycling.service import RecycleService
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder
from filewise.ui.review import RecycleReview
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
    try:
        return datetime.fromtimestamp(timestamp_ns / 1_000_000_000).strftime("%d %b %Y, %H:%M")
    except (OSError, OverflowError, ValueError):
        # Windows local-time conversion rejects some valid filesystem dates.
        # Preserve their UTC value rather than failing the whole results view.
        try:
            value = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=timestamp_ns // 1000)
            return value.strftime("%d %b %Y, %H:%M UTC")
        except (OverflowError, ValueError):
            return "Unavailable"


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
    def __init__(
        self, scanner: ScanService | None = None, recycler: RecycleService | None = None
    ) -> None:
        super().__init__()
        self.setWindowTitle("FileWise — File discovery and duplicate review")
        self.resize(1320, 930)
        self.setMinimumSize(1050, 640)
        self.setStyleSheet(STYLESHEET)
        self.scanner = scanner or ScanService()
        self.result: JobResult | None = None
        self._job: ScanJob | None = None
        self._comparison_job: ComparisonJob | None = None
        self._recycle_job: RecycleJob | None = None
        self.recycler = recycler or RecycleService()
        self._needs_rescan = False
        self._last_diff: DocumentDiff | None = None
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
        layout.addWidget(label(f"FileWise  /  v{__version__}\nPDSA coursework", "sidebarFoot"))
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
        self.settings_toggle = QPushButton("Hide scan settings")
        self.settings_toggle.setCheckable(True)
        self.settings_toggle.setChecked(True)
        folder_heading.addWidget(self.settings_toggle)
        controls_layout.addLayout(folder_heading)
        self.folder_list = QListWidget()
        self.folder_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.folder_list.setMaximumHeight(67)
        self.folder_list.setMinimumHeight(54)
        controls_layout.addWidget(self.folder_list)
        self.policy_hint = label(
            "Includes subfolders. Protected locations, links, and app environments are skipped.",
            "hint",
        )
        controls_layout.addWidget(self.policy_hint)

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
        self.settings_toggle.toggled.connect(self._toggle_settings)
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
        related_page = QWidget()
        related_layout = QVBoxLayout(related_page)
        self.related_notice = label("Scan folders to find related versions.", "hint", True)
        related_layout.addWidget(self.related_notice)
        self.related_tree = self._file_tree()
        self.related_tree.setHeaderLabels(
            [
                "File / group",
                "Size / mean score",
                "Modified",
                "Created",
                "Type",
                "Location",
                "Recommendation",
            ]
        )
        self.related_tree.currentItemChanged.connect(self._show_pair_evidence)
        self.pairs_tree = QTreeWidget()
        self.pairs_tree.setRootIsDecorated(False)
        self.pairs_tree.setHeaderLabels(
            ["File A", "File B", "Similarity", "Threshold", "Relationship", "Method"]
        )
        for column, width in enumerate((220, 220, 90, 90, 150, 170)):
            self.pairs_tree.setColumnWidth(column, width)
        related_split = QSplitter(Qt.Orientation.Vertical)
        related_split.addWidget(self.related_tree)
        related_split.addWidget(self.pairs_tree)
        related_split.setSizes([260, 150])
        related_layout.addWidget(related_split, 1)
        self.tabs.addTab(related_page, "Related files")

        # Compare documents tab
        compare_widget = QWidget()
        compare_layout = QVBoxLayout(compare_widget)

        compare_controls = QHBoxLayout()

        self.compare_left = QComboBox()
        self.compare_right = QComboBox()
        for combo in (self.compare_left, self.compare_right):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(18)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.compare_left.currentIndexChanged.connect(self._comparison_selection_changed)
        self.compare_right.currentIndexChanged.connect(self._comparison_selection_changed)

        compare_controls.addWidget(label("Original document", "hint"))
        compare_controls.addWidget(self.compare_left, 1)
        compare_controls.addWidget(label("Compare with", "hint"))
        compare_controls.addWidget(self.compare_right, 1)

        self.compare_button = QPushButton("Compare documents")
        self.compare_button.setEnabled(False)
        self.compare_button.clicked.connect(self._start_comparison)
        compare_controls.addWidget(self.compare_button)

        compare_layout.addLayout(compare_controls)
        self.comparison_notice = label(
            "Select two documents. Changes read from left to right.", "hint", True
        )
        compare_layout.addWidget(self.comparison_notice)
        self.show_unchanged = QCheckBox("Show unchanged text")
        self.show_unchanged.toggled.connect(self._render_comparison)
        compare_layout.addWidget(self.show_unchanged)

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
        self.recycle_results = QTreeWidget()
        self.recycle_results.setRootIsDecorated(False)
        self.recycle_results.setHeaderLabels(["File", "Outcome", "Details", "Original location"])
        self.tabs.addTab(self.recycle_results, "Recycle results")

        layout.addWidget(self.tabs, 1)
        footer = QHBoxLayout()
        self.status_text = label("Ready when you are.", "hint")
        self.status_text.setWordWrap(True)
        self.selection_text = label("0 selected · 0 B", "hint")
        self.clear_button = QPushButton("Clear selection")
        self.clear_button.setObjectName("subtle")
        self.clear_button.clicked.connect(self._clear_selection)
        footer.addWidget(self.status_text, 1)
        footer.addWidget(self.selection_text)
        footer.addWidget(self.clear_button)
        self.recycle_button = QPushButton("Review selection")
        self.recycle_button.setObjectName("primary")
        self.recycle_button.clicked.connect(self._review_selection)
        footer.addWidget(self.recycle_button)
        layout.addLayout(footer)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)
        layout.addWidget(
            label(
                "Files are recycled only after you review and confirm a selection. "
                "The estimated size is logical; "
                "moving to the Recycle Bin does not free disk space.",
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
        self.settings_toggle.setChecked(True)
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

    def _toggle_settings(self, visible: bool) -> None:
        self.folder_list.setVisible(visible)
        self.policy_hint.setVisible(visible)
        self.filter_panel.setVisible(visible)
        self.settings_toggle.setText("Hide scan settings" if visible else "Show scan settings")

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
        if self._busy() or not self.folder_list.count():
            return
        roots = tuple(
            Path(self.folder_list.item(i).text()) for i in range(self.folder_list.count())
        )
        self._start_job(ScanOptions(roots))

    @Slot()
    def apply_filters(self) -> None:
        if self.result is not None and not self._busy() and not self._needs_rescan:
            self._start_job(None)

    def _start_job(self, options: ScanOptions | None) -> None:
        if self._busy():
            return
        try:
            query = self._query()
        except (ValueError, OSError, OverflowError) as error:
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
        self._needs_rescan = False
        self._selected.clear()
        self._render_results()
        self.settings_toggle.setChecked(False)
        self.status_pill.setText(
            "Scan complete" if result.analysis.related_complete else "Complete with warnings"
        )
        excluded = result.scan.excluded_count
        self.status_text.setText(
            f"{len(result.records):,} matching files · {result.analysis.files_hashed:,} hashed · "
            f"{excluded:,} excluded paths · {result.elapsed_seconds:.2f}s"
        )
        self.status_text.setToolTip(
            "Results are a snapshot. Scan again to discover new or changed files. "
            "Excluded paths counts entries or directories, not their descendants."
        )
        try:
            filters_match = self._query() == result.query
        except (ValueError, OSError, OverflowError):
            filters_match = False
        self.scope_note.setText(
            "Showing matches within the applied filters."
            if filters_match
            else "Current filter edits are not applied. Apply filters or rescan to update results."
        )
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
        if self.result is None or self._job is not None or self._comparison_job is not None:
            return

        left_id = self.compare_left.currentData()
        right_id = self.compare_right.currentData()

        if left_id is None or right_id is None or left_id == right_id:
            return

        records = {record.file_id: record for record in self.result.records}

        left = records.get(left_id)
        right = records.get(right_id)

        if left is None or right is None:
            self.status_text.setText("One of the selected documents is no longer available.")
            return

        self.compare_left_output.clear()
        self.compare_right_output.clear()

        self._last_diff = None
        self.comparison_notice.setText("Comparing the selected documents...")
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

    def _on_comparison_completed(self, result: DocumentDiff) -> None:
        self._last_diff = result
        self._render_comparison()
        self.status_pill.setText(
            "Comparison complete" if result.complete else "Comparison incomplete"
        )
        self.status_text.setText(
            "Changes are shown from the original document to the comparison document."
        )

    def _render_comparison(self) -> None:
        self.compare_left_output.clear()
        self.compare_right_output.clear()
        result = self._last_diff
        if result is None:
            return
        warning = "\n".join(f"{issue.message} ({issue.path})" for issue in result.issues)
        self.comparison_notice.setText(
            warning
            or "Extracted-text changes from left to right. Layout and formatting are not compared."
        )
        if not result.blocks:
            self.compare_right_output.setPlainText(
                "Comparison incomplete. Review the warnings and rescan if needed."
            )
            return
        shown = 0
        for block in result.blocks:
            if block.kind == "equal" and not self.show_unchanged.isChecked():
                continue
            self.compare_left_output.appendPlainText(
                f"[{block.kind.upper()}] line {block.left_start + 1}"
            )
            self.compare_left_output.appendPlainText("".join(block.left_lines) or "(no text)")
            self.compare_right_output.appendPlainText(
                f"[{block.kind.upper()}] line {block.right_start + 1}"
            )
            self.compare_right_output.appendPlainText("".join(block.right_lines) or "(no text)")
            shown += 1
        if not shown:
            self.compare_left_output.setPlainText("No extracted-text differences were found.")
            self.compare_right_output.setPlainText(
                "Enable Show unchanged text to inspect the text."
            )

    @Slot(str)
    def _on_comparison_failed(self, message: str) -> None:
        self.compare_left_output.clear()
        self.compare_right_output.setPlainText(f"Comparison failed:\n{message}")
        self.status_pill.setText("Comparison failed")
        self.status_text.setText(
            "The documents could not be compared. Your files were not modified."
        )

    @Slot()
    def _on_comparison_cancelled(self) -> None:
        self.compare_right_output.setPlainText("Document comparison was cancelled.")
        self.status_pill.setText("Comparison cancelled")
        self.status_text.setText("Comparison cancelled. Your files were not modified.")

    @Slot()
    def _on_comparison_finished(self) -> None:
        job = self._comparison_job
        self._comparison_job = None

        if job:
            job.deleteLater()

        self.progress_bar.hide()
        self._update_compare_button()
        self._update_controls()

        if self._close_when_done:
            QTimer.singleShot(0, self.close)

    def cancel_job(self) -> None:
        for job in (self._job, self._comparison_job, self._recycle_job):
            if job is not None:
                job.cancel_event.set()
        self.cancel_button.setEnabled(False)
        self.status_text.setText("Stopping safely. Completed recycle operations remain in effect.")

    def _busy(self) -> bool:
        return any(job is not None for job in (self._job, self._comparison_job, self._recycle_job))

    def _update_controls(self) -> None:
        busy = self._busy()
        for widget in (
            self.add_button,
            self.remove_button,
            self.demo_button,
            self.folder_list,
            self.filter_panel,
            self.reset_button,
            self.clear_button,
            self.duplicates_tree,
            self.files_tree,
            self.related_tree,
            self.settings_toggle,
        ):
            widget.setEnabled(not busy)
        self.scan_button.setEnabled(not busy and self.folder_list.count() > 0)
        self.apply_button.setEnabled(
            not busy and self.result is not None and not self._needs_rescan
        )
        self.select_older_button.setEnabled(
            not busy and self.result is not None and bool(self.result.analysis.exact_groups)
        )
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.compare_left.setEnabled(not busy)
        self.compare_right.setEnabled(not busy)
        self.recycle_button.setEnabled(not busy and bool(self._selected) and not self._needs_rescan)
        self.recycle_button.setText(f"Review selection ({len(self._selected)})")
        self._update_compare_button()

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

    def _comparison_selection_changed(self) -> None:
        if self._last_diff is not None and not self._busy():
            self._last_diff = None
            self.compare_left_output.clear()
            self.compare_right_output.clear()
            self.comparison_notice.setText("Selection changed. Click Compare documents to update.")
        self._update_compare_button()

    def _update_compare_button(self) -> None:
        left_id = self.compare_left.currentData()
        right_id = self.compare_right.currentData()
        self.compare_button.setEnabled(
            self.result is not None
            and bool(left_id)
            and bool(right_id)
            and left_id != right_id
            and not self._busy()
            and not self._needs_rescan
        )

    def _render_results(self) -> None:
        assert self.result is not None
        result = self.result
        self._syncing = True
        self._file_items.clear()
        for tree in (self.duplicates_tree, self.files_tree, self.related_tree):
            tree.setSortingEnabled(False)
            tree.clear()
        self.issues_tree.clear()
        self.pairs_tree.clear()
        self._last_diff = None
        self.compare_left_output.clear()
        self.compare_right_output.clear()
        self.comparison_notice.setText("Select two documents. Changes read from left to right.")
        for position, group in enumerate(result.analysis.exact_groups, 1):
            parent = FileItem(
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
            parent.setData(1, USER_ROLE + 1, group.duplicate_bytes)
            parent.setData(2, USER_ROLE + 1, group.members[0].modified_ns)
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            parent.setToolTip(0, "Matching size and SHA-256: " + group.sha256)
            font = parent.font(0)
            font.setBold(True)
            parent.setFont(0, font)
            parent.setForeground(0, QColor("#246f52"))
            newest = group.members[0].modified_ns
            ties = sum(record.modified_ns == newest for record in group.members)
            for record in group.members:
                badge = ""
                if record.modified_ns == newest:
                    badge = " · newest" if ties == 1 else " · newest (tie)"
                self._record_item(record, parent, badge)
            parent.setExpanded(True)
        for record in result.records:
            self._record_item(record, self.files_tree)
        for group in result.analysis.related_groups:
            parent = FileItem(
                self.related_tree,
                [
                    f"{group.similarity_type.title()} group · {len(group.members)} files",
                    f"{group.average_similarity:.1%}",
                    "",
                    "",
                    group.similarity_type,
                    "",
                    "",
                ],
            )
            parent.setData(1, USER_ROLE + 1, group.average_similarity)
            parent.setData(2, USER_ROLE + 1, group.members[0].modified_ns)
            parent.setData(0, USER_ROLE + 2, group)
            parent.setToolTip(
                1, "Mean over all file pairs in this group, including below-threshold pairs."
            )
            parent.setToolTip(
                0,
                "Potentially related versions. Choose this group to inspect every pair. "
                "An indirect relationship does not establish that every member is similar.",
            )
            for record in group.members:
                item = self._record_item(record, parent)
                if record.file_id in group.newest_file_ids:
                    item.setText(6, "Newest" if len(group.newest_file_ids) == 1 else "Newest (tie)")
            parent.setExpanded(True)
        if result.analysis.related_complete:
            message = (
                "Groups may connect indirectly. Select a group to see pair-level scores."
                if result.analysis.related_groups
                else "No related files found within the applied filters."
            )
        else:
            message = (
                "Related analysis is incomplete. Review Warnings; "
                "undiscovered relationships may remain."
            )
        self.related_notice.setText(message)
        if not result.analysis.related_groups:
            item = QTreeWidgetItem(
                self.related_tree,
                [
                    "No related files found"
                    if result.analysis.related_complete
                    else "Related-file analysis incomplete"
                ],
            )
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        self.compare_left.clear()
        self.compare_right.clear()
        for combo in (self.compare_left, self.compare_right):
            combo.addItem("Select a document...", None)
            for record in result.records:
                if (
                    record.comparison_allowed
                    and record.extension in TextExtractionService.SUPPORTED_EXTENSIONS
                ):
                    combo.addItem(f"{record.name} — {record.path.parent}", record.file_id)
                    combo.setItemData(
                        combo.count() - 1, str(record.path), Qt.ItemDataRole.ToolTipRole
                    )
        self.files_tree.setSortingEnabled(True)
        self.duplicates_tree.setSortingEnabled(True)
        self.duplicates_tree.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.related_tree.setSortingEnabled(True)
        self.related_tree.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        issues = result.scan.issues + result.analysis.issues
        for issue in issues:
            QTreeWidgetItem(self.issues_tree, [issue.code, str(issue.path), issue.message])
        self.tabs.setTabText(0, f"Exact duplicates ({len(result.analysis.exact_groups)})")
        self.tabs.setTabText(1, f"All files ({len(result.records)})")
        self.tabs.setTabText(2, f"Warnings ({len(issues)})")
        self.tabs.setTabText(3, f"Related files ({len(result.analysis.related_groups)})")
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
            "Recycling does not immediately free disk space; hard links may share storage."
        )
        self._render_avl()
        self._syncing = False
        self._update_selection_text()

    def _show_pair_evidence(self, current=None, previous=None) -> None:
        self.pairs_tree.clear()
        item = current
        group = None
        while item is not None:
            group = item.data(0, USER_ROLE + 2)
            if group is not None:
                break
            item = item.parent()
        if group is None:
            return
        records = {record.file_id: record for record in group.members}
        for match in sorted(group.matches, key=lambda value: -value.score):
            first, second = records[match.left_file_id], records[match.right_file_id]
            row = FileItem(
                self.pairs_tree,
                [
                    first.name,
                    second.name,
                    f"{match.score:.1%}",
                    f"{match.threshold:.1%}",
                    "Direct match" if match.qualifies else "Below threshold",
                    match.method,
                ],
            )
            row.setToolTip(0, str(first.path))
            row.setToolTip(1, str(second.path))
            row.setData(2, USER_ROLE + 1, match.score)
            row.setData(3, USER_ROLE + 1, match.threshold)

    def _review_selection(self) -> None:
        if self._busy() or self.result is None or self._needs_rescan or not self._selected:
            return
        try:
            plan = self.recycler.prepare(self.result.scan.catalog, self._selected)
        except Exception as error:
            QMessageBox.warning(self, "Selection needs review", str(error))
            return
        whole_groups = sum(
            all(record.file_id in self._selected for record in group.members)
            for group in self.result.analysis.exact_groups
        )
        dialog = RecycleReview(plan, format_size(plan.selected_bytes), whole_groups, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.reviewed.isChecked():
            self._start_recycling(plan)

    def _start_recycling(self, plan) -> None:
        if self._busy() or self.result is None:
            return
        catalog = self.result.scan.catalog
        if plan.scan_id != catalog.scan_id or plan.catalog_revision != catalog.revision:
            QMessageBox.warning(
                self, "Review expired", "Results changed. Review the selection again."
            )
            return
        self._recycle_job = RecycleJob(self.recycler, plan, self.result, self)
        self._recycle_job.progress.connect(self._on_progress)
        self._recycle_job.completed.connect(self._on_recycle_completed)
        self._recycle_job.failed.connect(self._on_recycle_failed)
        self._recycle_job.finished.connect(self._on_recycle_finished)
        self.status_pill.setText("Recycling...")
        self.status_text.setText("Moving the confirmed selection to Windows Recycle Bin...")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        self._update_controls()
        self._recycle_job.start()

    def _on_recycle_completed(self, result: RecycleJobResult) -> None:
        if result.refreshed is not None:
            self._on_completed(result.refreshed)
        else:
            assert self.result is not None
            snapshot = self.result.scan.catalog.snapshot(self.result.query)
            issue = Issue(Path("."), "refresh_needed", result.refresh_error)
            analysis = AnalysisResult(
                snapshot.scan_id, snapshot.revision, (), (issue,), 0, related_complete=False
            )
            self.result = JobResult(
                self.result.scan, snapshot.records, analysis, 0, self.result.query
            )
            self._selected.clear()
            self._render_results()
            self._needs_rescan = True
            self.empty_title.setText("Results need refreshing.")
            self.empty_note.setText(result.refresh_error)
            self.metric_values[1].setText("—")
            self.metric_values[2].setText("—")
        self.recycle_results.clear()
        for item in result.receipt.outcomes:
            QTreeWidgetItem(
                self.recycle_results, [item.path.name, item.status, item.detail, str(item.path)]
            )
        recycled = len(result.receipt.recycled_ids)
        other = len(result.receipt.outcomes) - recycled
        self.status_pill.setText("Recycling complete" if not other else "Review recycle results")
        self.status_text.setText(
            f"{recycled} recycled; {other} not recycled. "
            + (result.refresh_error or "Details are in Recycle results.")
        )
        if any(item.status == "indeterminate" for item in result.receipt.outcomes):
            self._needs_rescan = True
            self.scope_note.setText(
                "A file outcome is uncertain. Check the Recycle Bin and rescan."
            )
        if self._needs_rescan:
            self.status_pill.setText("Rescan required")
        self.tabs.setCurrentWidget(self.recycle_results)

    def _on_recycle_failed(self, message: str) -> None:
        self.status_pill.setText("Recycling could not start")
        self.status_text.setText(message)
        if not self._close_when_done:
            QMessageBox.warning(self, "Could not recycle selection", message)

    def _on_recycle_finished(self) -> None:
        job = self._recycle_job
        self._recycle_job = None
        if job:
            job.deleteLater()
        self.progress_bar.hide()
        self._update_controls()
        if self._close_when_done:
            QTimer.singleShot(0, self.close)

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
            state = Qt.CheckState.Checked if file_id in older_file_ids else Qt.CheckState.Unchecked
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

    def _update_selection_text(self) -> None:
        size = 0
        if self.result:
            size = sum(self.result.scan.catalog.get(key).size_bytes for key in self._selected)
        self.selection_text.setText(f"{len(self._selected):,} selected · {format_size(size)}")
        self.selection_text.setToolTip(
            "Logical size of unique selected files. Review before recycling."
        )
        self._update_controls()

    @Slot(QTreeWidgetItem, int)
    def _open_folder(self, item: QTreeWidgetItem, column: int) -> None:
        file_id = item.data(0, USER_ROLE)
        if self.result and file_id:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.result.scan.catalog.get(file_id).path.parent))
            )

    def closeEvent(self, event) -> None:
        if self._busy():
            self._close_when_done = True
            self.cancel_job()
            event.ignore()
        else:
            event.accept()


def run_app(demo: bool = False, folders: tuple[Path, ...] = ()) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("FileWise")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("FileWise Coursework")
    app.setStyle("Fusion")
    window = MainWindow()
    if app.primaryScreen() is not None:
        available = app.primaryScreen().availableGeometry()
        window.resize(
            min(window.width(), available.width()),
            min(window.height(), max(640, available.height() - 40)),
        )
    for folder in folders:
        window.add_folder(folder)
    window.show()
    if demo:
        QTimer.singleShot(0, window.load_demo)
    return app.exec()
