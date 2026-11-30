from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from filewise.contracts.models import RecyclePlan


class RecycleReview(QDialog):
    def __init__(self, plan: RecyclePlan, size_text: str, whole_groups: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review files before recycling")
        self.resize(850, 480)
        layout = QVBoxLayout(self)
        summary = QLabel(f"{len(plan.records)} selected files · {size_text} logical size")
        layout.addWidget(summary)
        note = QLabel(
            "These files will move to the Windows Recycle Bin. "
            "Disk space is reclaimed only after permanent removal from the bin."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        if whole_groups:
            warning = QLabel(
                f"You selected every copy in {whole_groups} exact duplicate group(s). "
                "Review these selections carefully."
            )
            warning.setWordWrap(True)
            layout.addWidget(warning)
        tree = QTreeWidget()
        tree.setHeaderLabels(["File", "Bytes", "Full location"])
        tree.setRootIsDecorated(False)
        for record in plan.records:
            item = QTreeWidgetItem(tree, [record.name, f"{record.size_bytes:,}", str(record.path)])
            item.setToolTip(0, record.name)
            item.setToolTip(2, str(record.path))
        tree.setColumnWidth(0, 210)
        tree.setColumnWidth(1, 100)
        layout.addWidget(tree, 1)
        self.reviewed = QCheckBox("I reviewed this selection and want to recycle these files.")
        layout.addWidget(self.reviewed)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.confirm_button = buttons.addButton(
            "Move to Recycle Bin", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.confirm_button.setEnabled(False)
        self.confirm_button.setAutoDefault(False)
        self.reviewed.toggled.connect(self.confirm_button.setEnabled)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
