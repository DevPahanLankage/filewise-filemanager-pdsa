from __future__ import annotations

from io import BytesIO
from threading import Event

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from filewise.contracts.models import (
    AnalysisOptions,
    ExtractedText,
    FileRecord,
    Issue,
    OperationCancelled,
)
from filewise.core.analysis.content import (
    AnalysisInputError,
    FileChangedError,
    check_cancel,
    read_content,
    validate_record,
)

__all__ = ["FileChangedError", "TextExtractionService", "UnsupportedFileTypeError"]


class UnsupportedFileTypeError(AnalysisInputError):
    def __init__(self, message: str) -> None:
        super().__init__("unsupported", message)


class TextExtractionService:
    """UTF-8/BOM UTF-16 TXT, PDF text layers, DOCX body paragraphs and tables."""

    SUPPORTED_EXTENSIONS = frozenset({".txt", ".pdf", ".docx"})

    def extract(
        self,
        record: FileRecord,
        cancel: Event | None = None,
        options: AnalysisOptions | None = None,
    ) -> str:
        """Compatibility API; use extract_document to retain coverage warnings."""
        return self.extract_document(record, cancel, options).text

    def extract_document(
        self,
        record: FileRecord,
        cancel: Event | None = None,
        options: AnalysisOptions | None = None,
    ) -> ExtractedText:
        options = options or AnalysisOptions()
        check_cancel(cancel)
        if record.extension not in self.SUPPORTED_EXTENSIONS:
            raise UnsupportedFileTypeError(f"Unsupported file type: {record.extension}")
        content = read_content(record, cancel, options)
        issues: list[Issue] = []
        parts: list[str] = []
        length = 0

        def append(text: str) -> None:
            nonlocal length
            check_cancel(cancel)
            length += len(text) + bool(parts)
            if length > options.max_text_characters:
                raise AnalysisInputError(
                    "resource_limit", "Extracted text exceeds the configured limit."
                )
            parts.append(text)

        if record.extension == ".txt":
            encoding = "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            try:
                append(content.decode(encoding))
            except UnicodeDecodeError as error:
                raise AnalysisInputError(
                    "unsupported_encoding", "TXT requires UTF-8 or UTF-16 with a byte-order mark."
                ) from error
        elif record.extension == ".pdf":
            try:
                reader = PdfReader(BytesIO(content))
                if reader.is_encrypted:
                    raise AnalysisInputError("encrypted", "Encrypted PDFs are not text-compared.")
                empty_pages = 0
                for page in reader.pages:
                    check_cancel(cancel)
                    text = page.extract_text() or ""
                    empty_pages += not text.strip()
                    append(text)
                if empty_pages and empty_pages < len(reader.pages):
                    issues.append(
                        Issue(
                            record.path,
                            "partial_text",
                            f"{empty_pages} PDF page(s) have no extractable text. "
                            "OCR is not included.",
                        )
                    )
            except (AnalysisInputError, OperationCancelled):
                raise
            except Exception as error:
                raise AnalysisInputError("unreadable", "Could not extract PDF text.") from error
        else:
            try:
                document = Document(BytesIO(content))
            except Exception as error:
                raise AnalysisInputError("unreadable", "Could not open DOCX document.") from error
            seen_cells = set()

            def visit(container) -> None:
                for block in container.iter_inner_content():
                    check_cancel(cancel)
                    if isinstance(block, Paragraph):
                        append(block.text)
                    elif isinstance(block, Table):
                        for row in block.rows:
                            for cell in row.cells:
                                if cell._tc not in seen_cells:
                                    seen_cells.add(cell._tc)
                                    visit(cell)

            try:
                visit(document)
            except (AnalysisInputError, OperationCancelled):
                raise
            except Exception as error:
                raise AnalysisInputError(
                    "unreadable", "Could not traverse DOCX body content."
                ) from error
        check_cancel(cancel)
        validate_record(record)
        text = "\n".join(parts)
        if not any(character.isalnum() for character in text):
            issues.append(
                Issue(
                    record.path,
                    "no_comparable_text",
                    "No comparable text was extracted. "
                    "Another extraction method may be needed; no match is inferred.",
                )
            )
        return ExtractedText(record.file_id, text, tuple(issues))
