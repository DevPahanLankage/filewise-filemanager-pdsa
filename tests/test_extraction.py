
from pathlib import Path

import pytest
from docx import Document
from pypdf import PdfWriter

from filewise.contracts.models import ScanOptions
from filewise.core.analysis.extraction import (
    TextExtractionService,
    UnsupportedFileTypeError,
)
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def scan(root: Path):
    return ScanService(ScanPolicy(protected_roots=())).scan(
        ScanOptions((root,))
    ).catalog


def test_extracts_utf8_text_file(tmp_path):
    content = "FileWise text extraction test. Python programming."
    file_path = tmp_path / "sample.txt"
    file_path.write_text(content, encoding="utf-8")

    record = scan(tmp_path).snapshot().records[0]
    result = TextExtractionService().extract(record)

    assert result == content


def test_unsupported_file_type_is_rejected(tmp_path):
    file_path = tmp_path / "sample.bin"
    file_path.write_bytes(b"binary content")

    record = scan(tmp_path).snapshot().records[0]

    with pytest.raises(UnsupportedFileTypeError):
        TextExtractionService().extract(record)


def test_extracts_docx_text(tmp_path):
    file_path = tmp_path / "sample.docx"
    document = Document()
    document.add_paragraph("FileWise document extraction.")
    document.add_paragraph("Phase 2 development.")
    document.save(file_path)

    record = scan(tmp_path).snapshot().records[0]
    result = TextExtractionService().extract(record)

    assert "FileWise document extraction." in result
    assert "Phase 2 development." in result


def test_extracts_pdf_file(tmp_path):
    file_path = tmp_path / "sample.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)

    with file_path.open("wb") as output:
        writer.write(output)

    record = scan(tmp_path).snapshot().records[0]
    result = TextExtractionService().extract(record)

    assert isinstance(result, str)
    assert result == ""
