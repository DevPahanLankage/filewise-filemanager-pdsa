from __future__ import annotations

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import NAMESPACE_URL, uuid4, uuid5

from filewise.contracts.models import (
    FileRecord,
    Issue,
    OperationCancelled,
    Progress,
    ScanOptions,
    path_key,
)
from filewise.core.indexing.catalog import FileCatalog
from filewise.core.scanning.policy import ScanPolicy, has_link_ancestor, is_link_or_reparse


@dataclass(frozen=True, slots=True)
class ScanResult:
    catalog: FileCatalog
    issues: tuple[Issue, ...]
    excluded_count: int


class ScanService:
    def __init__(self, policy: ScanPolicy | None = None) -> None:
        self.policy = policy or ScanPolicy()

    def scan(
        self,
        options: ScanOptions,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> ScanResult:
        if not options.roots:
            raise ValueError("Choose at least one folder to scan.")
        cancel = cancel or Event()
        report = progress or (lambda update: None)
        catalog = FileCatalog(uuid4().hex)
        issues: list[Issue] = []
        seen_dirs: set[str] = set()
        seen_files: set[str] = set()
        excluded = 0
        last_report = 0.0
        pending = [(Path(os.path.abspath(root)), True) for root in reversed(options.roots)]

        def check_cancel() -> None:
            if cancel.is_set():
                raise OperationCancelled

        while pending:
            check_cancel()
            directory, selected_root = pending.pop()
            identity = path_key(directory)
            if identity in seen_dirs:
                continue
            seen_dirs.add(identity)
            try:
                if (selected_root and has_link_ancestor(directory)) or is_link_or_reparse(
                    directory
                ):
                    excluded += 1
                    issues.append(
                        Issue(directory, "link_skipped", "Links and junctions are skipped.")
                    )
                    continue
                if self.policy.excluded(directory):
                    excluded += 1
                    issues.append(Issue(directory, "protected", "Excluded by the scan policy."))
                    continue
                with os.scandir(directory) as entries:
                    for entry in entries:
                        check_cancel()
                        path = Path(entry.path)
                        try:
                            info = entry.stat(follow_symlinks=False)
                            if is_link_or_reparse(path, info):
                                excluded += 1
                                continue
                            if stat.S_ISDIR(info.st_mode):
                                if options.recursive:
                                    pending.append((path, False))
                                continue
                            if not stat.S_ISREG(info.st_mode):
                                excluded += 1
                                continue
                            key = path_key(path)
                            if key in seen_files:
                                continue
                            seen_files.add(key)
                            # DirEntry.stat() omits st_dev/st_ino on Windows. Use
                            # full stat data for identity checks during hashing.
                            info = path.stat(follow_symlinks=False)
                            if is_link_or_reparse(path, info) or not stat.S_ISREG(info.st_mode):
                                excluded += 1
                                continue
                            record = FileRecord(
                                file_id=uuid5(NAMESPACE_URL, key).hex,
                                scan_id=catalog.scan_id,
                                path=path,
                                size_bytes=info.st_size,
                                modified_ns=info.st_mtime_ns,
                                created_ns=getattr(info, "st_birthtime_ns", None),
                                ctime_ns=info.st_ctime_ns,
                                device_id=info.st_dev,
                                inode=info.st_ino,
                            )
                            catalog.add(record)
                            if monotonic() - last_report >= 0.1:
                                report(Progress("Scanning", len(catalog), detail=str(path)))
                                last_report = monotonic()
                        except OSError as error:
                            issues.append(Issue(path, "unreadable", str(error)))
            except OSError as error:
                issues.append(Issue(directory, "unreadable", str(error)))

        check_cancel()
        report(Progress("Scanning", len(catalog), len(catalog)))
        return ScanResult(catalog, tuple(issues), excluded)
