
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from threading import Event

from filewise.contracts.models import OperationCancelled
from filewise.core.analysis.content import check_cancel
from filewise.core.indexing.catalog import FileCatalog
from filewise.core.recycling.adapter import (
    RecyclingAdapterError,
    WindowsRecycleBinAdapter,
)
from filewise.core.recycling.plan import PlannedFile, RecyclingPlan
from filewise.core.recycling.validation import (
    RecyclingValidationError,
    validate_planned_file,
)
from filewise.core.scanning.policy import ScanPolicy


class RecyclingStatus(StrEnum):
    RECYCLED = "recycled"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class RecyclingFileResult:
    file_id: str
    path: Path
    status: RecyclingStatus
    message: str


@dataclass(frozen=True, slots=True)
class RecyclingResult:
    scan_id: str
    outcomes: tuple[RecyclingFileResult, ...]
    cancelled: bool = False

    @property
    def recycled_count(self) -> int:
        return sum(
            outcome.status is RecyclingStatus.RECYCLED
            for outcome in self.outcomes
        )

    @property
    def failed_count(self) -> int:
        return sum(
            outcome.status is RecyclingStatus.FAILED
            for outcome in self.outcomes
        )

    @property
    def cancelled_count(self) -> int:
        return sum(
            outcome.status is RecyclingStatus.CANCELLED
            for outcome in self.outcomes
        )


class RecyclingPlanError(ValueError):
    """The recycling plan no longer matches the current catalogue."""


class RecyclingService:
    """Safely recycle reviewed files and update their catalogue entries."""

    def __init__(
        self,
        policy: ScanPolicy,
        adapter: WindowsRecycleBinAdapter | None = None,
    ) -> None:
        self.policy = policy
        self.adapter = adapter or WindowsRecycleBinAdapter()

    def recycle(
        self,
        plan: RecyclingPlan,
        catalog: FileCatalog,
        cancel: Event | None = None,
    ) -> RecyclingResult:
        if catalog.scan_id != plan.scan_id:
            raise RecyclingPlanError("The scan has changed. Review the files again.")

        if catalog.revision != plan.catalog_revision:
            raise RecyclingPlanError(
                "The catalogue has changed. Create a new recycling review."
            )

        expected_revision = plan.catalog_revision
        outcomes: list[RecyclingFileResult] = []

        for index, planned in enumerate(plan.files):
            try:
                check_cancel(cancel)
            except OperationCancelled:
                outcomes.extend(
                    RecyclingFileResult(
                        file_id=item.file_id,
                        path=item.path,
                        status=RecyclingStatus.CANCELLED,
                        message="Recycling was cancelled before this file.",
                    )
                    for item in plan.files[index:]
                )
                return RecyclingResult(
                    scan_id=plan.scan_id,
                    outcomes=tuple(outcomes),
                    cancelled=True,
                )

            if (
                catalog.scan_id != plan.scan_id
                or catalog.revision != expected_revision
            ):
                outcomes.extend(
                    RecyclingFileResult(
                        file_id=item.file_id,
                        path=item.path,
                        status=RecyclingStatus.FAILED,
                        message="The catalogue changed during recycling.",
                    )
                    for item in plan.files[index:]
                )
                break

            record = catalog.get(planned.file_id)

            if record is None or PlannedFile.from_record(record) != planned:
                outcomes.append(
                    RecyclingFileResult(
                        file_id=planned.file_id,
                        path=planned.path,
                        status=RecyclingStatus.FAILED,
                        message="The catalogue record no longer matches the review.",
                    )
                )
                continue

            try:
                validate_planned_file(
                    planned,
                    plan.scan_id,
                    self.policy,
                )
            except RecyclingValidationError as error:
                outcomes.append(
                    RecyclingFileResult(
                        file_id=planned.file_id,
                        path=planned.path,
                        status=RecyclingStatus.FAILED,
                        message=str(error),
                    )
                )
                continue

            try:
                self.adapter.recycle(planned.path)
            except RecyclingAdapterError as error:
                outcomes.append(
                    RecyclingFileResult(
                        file_id=planned.file_id,
                        path=planned.path,
                        status=RecyclingStatus.FAILED,
                        message=str(error),
                    )
                )
                continue

            removed = catalog.remove(planned.file_id)

            if removed:
                expected_revision += 1
                message = "File moved to the Recycle Bin."
            else:
                message = (
                    "File was recycled, but its catalogue entry "
                    "could not be removed."
                )

            outcomes.append(
                RecyclingFileResult(
                    file_id=planned.file_id,
                    path=planned.path,
                    status=RecyclingStatus.RECYCLED,
                    message=message,
                )
            )

        return RecyclingResult(
            scan_id=plan.scan_id,
            outcomes=tuple(outcomes),
        )
