from __future__ import annotations

import os
import stat
from pathlib import Path


def is_link_or_reparse(path: Path, info: os.stat_result | None = None) -> bool:
    info = info or path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def has_link_ancestor(path: Path) -> bool:
    return any(is_link_or_reparse(part) for part in (path, *path.parents))


class ScanPolicy:
    """Protected locations, links, application environments, and Git internals."""

    excluded_names = frozenset(
        {"$recycle.bin", "system volume information", ".git", ".venv", "__pycache__"}
    )

    def __init__(self, protected_roots: tuple[Path, ...] | None = None) -> None:
        if protected_roots is None:
            locations = (
                "SystemRoot",
                "WINDIR",
                "ProgramFiles",
                "ProgramFiles(x86)",
                "ProgramW6432",
                "ProgramData",
                "LOCALAPPDATA",
                "APPDATA",
            )
            protected_roots = tuple(
                Path(os.environ[key]) for key in locations if os.environ.get(key)
            )
        self.protected_roots = tuple(root.resolve() for root in protected_roots)

    def excluded(self, path: Path) -> bool:
        if any(part.casefold() in self.excluded_names for part in path.parts):
            return True
        resolved = path.resolve()
        return any(resolved.is_relative_to(root) for root in self.protected_roots)
