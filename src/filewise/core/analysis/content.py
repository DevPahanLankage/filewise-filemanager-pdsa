"""Bounded, cancellation-aware input with Windows-safe file-state checks."""

from __future__ import annotations

import os
import stat
from threading import Event

from filewise.contracts.models import AnalysisOptions, FileRecord, Issue, OperationCancelled
from filewise.core.scanning.policy import is_link_or_reparse


class FileChangedError(OSError):
    """The scanned file state no longer describes this input."""


class AnalysisInputError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def check_cancel(cancel: Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise OperationCancelled


def check_state(record: FileRecord, info: os.stat_result, *, path_stat: bool = True) -> None:
    state = (info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)
    if state != record.state or not stat.S_ISREG(info.st_mode):
        raise FileChangedError("File changed since scanning. Scan again before comparing it.")
    if path_stat and info.st_ctime_ns != record.ctime_ns:
        raise FileChangedError("File metadata changed since scanning. Scan again.")


def validate_record(record: FileRecord) -> None:
    info = record.path.lstat()
    if is_link_or_reparse(record.path, info):
        raise FileChangedError("The file was replaced with a link; comparison skipped.")
    check_state(record, info)


def read_content(record: FileRecord, cancel: Event | None, options: AnalysisOptions) -> bytes:
    check_cancel(cancel)
    validate_record(record)
    if not record.comparison_allowed:
        raise AnalysisInputError("unsupported", "Shortcuts are excluded from comparison.")
    if record.size_bytes > options.max_source_bytes:
        raise AnalysisInputError(
            "resource_limit", "File exceeds the configured analysis size limit."
        )
    chunks: list[bytes] = []
    total = 0
    with record.path.open("rb") as source:
        opened = os.fstat(source.fileno())
        check_state(record, opened, path_stat=False)
        while True:
            check_cancel(cancel)
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > options.max_source_bytes:
                raise AnalysisInputError("resource_limit", "Input grew beyond the analysis limit.")
            chunks.append(chunk)
        finished = os.fstat(source.fileno())
        check_state(record, finished, path_stat=False)
        # Compare Windows descriptor ctime only with descriptor ctime.
        if opened.st_ctime_ns != finished.st_ctime_ns:
            raise FileChangedError("File metadata changed while reading.")
    validate_record(record)
    check_cancel(cancel)
    return b"".join(chunks)


def issue_for(record: FileRecord, error: OSError | ValueError) -> Issue:
    code = (
        "changed" if isinstance(error, FileChangedError) else getattr(error, "code", "unreadable")
    )
    return Issue(record.path, code, str(error))
