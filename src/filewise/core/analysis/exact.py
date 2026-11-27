from __future__ import annotations

import hashlib
import os
import stat
from collections import defaultdict
from collections.abc import Callable
from threading import Event
from time import monotonic

from filewise.contracts.models import (
    AnalysisResult,
    CatalogSnapshot,
    ExactGroup,
    FileRecord,
    Issue,
    OperationCancelled,
    Progress,
    path_key,
)
from filewise.core.scanning.policy import is_link_or_reparse


class FileChangedError(OSError):
    pass


def _check_state(record: FileRecord, info: os.stat_result, *, compare_ctime: bool = True) -> None:
    state = (info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)
    if state != record.state or not stat.S_ISREG(info.st_mode):
        raise FileChangedError("File changed since scanning. Scan again before reviewing it.")
    if compare_ctime and info.st_ctime_ns != record.ctime_ns:
        raise FileChangedError("File metadata changed since scanning. Scan again.")


def hash_record(record: FileRecord, cancel: Event) -> str:
    before = record.path.lstat()
    if is_link_or_reparse(record.path, before):
        raise FileChangedError("The file was replaced with a link; comparison skipped.")
    _check_state(record, before)
    digest = hashlib.sha256()
    with record.path.open("rb") as source:
        opened_info = os.fstat(source.fileno())
        # On Windows fstat can expose metadata-change time while path.stat
        # exposes birth time as ctime. Compare fstat to fstat, not to path ctime.
        _check_state(record, opened_info, compare_ctime=False)
        while True:
            if cancel.is_set():
                raise OperationCancelled
            block = source.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
        finished_info = os.fstat(source.fileno())
        _check_state(record, finished_info, compare_ctime=False)
        if finished_info.st_ctime_ns != opened_info.st_ctime_ns:
            raise FileChangedError("File metadata changed while reading; comparison skipped.")
    _check_state(record, record.path.lstat())
    return digest.hexdigest()


class ExactDuplicateService:
    def analyze(
        self,
        snapshot: CatalogSnapshot,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> AnalysisResult:
        cancel = cancel or Event()
        report = progress or (lambda update: None)
        by_size: dict[int, list[FileRecord]] = defaultdict(list)
        for record in snapshot.records:
            if cancel.is_set():
                raise OperationCancelled
            if record.comparison_allowed:
                by_size[record.size_bytes].append(record)
        candidates = [record for bucket in by_size.values() if len(bucket) > 1 for record in bucket]
        by_hash: dict[tuple[int, str], list[FileRecord]] = defaultdict(list)
        issues: list[Issue] = []
        hashed = 0
        last_report = 0.0
        report(Progress("Comparing", 0, len(candidates)))
        for position, record in enumerate(candidates, 1):
            if cancel.is_set():
                raise OperationCancelled
            try:
                digest = hash_record(record, cancel)
                by_hash[record.size_bytes, digest].append(record)
                hashed += 1
            except OSError as error:
                code = "changed" if isinstance(error, FileChangedError) else "unreadable"
                issues.append(Issue(record.path, code, str(error)))
            if position == len(candidates) or monotonic() - last_report >= 0.1:
                report(Progress("Comparing", position, len(candidates), record.name))
                last_report = monotonic()

        groups: list[ExactGroup] = []
        for (size, digest), members in by_hash.items():
            if len(members) < 2:
                continue
            stable: list[FileRecord] = []
            for record in members:
                if cancel.is_set():
                    raise OperationCancelled
                try:
                    info = record.path.lstat()
                    if is_link_or_reparse(record.path, info):
                        raise FileChangedError("The file was replaced with a link.")
                    _check_state(record, info)
                    stable.append(record)
                except OSError as error:
                    issues.append(Issue(record.path, "changed", str(error)))
            if len(stable) >= 2:
                stable.sort(key=lambda record: (-record.modified_ns, path_key(record.path)))
                groups.append(ExactGroup(f"{size}:{digest}", digest, tuple(stable)))
        groups.sort(key=lambda group: (-group.duplicate_bytes, group.group_id))
        if cancel.is_set():
            raise OperationCancelled
        return AnalysisResult(
            snapshot.scan_id, snapshot.revision, tuple(groups), tuple(issues), hashed
        )
