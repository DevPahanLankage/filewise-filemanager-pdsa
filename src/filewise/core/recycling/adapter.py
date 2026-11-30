
from __future__ import annotations

import os
from pathlib import Path


class RecyclingAdapterError(RuntimeError):
    """The operating system could not recycle the requested file."""


class UnsupportedRecyclingPlatformError(RecyclingAdapterError):
    """Recycling through this adapter is unavailable on this platform."""


class WindowsRecycleBinAdapter:
    """Move files to the Windows Recycle Bin without permanent deletion."""

    def recycle(self, path: Path) -> None:
        if os.name != "nt":
            raise UnsupportedRecyclingPlatformError(
                "The Windows Recycle Bin is only available on Windows."
            )

        if not path.is_absolute():
            raise RecyclingAdapterError(
                "The file path must be absolute."
            )

        try:
            from send2trash import send2trash

            send2trash(str(path))
        except Exception as error:
            raise RecyclingAdapterError(
                f"Could not move the file to the Recycle Bin: {error}"
            ) from error
