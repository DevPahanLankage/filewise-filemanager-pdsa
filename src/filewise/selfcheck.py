"""Packaged checks on fresh samples; native recycling requires a separate opt-in."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from filewise.application.workers import JobResult
from filewise.contracts.models import ScanOptions
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.analysis.image_hashing import ImageHashingService
from filewise.core.analysis.service import AnalysisService
from filewise.core.scanning.scanner import ScanService
from filewise.demo import create_demo_folder
from filewise.ui.window import MainWindow


def run_self_check(recycle_fixture: bool = False) -> int:
    root = create_demo_folder()
    scan = ScanService().scan(ScanOptions((root,)))
    snapshot = scan.catalog.snapshot()
    analysis = AnalysisService().analyze(snapshot)
    assert len(snapshot.records) == 6 and len(analysis.exact_groups) == 2
    assert analysis.related_groups and analysis.related_complete and not analysis.issues
    records = {record.name: record for record in snapshot.records}
    diff = ComparisonService().compare(
        records["project-notes.txt"], records["project-notes-v2.txt"]
    )
    assert diff.complete and any(block.kind == "added" for block in diff.blocks)
    _check_packaged_formats(root / "format-check")
    if os.name == "nt":
        # Exercise imports needed by the adapter without running a file operation.
        import pythoncom
        from win32com.server.policy import DesignatedWrapPolicy
        from win32com.shell import shell, shellcon

        assert DesignatedWrapPolicy is not None and pythoncom is not None
        assert shell.IID_IFileOperation and shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    window = MainWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.show()
    window._on_completed(JobResult(scan, snapshot.records, analysis, 0))
    window._on_comparison_completed(diff)
    app.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    assert window.related_tree.topLevelItemCount() == len(analysis.related_groups)
    assert "ADDED" in window.compare_right_output.toPlainText()
    asset = Path(__file__).parent / "ui" / "assets" / "check.svg"
    assert asset.is_file() and not QPixmap(str(asset)).isNull()
    if recycle_fixture:
        # Only a freshly generated sample from this invocation is eligible.
        target = analysis.exact_groups[0].members[-1]
        assert target.path.resolve().is_relative_to(root.resolve())
        window._file_items[target.file_id][0].setCheckState(0, Qt.CheckState.Checked)
        plan = window.recycler.prepare(scan.catalog, [target.file_id])
        window._start_recycling(plan)
        loop = QEventLoop()
        window._recycle_job.finished.connect(loop.quit)
        QTimer.singleShot(30000, loop.quit)
        loop.exec()
        app.processEvents()
        assert window._recycle_job is None, "Native recycling diagnostic timed out"
        receipt = window.recycle_results.topLevelItem(0)
        assert receipt is not None and receipt.text(1) == "recycled", (
            receipt.text(2) if receipt is not None else "No native receipt"
        )
        assert not target.path.exists() and len(scan.catalog) == 5
        scan.catalog.index.validate()
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    return 0


def _check_packaged_formats(root: Path) -> None:
    from docx import Document
    from PIL import Image, ImageDraw
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    root.mkdir()
    text = "FileWise portable format check"
    document = Document()
    document.add_table(rows=1, cols=1).cell(0, 0).text = text
    document.save(root / "format.docx")
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    with (root / "format.pdf").open("wb") as output:
        writer.write(output)
    image = Image.new("RGB", (80, 80), "white")
    ImageDraw.Draw(image).rectangle((10, 10, 40, 60), fill="black")
    image.save(root / "format.png")
    snapshot = ScanService().scan(ScanOptions((root,))).catalog.snapshot()
    for record in snapshot.records:
        if record.extension == ".png":
            assert len(ImageHashingService().hash_image(record)) == 16
        else:
            assert text in TextExtractionService().extract(record)
