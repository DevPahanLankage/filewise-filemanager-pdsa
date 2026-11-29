
from __future__ import annotations

import hashlib
from collections import defaultdict
from itertools import combinations

from filewise.contracts.models import (
    CatalogSnapshot,
    FileRecord,
    Issue,
    RelatedAnalysisResult,
    RelatedGroup,
    path_key,
)
from filewise.core.analysis.extraction import TextExtractionService
from filewise.core.analysis.image_hashing import ImageHashingService
from filewise.core.analysis.similarity import TextSimilarityService


class RelatedGroupService:
    """Find related text documents and visually similar images."""

    TEXT_THRESHOLD = 0.35
    IMAGE_THRESHOLD = 0.90

    def __init__(self) -> None:
        self.text_extractor = TextExtractionService()
        self.text_similarity = TextSimilarityService()
        self.image_hasher = ImageHashingService()

    def analyze(
        self,
        snapshot: CatalogSnapshot,
    ) -> RelatedAnalysisResult:
        issues: list[Issue] = []
        groups: list[RelatedGroup] = []

        text_records = [
            record
            for record in snapshot.records
            if record.comparison_allowed
            and record.extension
            in self.text_extractor.SUPPORTED_EXTENSIONS
        ]

        image_records = [
            record
            for record in snapshot.records
            if record.comparison_allowed
            and record.extension
            in self.image_hasher.SUPPORTED_EXTENSIONS
        ]

        text_contents: dict[str, str] = {}

        for record in text_records:
            try:
                text_contents[record.file_id] = (
                    self.text_extractor.extract(record)
                )
            except (OSError, ValueError) as error:
                issues.append(
                    Issue(record.path, "unreadable", str(error))
                )

        text_scores: dict[tuple[str, str], float] = {}

        for first, second in combinations(text_records, 2):
            if (
                first.file_id not in text_contents
                or second.file_id not in text_contents
            ):
                continue

            score = self.text_similarity.compare(
                text_contents[first.file_id],
                text_contents[second.file_id],
            )

            if score >= self.TEXT_THRESHOLD:
                text_scores[(first.file_id, second.file_id)] = score

        groups.extend(
            self._build_groups(
                text_records,
                text_scores,
                "text",
            )
        )

        image_hashes: dict[str, str] = {}

        for record in image_records:
            try:
                image_hashes[record.file_id] = (
                    self.image_hasher.hash_image(record)
                )
            except (OSError, ValueError) as error:
                issues.append(
                    Issue(record.path, "unreadable", str(error))
                )

        image_scores: dict[tuple[str, str], float] = {}

        for first, second in combinations(image_records, 2):
            if (
                first.file_id not in image_hashes
                or second.file_id not in image_hashes
            ):
                continue

            score = self.image_hasher.similarity(
                image_hashes[first.file_id],
                image_hashes[second.file_id],
            )

            if score >= self.IMAGE_THRESHOLD:
                image_scores[(first.file_id, second.file_id)] = score

        groups.extend(
            self._build_groups(
                image_records,
                image_scores,
                "image",
            )
        )

        groups.sort(
            key=lambda group: (
                group.similarity_type,
                -len(group.members),
                group.group_id,
            )
        )

        return RelatedAnalysisResult(
            snapshot.scan_id,
            snapshot.revision,
            tuple(groups),
            tuple(issues),
        )

    @staticmethod
    def _build_groups(
        records: list[FileRecord],
        scores: dict[tuple[str, str], float],
        similarity_type: str,
    ) -> list[RelatedGroup]:
        if not scores:
            return []

        parent = {
            record.file_id: record.file_id
            for record in records
        }

        def find(file_id: str) -> str:
            while parent[file_id] != file_id:
                parent[file_id] = parent[parent[file_id]]
                file_id = parent[file_id]
            return file_id

        def union(first: str, second: str) -> None:
            root_a = find(first)
            root_b = find(second)

            if root_a != root_b:
                parent[root_b] = root_a

        for first, second in scores:
            union(first, second)

        components: dict[str, list[FileRecord]] = defaultdict(list)

        for record in records:
            if record.file_id in parent:
                components[find(record.file_id)].append(record)

        groups: list[RelatedGroup] = []

        for members in components.values():
            if len(members) < 2:
                continue

            members.sort(
                key=lambda record: (
                    -record.modified_ns,
                    path_key(record.path),
                )
            )

            member_ids = sorted(
                record.file_id for record in members
            )

            group_scores = [
                scores[(first, second)]
                if (first, second) in scores
                else scores[(second, first)]
                for first, second in combinations(member_ids, 2)
                if (
                    (first, second) in scores
                    or (second, first) in scores
                )
            ]

            if not group_scores:
                continue

            average = sum(group_scores) / len(group_scores)

            group_hash = hashlib.sha256(
                "|".join(member_ids).encode("utf-8")
            ).hexdigest()[:16]

            groups.append(
                RelatedGroup(
                    group_id=f"{similarity_type}:{group_hash}",
                    similarity_type=similarity_type,
                    members=tuple(members),
                    average_similarity=average,
                )
            )

        return groups
