import gc
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication


def pytest_addoption(parser):
    parser.addoption(
        "--run-recycle", action="store_true", help="Recycle disposable native fixtures"
    )


def pytest_configure(config):
    config.addinivalue_line("markers", "windows_recycle: opt-in disposable Windows recycling")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-recycle"):
        for item in items:
            if "windows_recycle" in item.keywords:
                item.add_marker(
                    pytest.mark.skip(reason="Use --run-recycle for disposable native test")
                )


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    yield app
    # Destroy widgets and queued QThread wrappers while QApplication is alive,
    # rather than depending on Python/Qt interpreter shutdown ordering.
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()
