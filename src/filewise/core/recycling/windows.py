from __future__ import annotations

import os
import sys

from filewise.contracts.models import FileRecord, RecycleOutcome
from filewise.core.analysis.content import check_state, validate_record


class UnsupportedRecycleError(ValueError):
    pass


class WindowsRecycleBackend:
    """IFileOperation only, with recycle flags and a permanent-delete veto."""

    def check_supported(self, record: FileRecord) -> None:
        if os.name != "nt" or sys.getwindowsversion().major < 10:
            raise UnsupportedRecycleError("Recycling requires Windows 10 or 11.")
        import win32file
        from win32com.shell import shell

        root = win32file.GetVolumePathName(str(record.path))
        if win32file.GetDriveType(root) != win32file.DRIVE_FIXED:
            raise UnsupportedRecycleError("Recycling is limited to local fixed drives.")
        try:
            shell.SHQueryRecycleBin(root)
        except Exception as error:
            raise UnsupportedRecycleError(
                "The Windows Recycle Bin is unavailable on this drive."
            ) from error

    def recycle(self, record: FileRecord) -> RecycleOutcome:
        self.check_supported(record)
        import msvcrt

        import win32con
        import win32file

        handle = win32file.CreateFile(
            str(record.path),
            win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_DELETE,
            None,
            win32con.OPEN_EXISTING,
            0x00200000,  # FILE_FLAG_OPEN_REPARSE_POINT
            None,
        )
        raw_handle = handle.Detach()
        try:
            descriptor = msvcrt.open_osfhandle(raw_handle, os.O_RDONLY | os.O_BINARY)
        except Exception:
            import win32api

            win32api.CloseHandle(raw_handle)
            raise
        # Deny new writers while allowing Windows to move this open file to the bin.
        with os.fdopen(descriptor, "rb") as source:
            check_state(record, os.fstat(source.fileno()), path_stat=False)
            validate_record(record)
            return self._perform(record)

    def _perform(self, record: FileRecord) -> RecycleOutcome:
        import pythoncom
        from win32com.server.exception import COMException
        from win32com.server.policy import DesignatedWrapPolicy
        from win32com.shell import shell, shellcon

        class Sink(DesignatedWrapPolicy):
            _com_interfaces_ = [shell.IID_IFileOperationProgressSink]
            _public_methods_ = [
                "StartOperations",
                "FinishOperations",
                "PreRenameItem",
                "PostRenameItem",
                "PreMoveItem",
                "PostMoveItem",
                "PreCopyItem",
                "PostCopyItem",
                "PreDeleteItem",
                "PostDeleteItem",
                "PreNewItem",
                "PostNewItem",
                "UpdateProgress",
                "ResetTimer",
                "PauseTimer",
                "ResumeTimer",
            ]

            def __init__(self):
                self._wrap_(self)
                self.recycled = False
                self.post_seen = False
                self.delete_error = None

            def _ok(self, *args):
                return 0

            StartOperations = FinishOperations = PreRenameItem = PostRenameItem = _ok
            PreMoveItem = PostMoveItem = PreCopyItem = PostCopyItem = _ok
            PreNewItem = PostNewItem = UpdateProgress = ResetTimer = PauseTimer = ResumeTimer = _ok

            def PreDeleteItem(self, flags, item):
                if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:
                    raise COMException(desc="Permanent deletion is forbidden.", hresult=-2147467260)
                return 0

            def PostDeleteItem(self, flags, item, result, newly_created):
                self.post_seen = True
                self.delete_error = result
                self.recycled = not (result & 0x80000000) and newly_created is not None
                return 0

        pythoncom.CoInitialize()
        sink = Sink()
        error_message = ""
        try:
            operation = pythoncom.CoCreateInstance(
                shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL, shell.IID_IFileOperation
            )
            flags = (
                shellcon.FOF_NOCONFIRMATION
                | shellcon.FOF_NOERRORUI
                | shellcon.FOF_SILENT
                | shellcon.FOF_NO_CONNECTED_ELEMENTS
                | 0x00100000
                | 0x20000000
                | 0x00080000
            )
            operation.SetOperationFlags(flags)
            wrapped_sink = pythoncom.WrapObject(sink, shell.IID_IFileOperationProgressSink)
            operation.DeleteItem(
                shell.SHCreateItemFromParsingName(str(record.path), None, shell.IID_IShellItem),
                wrapped_sink,
            )
            result = operation.PerformOperations()
            if result or operation.GetAnyOperationsAborted():
                error_message = "Windows cancelled or could not complete the recycle operation."
        except Exception as error:
            error_message = str(error)
        finally:
            pythoncom.CoUninitialize()
        if sink.recycled and not record.path.exists():
            return RecycleOutcome(
                record.file_id, record.path, "recycled", "Moved to Windows Recycle Bin."
            )
        if not record.path.exists():
            return RecycleOutcome(
                record.file_id,
                record.path,
                "indeterminate",
                "Source is absent but recycling could not be confirmed. "
                "Check the Recycle Bin and rescan.",
            )
        return RecycleOutcome(
            record.file_id,
            record.path,
            "failed",
            error_message or f"Windows did not confirm recycling (result {sink.delete_error}).",
        )
