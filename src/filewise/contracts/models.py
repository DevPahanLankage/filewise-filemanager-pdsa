from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def path_key(path: Path) -> str:
    """Absolute, platform-normalized identity; never use a file name as an ID."""
    return os.path.normcase(os.path.abspath(path))


@dataclass(frozen=True, slots=True)
class FileRecord:
    file_id: str
    scan_id: str
    path: Path
    size_bytes: int
    modified_ns: int
    created_ns: int | None
    ctime_ns: int
    device_id: int
    inode: int

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()

    @property
    def state(self) -> tuple[int, int, int, int]:
        # Windows stat/fstat disagree about ctime on some Python versions.
        # Compare portable identity here; callers validate ctime within one API.
        return self.size_bytes, self.modified_ns, self.device_id, self.inode

    @property
    def comparison_allowed(self) -> bool:
        # Shortcuts are catalogued for review but never read for content comparison.
        return self.extension != ".lnk"


@dataclass(frozen=True, slots=True)
class FileQuery:
    modified_from_ns: int | None = None
    modified_before_ns: int | None = None
    extensions: frozenset[str] = field(default_factory=frozenset)
    min_size_bytes: int = 0
    max_size_bytes: int | None = None

    def __post_init__(self) -> None:
        normalized = frozenset("." + ext.lower().lstrip(".") for ext in self.extensions)
        object.__setattr__(self, "extensions", normalized)
        if self.min_size_bytes < 0:
            raise ValueError("Minimum size cannot be negative.")
        if self.max_size_bytes is not None and self.max_size_bytes < self.min_size_bytes:
            raise ValueError("Maximum size must be at least the minimum size.")
        if (
            self.modified_from_ns is not None
            and self.modified_before_ns is not None
            and self.modified_from_ns >= self.modified_before_ns
        ):
            raise ValueError("The date range must end after it starts.")


@dataclass(frozen=True, slots=True)
class ScanOptions:
    roots: tuple[Path, ...]
    recursive: bool = True


@dataclass(frozen=True, slots=True)
class Issue:
    path: Path
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class Progress:
    stage: str
    completed: int
    total: int | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class CatalogSnapshot:
    scan_id: str
    revision: int
    records: tuple[FileRecord, ...]


@dataclass(frozen=True, slots=True)
class ExactGroup:
    group_id: str
    sha256: str
    members: tuple[FileRecord, ...]  # Most recently modified first.

    @property
    def recommended_file_id(self) -> str:
        return self.members[0].file_id

    @property
    def duplicate_bytes(self) -> int:
        return self.members[0].size_bytes * (len(self.members) - 1)


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    scan_id: str
    catalog_revision: int
    exact_groups: tuple[ExactGroup, ...]
    issues: tuple[Issue, ...]
    files_hashed: int


class OperationCancelled(Exception):
    """Cooperative cancellation: discard this job, preserving previous results."""


@dataclass(frozen=True, slots=True)
class RelatedGroup:
    group_id: str
    similarity_type: str
    members: tuple[FileRecord, ...]
    average_similarity: float

    @property
    def recommended_file_id(self) -> str:
        return self.members[0].file_id


@dataclass(frozen=True, slots=True)
class RelatedAnalysisResult:
    scan_id: str
    catalog_revision: int
    related_groups: tuple[RelatedGroup, ...]
    issues: tuple[Issue, ...]
