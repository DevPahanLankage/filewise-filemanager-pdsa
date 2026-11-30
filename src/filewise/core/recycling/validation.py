
from __future__ import annotations

import stat

from filewise.core.recycling.plan import PlannedFile
from filewise.core.scanning.policy import (
    ScanPolicy,
    has_link_ancestor,
    is_link_or_reparse,
)


class RecyclingValidationError(ValueError):
    """A reviewed file is no longer safe to recycle."""


def validate_planned_file(
    planned: PlannedFile,
    scan_id: str,
    policy: ScanPolicy,
) -> None:
    """Verify that a planned file still matches its reviewed state."""

    if planned.scan_id != scan_id:
        raise RecyclingValidationError("File belongs to a different scan.")

    try:
        if has_link_ancestor(planned.path):
            raise RecyclingValidationError(
                "Symbolic links and reparse points cannot be recycled."
            )

        info = planned.path.lstat()

        if is_link_or_reparse(planned.path, info):
            raise RecyclingValidationError(
                "Symbolic links and reparse points cannot be recycled."
            )

        if not stat.S_ISREG(info.st_mode):
            raise RecyclingValidationError("Only regular files can be recycled.")

        if policy.excluded(planned.path):
            raise RecyclingValidationError(
                "This file is inside a protected or excluded location."
            )

    except OSError as error:
        raise RecyclingValidationError(
            f"File is unavailable or cannot be inspected: {error}"
        ) from error

    current_state = (
        info.st_size,
        info.st_mtime_ns,
        info.st_dev,
        info.st_ino,
    )

    if current_state != planned.state or info.st_ctime_ns != planned.ctime_ns:
        raise RecyclingValidationError(
            "File has changed since the recycling plan was reviewed."
        )
