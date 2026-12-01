from pathlib import Path

STYLESHEET = """
QWidget {
    font-family: "Segoe UI";
    font-size: 13px;
    color: #253447;
}
QMainWindow, QWidget#workspace, QWidget#avlPage { background: #f4f6f8; }
QDialog { background: #f4f6f8; }
QFrame#sidebar { background: #142536; border: none; }
QLabel#brand { color: #ffffff; font-size: 27px; font-weight: 700; }
QLabel#brandMark { color: #7de0b2; font-size: 31px; font-weight: 700; }
QLabel#sidebarSubtitle { color: #9eb0c1; font-size: 11px; }
QLabel#navLabel { color: #7f94a8; font-size: 10px; font-weight: 700; }
QLabel#sidebarFoot { color: #9eb0c1; font-size: 11px; }
QPushButton#navButton {
    text-align: left; padding: 12px 15px; border: none;
    background: transparent; color: #b6c6d5; border-radius: 7px;
}
QPushButton#navButton:hover { background: #20384d; color: white; }
QPushButton#navButton:checked { background: #26463f; color: #a0f0ca; font-weight: 600; }
QLabel#eyebrow { color: #3e8066; font-size: 10px; font-weight: 700; }
QLabel#pageTitle { color: #142536; font-size: 28px; font-weight: 700; }
QLabel#subtitle { color: #68788a; font-size: 12px; }
QLabel#statusPill {
    color: #30765a; background: #e4f1e9; padding: 7px 12px;
    border-radius: 12px; font-size: 11px; font-weight: 600;
}
QFrame#card { background: white; border: 1px solid #e0e5eb; border-radius: 9px; }
QLabel#cardLabel { color: #738193; font-size: 11px; }
QLabel#cardValue { color: #193348; font-size: 26px; font-weight: 700; }
QLabel#cardNote { color: #83909e; font-size: 10px; }
QLabel#sectionTitle { color: #1d3448; font-size: 14px; font-weight: 600; }
QLabel#hint { color: #718093; font-size: 11px; }
QPushButton {
    background: white; border: 1px solid #d8e0e7;
    border-radius: 6px; padding: 8px 13px; font-weight: 600;
}
QPushButton:hover { background: #f0f5f4; border-color: #9ab6aa; }
QPushButton:pressed { background: #dfeae4; }
QPushButton:disabled { color: #9ca8b4; background: #f3f5f7; border-color: #e2e7ec; }
QPushButton#primary {
    color: white; background: #27805d; border-color: #27805d; padding: 10px 20px;
}
QPushButton#primary:hover { background: #206c4f; }
QPushButton#primary:disabled { background: #99b6a7; border-color: #99b6a7; }
QPushButton#subtle { color: #64758a; background: transparent; border-color: transparent; }
QListWidget { background: #f8fafb; border: 1px solid #e4e9ee; border-radius: 5px; }
QListWidget::item { padding: 5px 8px; }
QListWidget::item:selected { background: #e1eee7; color: #1e5e44; }
QLineEdit, QDateEdit, QDoubleSpinBox, QComboBox {
    background: white; border: 1px solid #dce3e9; border-radius: 5px;
    padding: 6px; min-height: 18px;
}
QLineEdit:focus, QDateEdit:focus, QDoubleSpinBox:focus { border-color: #439874; }
QDateEdit:disabled { background: #f5f7f9; color: #9aa5b1; }
QComboBox QAbstractItemView {
    background: white; color: #253447;
    selection-background-color: #e1efe7; selection-color: #193e2d;
}
QCheckBox { spacing: 6px; }
QCheckBox::indicator, QTreeView::indicator {
    width: 14px; height: 14px; border: 1px solid #a9b8c4;
    border-radius: 3px; background: white;
}
QCheckBox::indicator:checked, QTreeView::indicator:checked {
    background: #27805d; border-color: #27805d; image: url("CHECKMARK_URL");
}
QTabWidget::pane { border: 1px solid #e0e5eb; background: white; border-radius: 7px; }
QTabBar::tab { padding: 11px 17px; color: #738193; background: transparent; }
QTabBar::tab:selected { color: #246f52; font-weight: 600; border-bottom: 3px solid #27805d; }
QTreeWidget {
    background: white; alternate-background-color: #fafbfc;
    border: none; outline: none; border-radius: 5px;
}
QTreeWidget::item { padding: 7px 4px; border-bottom: 1px solid #f0f3f5; }
QTreeWidget::item:selected { background: #e1efe7; color: #193e2d; }
QHeaderView::section {
    background: #f7f9fb; color: #758396; padding: 9px 6px;
    border: none; border-bottom: 1px solid #e4e9ee; font-size: 11px; font-weight: 600;
}
QProgressBar { background: #e4eae7; border: none; border-radius: 3px; max-height: 5px; }
QProgressBar::chunk { background: #38936c; border-radius: 3px; }
QPlainTextEdit {
    background: #f9fbfc; border: 1px solid #e0e5eb; border-radius: 7px;
    font-family: "Consolas"; font-size: 12px;
}
QScrollBar:vertical { background: #f5f7f9; width: 9px; }
QScrollBar::handle:vertical { background: #c5d0d9; border-radius: 4px; min-height: 25px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #193348; color: white; border: none; padding: 6px; }
""".replace("CHECKMARK_URL", (Path(__file__).parent / "assets" / "check.svg").as_posix())
