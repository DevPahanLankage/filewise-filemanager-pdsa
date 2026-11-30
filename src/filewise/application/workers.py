from __future__ import annotations

import logging
from dataclasses import dataclass
from threading import Event
from time import monotonic

from PySide6.QtCore import QThread, Signal

from filewise.contracts.models import (
    AnalysisResult,
    FileQuery,
    FileRecord,
    OperationCancelled,
)
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.analysis.service import AnalysisService
from filewise.core.indexing.catalog import FileCatalog
from filewise.core.recycling.plan import RecyclingPlan
from filewise.core.recycling.service import RecyclingService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanOptions, ScanResult, ScanService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class JobResult:
    scan: ScanResult
    records: tuple[FileRecord, ...]
    analysis: AnalysisResult
    elapsed_seconds: float


class ScanJob(QThread):
    progress = Signal(object)
    completed = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        query: FileQuery,
        options: ScanOptions | None = None,
        existing_scan: ScanResult | None = None,
        scanner: ScanService | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.cancel_event = Event()
        self.query = query
        self.options = options
        self.existing_scan = existing_scan
        self.scanner = scanner or ScanService()

    def run(self) -> None:
        started = monotonic()
        try:
            if self.options is not None:
                scan = self.scanner.scan(self.options, self.cancel_event, self.progress.emit)
            elif self.existing_scan is not None:
                scan = self.existing_scan
            else:
                raise ValueError("No folders or catalog supplied.")
            snapshot = scan.catalog.snapshot(self.query)
            analysis = AnalysisService().analyze(snapshot, self.cancel_event, self.progress.emit)
            if self.cancel_event.is_set():
                raise OperationCancelled
            self.completed.emit(JobResult(scan, snapshot.records, analysis, monotonic() - started))
        except OperationCancelled:
            self.cancelled.emit()
        except Exception as error:
            logger.exception("FileWise job failed")
            self.failed.emit(str(error) or type(error).__name__)

class ComparisonJob(QThread):
    progress = Signal(object)
    completed = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        left: FileRecord,
        right: FileRecord,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.cancel_event = Event()
        self.left = left
        self.right = right

    def run(self) -> None:
        try:
            result = ComparisonService().compare(
                self.left,
                self.right,
                self.cancel_event,
                self.progress.emit,
            )
            if self.cancel_event.is_set():
                raise OperationCancelled
            self.completed.emit(result)
        except OperationCancelled:
            self.cancelled.emit()
        except Exception as error:
            logger.exception("Document comparison failed")
            self.failed.emit(str(error) or type(error).__name__)

class RecyclingJob(QThread):
    progress = Signal(object)
    completed = Signal(object)
    cancelled = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        plan: RecyclingPlan,
        catalog: FileCatalog,
        policy: ScanPolicy | None = None,
        service: RecyclingService | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.cancel_event = Event()
        self.plan = plan
        self.catalog = catalog
        self.service = service or RecyclingService(
            policy=policy or ScanPolicy()
        )

    def run(self) -> None:
        try:
            result = self.service.recycle(
                self.plan,
                self.catalog,
                self.cancel_event,
            )

            if result.cancelled:
                self.cancelled.emit(result)
            else:
                self.completed.emit(result)

        except Exception as error:
            logger.exception("FileWise recycling job failed")
            self.failed.emit(str(error) or type(error).__name__)
