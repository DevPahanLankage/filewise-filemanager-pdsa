
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from filewise.contracts.models import FileRecord


@dataclass(frozen=True, slots=True)
class PlannedFile:
    """A file's identity and state captured for recycling review."""

    file_id: str
    scan_id: str
    path: Path
    size_bytes: int
    modified_ns: int
    ctime_ns: int
    device_id: int
    inode: int

    @classmethod
    def from_record(cls, record: FileRecord) -> PlannedFile:
        return cls(
            file_id=record.file_id,
            scan_id=record.scan_id,
            path=record.path,
            size_bytes=record.size_bytes,
            modified_ns=record.modified_ns,
            ctime_ns=record.ctime_ns,
            device_id=record.device_id,
            inode=record.inode,
        )

    @property
    def state(self) -> tuple[int, int, int, int]:
        return (
            self.size_bytes,
            self.modified_ns,
            self.device_id,
            self.inode,
        )


@dataclass(frozen=True, slots=True)
class RecyclingPlan:
    """An immutable snapshot of the files reviewed by the user."""

    scan_id: str
    catalog_revision: int
    files: tuple[PlannedFile, ...]

    @classmethod
    def create(
        cls,
        scan_id: str,
        catalog_revision: int,
        records: tuple[FileRecord, ...],
    ) -> RecyclingPlan:
        if not records:
            raise ValueError("Select at least one file to recycle.")

        if catalog_revision < 0:
            raise ValueError("Catalogue revision cannot be negative.")

        if any(record.scan_id != scan_id for record in records):
            raise ValueError("All planned files must belong to the same scan.")

        file_ids = [record.file_id for record in records]
        if len(file_ids) != len(set(file_ids)):
            raise ValueError("A recycling plan cannot contain duplicate files.")

        return cls(
            scan_id=scan_id,
            catalog_revision=catalog_revision,
            files=tuple(PlannedFile.from_record(record) for record in records),
        )
