from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from threading import Event
from time import monotonic

from PySide6.QtCore import QThread, Signal

from filewise.contracts.models import (
    AnalysisResult,
    FileQuery,
    FileRecord,
    Issue,
    OperationCancelled,
    RecyclePlan,
    RecycleResult,
)
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.analysis.service import AnalysisService
from filewise.core.recycling.service import RecycleService
from filewise.core.scanning.scanner import ScanOptions, ScanResult, ScanService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class JobResult:
    scan: ScanResult
    records: tuple[FileRecord, ...]
    analysis: AnalysisResult
    elapsed_seconds: float
    query: FileQuery = field(default_factory=FileQuery)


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
            self.completed.emit(
                JobResult(scan, snapshot.records, analysis, monotonic() - started, self.query)
            )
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


@dataclass(frozen=True, slots=True)
class RecycleJobResult:
    receipt: RecycleResult
    refreshed: JobResult | None
    refresh_error: str = ""


class RecycleJob(QThread):
    progress = Signal(object)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(
        self, service: RecycleService, plan: RecyclePlan, previous: JobResult, parent=None
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.plan = plan
        self.previous = previous
        self.cancel_event = Event()

    def run(self) -> None:
        started = monotonic()
        try:
            receipt = self.service.execute(
                self.plan, confirmed=True, cancel=self.cancel_event, progress=self.progress.emit
            )
        except Exception as error:
            logger.exception("Recycle operation could not start")
            self.failed.emit(str(error))
            return
        # Writes may already have happened: always return the receipt even if
        # cancellation or analysis failure prevents a complete refresh.
        catalog = self.previous.scan.catalog
        for file_id in receipt.recycled_ids:
            catalog.remove(file_id)
        refreshed = None
        refresh_error = ""
        try:
            snapshot = catalog.snapshot(self.previous.query)
            analysis = AnalysisService().analyze(snapshot, self.cancel_event, self.progress.emit)
            issues = tuple(
                Issue(item.path, "recycle_" + item.status, item.detail)
                for item in receipt.outcomes
                if item.status != "recycled"
            )
            analysis = replace(analysis, issues=analysis.issues + issues)
            refreshed = JobResult(
                self.previous.scan,
                snapshot.records,
                analysis,
                monotonic() - started,
                self.previous.query,
            )
        except OperationCancelled:
            refresh_error = "Refresh cancelled. Rescan to update the remaining groups."
        except Exception as error:
            logger.exception("Results refresh failed after recycling")
            refresh_error = f"Rescan to refresh the remaining groups: {error}"
        self.completed.emit(RecycleJobResult(receipt, refreshed, refresh_error))
