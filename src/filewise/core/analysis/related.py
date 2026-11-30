from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import combinations
from threading import Event
from time import monotonic
from typing import cast

from filewise.contracts.models import (
    AnalysisOptions,
    CatalogSnapshot,
    FileRecord,
    Issue,
    Progress,
    RelatedAnalysisResult,
    RelatedGroup,
    SimilarityMatch,
    path_key,
)
from filewise.core.analysis.content import (
    AnalysisInputError,
    check_cancel,
    issue_for,
    validate_record,
)
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.analysis.image_hashing import ImageHashingService
from filewise.core.analysis.similarity import TextSimilarityService


class RelatedGroupService:
    """Content-based connected groups, retaining all intra-group pair evidence."""

    TEXT_THRESHOLD = 0.35
    IMAGE_THRESHOLD = 0.90

    def __init__(self, options: AnalysisOptions | None = None) -> None:
        self.options = options or AnalysisOptions()
        self.text_extractor = TextExtractionService()
        self.text_similarity = TextSimilarityService()
        self.image_hasher = ImageHashingService()

    def analyze(
        self,
        snapshot: CatalogSnapshot,
        cancel: Event | None = None,
        progress: Callable[[Progress], None] | None = None,
    ) -> RelatedAnalysisResult:
        report = progress or (lambda update: None)
        check_cancel(cancel)
        issues: list[Issue] = []
        complete = True
        records_by_type: dict[str, list[FileRecord]] = {"text": [], "image": []}
        values: dict[str, dict[str, str | Counter[str]]] = {"text": {}, "image": {}}
        for record in snapshot.records:
            if record.comparison_allowed:
                if record.extension in self.text_extractor.SUPPORTED_EXTENSIONS:
                    records_by_type["text"].append(record)
                elif record.extension in self.image_hasher.SUPPORTED_EXTENSIONS:
                    records_by_type["image"].append(record)
        total = sum(len(records) for records in records_by_type.values())
        report(Progress("Extracting content", 0, total))
        processed = 0
        total_text_characters = 0
        last_report = 0.0
        for kind, records in records_by_type.items():
            for record in records:
                check_cancel(cancel)
                try:
                    if kind == "text":
                        extracted = self.text_extractor.extract_document(
                            record, cancel, self.options
                        )
                        issues.extend(extracted.issues)
                        if extracted.issues:
                            complete = False
                        if not any(
                            issue.code == "no_comparable_text" for issue in extracted.issues
                        ):
                            if (
                                total_text_characters + len(extracted.text)
                                > self.options.max_total_text_characters
                            ):
                                raise AnalysisInputError(
                                    "resource_limit",
                                    "Total extracted-text budget exceeded. "
                                    "Narrow the scan filters.",
                                )
                            total_text_characters += len(extracted.text)
                            values[kind][record.file_id] = self.text_similarity.prepare(
                                extracted.text
                            )
                    else:
                        values[kind][record.file_id] = self.image_hasher.hash_image(
                            record, cancel, self.options
                        )
                except (OSError, ValueError) as error:
                    issues.append(issue_for(record, error))
                    complete = False
                processed += 1
                if processed == total or monotonic() - last_report >= 0.1:
                    report(Progress("Extracting content", processed, total, record.name))
                    last_report = monotonic()

        all_scores: dict[str, dict[tuple[str, str], float]] = {"text": {}, "image": {}}
        remaining = self.options.max_pair_comparisons
        for kind, records in records_by_type.items():
            eligible = [record for record in records if record.file_id in values[kind]]
            pair_count = len(eligible) * (len(eligible) - 1) // 2
            if pair_count > remaining:
                issues.append(
                    Issue(
                        eligible[0].path.parent,
                        "comparison_limit",
                        f"Skipped {kind} similarity: {pair_count:,} pairs exceed the remaining "
                        f"comparison budget of {remaining:,}. Narrow the scan filters.",
                    )
                )
                complete = False
                continue
            remaining -= pair_count
            report(Progress(f"Comparing {kind}", 0, pair_count))
            last_report = 0.0
            for position, (first, second) in enumerate(combinations(eligible, 2), 1):
                check_cancel(cancel)
                left, right = values[kind][first.file_id], values[kind][second.file_id]
                score = (
                    self.text_similarity.compare_prepared(
                        cast(Counter[str], left), cast(Counter[str], right)
                    )
                    if kind == "text"
                    else self.image_hasher.similarity(cast(str, left), cast(str, right))
                )
                all_scores[kind][first.file_id, second.file_id] = score
                if position == pair_count or monotonic() - last_report >= 0.1:
                    report(Progress(f"Comparing {kind}", position, pair_count))
                    last_report = monotonic()

        # A file may change while later documents or image hashes are processed.
        # Drop it and every incident edge before constructing any groups.
        for kind, records in records_by_type.items():
            for record in records:
                check_cancel(cancel)
                if record.file_id not in values[kind]:
                    continue
                try:
                    validate_record(record)
                except OSError as error:
                    issues.append(issue_for(record, error))
                    complete = False
                    del values[kind][record.file_id]

        groups: list[RelatedGroup] = []
        for kind, records in records_by_type.items():
            stable = [record for record in records if record.file_id in values[kind]]
            scores = {
                pair: score
                for pair, score in all_scores[kind].items()
                if all(file_id in values[kind] for file_id in pair)
            }
            threshold = (
                self.options.text_threshold if kind == "text" else self.options.image_threshold
            )
            groups.extend(self._build_groups(stable, scores, kind, threshold, cancel))
        groups.sort(key=lambda group: (group.similarity_type, -len(group.members), group.group_id))
        check_cancel(cancel)
        return RelatedAnalysisResult(
            snapshot.scan_id,
            snapshot.revision,
            tuple(groups),
            tuple(issues),
            self.options,
            complete,
        )

    @staticmethod
    def _build_groups(
        records: list[FileRecord],
        scores: dict[tuple[str, str], float],
        similarity_type: str,
        threshold: float | None = None,
        cancel: Event | None = None,
    ) -> list[RelatedGroup]:
        threshold = (
            threshold
            if threshold is not None
            else (
                RelatedGroupService.TEXT_THRESHOLD
                if similarity_type == "text"
                else RelatedGroupService.IMAGE_THRESHOLD
            )
        )
        parent = {record.file_id: record.file_id for record in records}

        def find(file_id: str) -> str:
            while parent[file_id] != file_id:
                parent[file_id] = parent[parent[file_id]]
                file_id = parent[file_id]
            return file_id

        for (first, second), score in scores.items():
            check_cancel(cancel)
            if score >= threshold:
                parent[find(second)] = find(first)
        components: dict[str, list[FileRecord]] = defaultdict(list)
        for record in records:
            components[find(record.file_id)].append(record)
        groups: list[RelatedGroup] = []
        method = "tfidf-cosine-pair-v1" if similarity_type == "text" else "phash64-dct-v1"
        for members in components.values():
            check_cancel(cancel)
            if len(members) < 2:
                continue
            members.sort(key=lambda record: (-record.modified_ns, path_key(record.path)))
            member_ids = sorted(record.file_id for record in members)
            matches: list[SimilarityMatch] = []
            for first, second in combinations(member_ids, 2):
                check_cancel(cancel)
                key = (first, second) if (first, second) in scores else (second, first)
                if key in scores:
                    matches.append(SimilarityMatch(first, second, scores[key], method, threshold))
            group_hash = hashlib.sha256("|".join(member_ids).encode("utf-8")).hexdigest()[:16]
            groups.append(
                RelatedGroup(
                    f"{similarity_type}:{group_hash}",
                    similarity_type,
                    tuple(members),
                    sum(match.score for match in matches) / len(matches),
                    tuple(matches),
                )
            )
        return groups
