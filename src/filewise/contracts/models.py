from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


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
class AnalysisOptions:
    text_threshold: float = 0.35
    image_threshold: float = 0.90
    max_source_bytes: int = 64 * 1024 * 1024
    max_text_characters: int = 1_000_000
    max_total_text_characters: int = 16_000_000
    max_pair_comparisons: int = 250_000
    max_diff_lines: int = 10_000

    def __post_init__(self) -> None:
        for threshold in (self.text_threshold, self.image_threshold):
            if not math.isfinite(threshold) or not 0 < threshold <= 1:
                raise ValueError("Similarity thresholds must be finite values in (0, 1].")
        for limit in (
            self.max_source_bytes,
            self.max_text_characters,
            self.max_total_text_characters,
            self.max_pair_comparisons,
            self.max_diff_lines,
        ):
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                raise ValueError("Analysis limits must be positive integers.")


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    scan_id: str
    catalog_revision: int
    exact_groups: tuple[ExactGroup, ...]
    issues: tuple[Issue, ...]
    files_hashed: int
    related_groups: tuple[RelatedGroup, ...] = ()
    related_complete: bool = True
    analysis_options: AnalysisOptions | None = None


class OperationCancelled(Exception):
    """Cooperative cancellation: discard this job, preserving previous results."""


@dataclass(frozen=True, slots=True)
class SimilarityMatch:
    left_file_id: str
    right_file_id: str
    score: float
    method: str
    threshold: float

    @property
    def qualifies(self) -> bool:
        return self.score >= self.threshold


@dataclass(frozen=True, slots=True)
class RelatedGroup:
    group_id: str
    similarity_type: str
    members: tuple[FileRecord, ...]
    average_similarity: float
    matches: tuple[SimilarityMatch, ...] = ()

    @property
    def recommended_file_id(self) -> str:
        return self.members[0].file_id

    @property
    def newest_file_ids(self) -> tuple[str, ...]:
        return tuple(
            r.file_id for r in self.members if r.modified_ns == self.members[0].modified_ns
        )

    @property
    def average_link_similarity(self) -> float:
        qualifying = [match.score for match in self.matches if match.qualifies]
        return sum(qualifying) / len(qualifying) if qualifying else 0.0

    @property
    def has_indirect_matches(self) -> bool:
        return any(not match.qualifies for match in self.matches)


@dataclass(frozen=True, slots=True)
class RelatedAnalysisResult:
    scan_id: str
    catalog_revision: int
    related_groups: tuple[RelatedGroup, ...]
    issues: tuple[Issue, ...]
    options: AnalysisOptions = field(default_factory=AnalysisOptions)
    complete: bool = True


@dataclass(frozen=True, slots=True)
class ExtractedText:
    file_id: str
    text: str
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True, slots=True)
class DiffBlock:
    kind: Literal["equal", "added", "removed", "changed"]
    left_start: int  # Zero-based line offsets; line endings are preserved.
    right_start: int
    left_lines: tuple[str, ...]
    right_lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DocumentDiff:
    left_file_id: str
    right_file_id: str
    blocks: tuple[DiffBlock, ...]
    issues: tuple[Issue, ...] = ()
    complete: bool = True


@dataclass(frozen=True, slots=True)
class RecyclePlan:
    plan_id: str
    scan_id: str
    catalog_revision: int
    records: tuple[FileRecord, ...]

    @property
    def selected_bytes(self) -> int:
        return sum(record.size_bytes for record in self.records)


@dataclass(frozen=True, slots=True)
class RecycleOutcome:
    file_id: str
    path: Path
    status: Literal["recycled", "failed", "stale", "unsupported", "cancelled", "indeterminate"]
    detail: str


@dataclass(frozen=True, slots=True)
class RecycleResult:
    plan_id: str
    outcomes: tuple[RecycleOutcome, ...]

    @property
    def recycled_ids(self) -> tuple[str, ...]:
        return tuple(item.file_id for item in self.outcomes if item.status == "recycled")
