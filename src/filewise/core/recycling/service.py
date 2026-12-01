from __future__ import annotations

from collections.abc import Callable, Iterable
from threading import Event
from uuid import uuid4

from filewise.contracts.models import Progress, RecycleOutcome, RecyclePlan, RecycleResult, path_key
from filewise.core.analysis.content import FileChangedError, validate_record
from filewise.core.indexing.catalog import FileCatalog
from filewise.core.recycling.windows import UnsupportedRecycleError, WindowsRecycleBackend
from filewise.core.scanning.policy import ScanPolicy, has_link_ancestor


class RecycleService:
    def __init__(self, backend=None, policy: ScanPolicy | None = None) -> None:
        self.backend = backend or WindowsRecycleBackend()
        self.policy = policy or ScanPolicy()
        self._plans: dict[str, RecyclePlan] = {}

    def _validate(self, record) -> None:
        validate_record(record)
        if not record.path.is_absolute() or has_link_ancestor(record.path):
            raise UnsupportedRecycleError("Linked paths cannot be recycled by FileWise.")
        if self.policy.excluded(record.path):
            raise UnsupportedRecycleError("This location is excluded by the scan policy.")
        self.backend.check_supported(record)

    def prepare(self, catalog: FileCatalog, selected_ids: Iterable[str]) -> RecyclePlan:
        records = []
        seen = set()
        for file_id in dict.fromkeys(selected_ids):
            try:
                record = catalog.get(file_id)
            except KeyError as error:
                raise ValueError(
                    "A selected file is no longer in the catalog. Rescan first."
                ) from error
            self._validate(record)
            identity = path_key(record.path)
            if identity not in seen:
                records.append(record)
                seen.add(identity)
        if not records:
            raise ValueError("Select at least one file to review.")
        records.sort(key=lambda record: path_key(record.path))
        plan = RecyclePlan(uuid4().hex, catalog.scan_id, catalog.revision, tuple(records))
        self._plans.clear()
        self._plans[plan.plan_id] = plan
        return plan

    def execute(
        self,
        plan: RecyclePlan,
        *,
        confirmed: bool = False,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> RecycleResult:
        if not confirmed:
            raise ValueError("The exact reviewed selection must be explicitly confirmed.")
        if self._plans.pop(plan.plan_id, None) != plan:
            raise ValueError("This review has expired or was already used. Review the files again.")
        report = progress or (lambda update: None)
        outcomes = []
        for position, record in enumerate(plan.records, 1):
            if cancel is not None and cancel.is_set():
                outcomes.append(
                    RecycleOutcome(
                        record.file_id,
                        record.path,
                        "cancelled",
                        "Not attempted because the operation was cancelled.",
                    )
                )
                continue
            attempted = False
            try:
                self._validate(record)
                if cancel is not None and cancel.is_set():
                    outcomes.append(
                        RecycleOutcome(
                            record.file_id,
                            record.path,
                            "cancelled",
                            "Not attempted because the operation was cancelled.",
                        )
                    )
                    continue
                attempted = True
                outcome = self.backend.recycle(record)
            except Exception as error:
                status = (
                    "indeterminate"
                    if attempted and not record.path.exists()
                    else "stale"
                    if isinstance(error, (FileChangedError, FileNotFoundError))
                    else "unsupported"
                    if isinstance(error, UnsupportedRecycleError)
                    else "failed"
                )
                outcome = RecycleOutcome(record.file_id, record.path, status, str(error))
            outcomes.append(outcome)
            report(Progress("Recycling", position, len(plan.records), str(record.path)))
        return RecycleResult(plan.plan_id, tuple(outcomes))
