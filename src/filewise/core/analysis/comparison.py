from __future__ import annotations

from collections.abc import Callable
from difflib import SequenceMatcher
from threading import Event

from filewise.contracts.models import (
    AnalysisOptions,
    DiffBlock,
    DocumentDiff,
    FileRecord,
    Issue,
    Progress,
)
from filewise.core.analysis.content import check_cancel, issue_for, validate_record
from filewise.core.analysis.extraction import TextExtractionService


class ComparisonService:
    """Directional, line-based extracted-text differences; never modify source files."""

    def __init__(self, options: AnalysisOptions | None = None) -> None:
        self.options = options or AnalysisOptions()
        self.extractor = TextExtractionService()

    def compare(
        self,
        left: FileRecord,
        right: FileRecord,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> DocumentDiff:
        report = progress or (lambda update: None)
        check_cancel(cancel)
        texts: list[str] = []
        issues: list[Issue] = []
        report(Progress("Extracting documents", 0, 2))
        for position, record in enumerate((left, right), 1):
            check_cancel(cancel)
            try:
                result = self.extractor.extract_document(record, cancel, self.options)
                texts.append(result.text.replace("\r\n", "\n").replace("\r", "\n"))
                issues.extend(result.issues)
            except (OSError, ValueError) as error:
                issues.append(issue_for(record, error))
                return DocumentDiff(left.file_id, right.file_id, (), tuple(issues), False)
            report(Progress("Extracting documents", position, 2, record.name))
        if any(issue.code == "no_comparable_text" for issue in issues):
            return DocumentDiff(left.file_id, right.file_id, (), tuple(issues), False)
        lines = [text.splitlines(keepends=True) for text in texts]
        if any(len(side) > self.options.max_diff_lines for side in lines):
            issues.append(
                Issue(left.path, "resource_limit", "Document difference line limit exceeded.")
            )
            return DocumentDiff(left.file_id, right.file_id, (), tuple(issues), False)
        report(Progress("Comparing document lines", 0, 1))
        check_cancel(cancel)
        blocks: list[DiffBlock] = []
        kinds = {"equal": "equal", "insert": "added", "delete": "removed", "replace": "changed"}
        for tag, a, b, c, d in SequenceMatcher(None, *lines, autojunk=False).get_opcodes():
            check_cancel(cancel)
            blocks.append(DiffBlock(kinds[tag], a, c, tuple(lines[0][a:b]), tuple(lines[1][c:d])))
        for record in (left, right):
            try:
                validate_record(record)
            except OSError as error:
                issues.append(issue_for(record, error))
                return DocumentDiff(left.file_id, right.file_id, (), tuple(issues), False)
        report(Progress("Comparing document lines", 1, 1))
        check_cancel(cancel)
        return DocumentDiff(left.file_id, right.file_id, tuple(blocks), tuple(issues), not issues)
