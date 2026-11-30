from collections.abc import Callable
from threading import Event

from filewise.contracts.models import (
    AnalysisOptions,
    AnalysisResult,
    CatalogSnapshot,
    ExactGroup,
    Progress,
)
from filewise.core.analysis.content import check_cancel, issue_for, validate_record
from filewise.core.analysis.exact import ExactDuplicateService
from filewise.core.analysis.related import RelatedGroupService


class AnalysisService:
    """One Phase 3 entry point for exact and related content analysis."""

    def __init__(self, options: AnalysisOptions | None = None) -> None:
        self.options = options or AnalysisOptions()

    def analyze(
        self,
        snapshot: CatalogSnapshot,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> AnalysisResult:
        exact = ExactDuplicateService().analyze(snapshot, cancel, progress)
        related = RelatedGroupService(self.options).analyze(snapshot, cancel, progress)
        issues = list(exact.issues + related.issues)
        exact_groups: list[ExactGroup] = []
        # Exact results were computed before related extraction. Revalidate them
        # before publishing the combined snapshot as well.
        for group in exact.exact_groups:
            members = []
            for record in group.members:
                check_cancel(cancel)
                try:
                    validate_record(record)
                    members.append(record)
                except OSError as error:
                    issues.append(issue_for(record, error))
            if len(members) > 1:
                exact_groups.append(ExactGroup(group.group_id, group.sha256, tuple(members)))
        check_cancel(cancel)
        return AnalysisResult(
            snapshot.scan_id,
            snapshot.revision,
            tuple(exact_groups),
            tuple(dict.fromkeys(issues)),
            exact.files_hashed,
            related.related_groups,
            related.complete,
            self.options,
        )
