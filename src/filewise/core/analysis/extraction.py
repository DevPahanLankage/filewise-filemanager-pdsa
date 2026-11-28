
from __future__ import annotations

import os
import stat
from io import BytesIO

from docx import Document
from pypdf import PdfReader

from filewise.contracts.models import FileRecord
from filewise.core.scanning.policy import is_link_or_reparse


class UnsupportedFileTypeError(ValueError):
    """Raised when a file format is not supported for text extraction."""


class FileChangedError(OSError):
    """Raised when a file changes during extraction."""


class TextExtractionService:
    """Extract text from TXT, PDF and DOCX files."""

    SUPPORTED_EXTENSIONS = frozenset({".txt", ".pdf", ".docx"})

    def extract(self, record: FileRecord) -> str:
        if record.extension not in self.SUPPORTED_EXTENSIONS:
            raise UnsupportedFileTypeError(
                f"Unsupported file type: {record.extension}"
            )

        if not record.comparison_allowed:
            raise UnsupportedFileTypeError("This file cannot be compared.")

        before = record.path.lstat()

        if is_link_or_reparse(record.path, before):
            raise FileChangedError("Links cannot be extracted.")

        self._check_state(record, before)

        with record.path.open("rb") as source:
            opened = os.fstat(source.fileno())
            self._check_state(record, opened)

            content = source.read()

            finished = os.fstat(source.fileno())
            self._check_state(record, finished)

        after = record.path.lstat()

        if is_link_or_reparse(record.path, after):
            raise FileChangedError("The file was replaced with a link.")

        self._check_state(record, after)

        if record.extension == ".txt":
            try:
                return content.decode("utf-8-sig")
            except UnicodeDecodeError as error:
                raise ValueError("The text file is not valid UTF-8.") from error

        if record.extension == ".pdf":
            try:
                reader = PdfReader(BytesIO(content))
                return "\n".join(page.extract_text() or "" for page in reader.pages)
            except Exception as error:
                raise ValueError("Could not extract text from PDF.") from error

        if record.extension == ".docx":
            try:
                document = Document(BytesIO(content))
                return "\n".join(
                    paragraph.text for paragraph in document.paragraphs
                )
            except Exception as error:
                raise ValueError("Could not extract text from DOCX.") from error

        raise UnsupportedFileTypeError(
            f"Unsupported file type: {record.extension}"
        )

    @staticmethod
    def _check_state(record: FileRecord, info: os.stat_result) -> None:
        state = (
            info.st_size,
            info.st_mtime_ns,
            info.st_dev,
            info.st_ino,
        )

        if state != record.state or not stat.S_ISREG(info.st_mode):
            raise FileChangedError(
                "File changed since scanning. Scan again before extracting it."
            )
