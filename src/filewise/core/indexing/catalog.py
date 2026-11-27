from __future__ import annotations

from filewise.contracts.models import CatalogSnapshot, FileQuery, FileRecord
from filewise.core.indexing.avl import AVLTree


class FileCatalog:
    """Single mutation boundary for file records and their timestamp index."""

    def __init__(self, scan_id: str) -> None:
        self.scan_id = scan_id
        self.revision = 0
        self.index: AVLTree[FileRecord] = AVLTree()
        self._records: dict[str, FileRecord] = {}

    def __len__(self) -> int:
        return len(self._records)

    def add(self, record: FileRecord) -> None:
        if record.scan_id != self.scan_id:
            raise ValueError("A file record belongs to a different scan.")
        previous = self._records.get(record.file_id)
        if previous:
            self.index.delete(previous.modified_ns, previous.file_id)
        self._records[record.file_id] = record
        self.index.insert(record.modified_ns, record.file_id, record)
        self.revision += 1

    def get(self, file_id: str) -> FileRecord:
        return self._records[file_id]

    def remove(self, file_id: str) -> bool:
        record = self._records.pop(file_id, None)
        if record is None:
            return False
        self.index.delete(record.modified_ns, file_id)
        self.revision += 1
        return True

    def query(self, query: FileQuery | None = None) -> tuple[FileRecord, ...]:
        query = query or FileQuery()
        # This is the real UI filtering path: date lookup uses our AVL tree first.
        candidates = self.index.range_query(query.modified_from_ns, query.modified_before_ns)
        return tuple(
            record
            for record in candidates
            if (not query.extensions or record.extension in query.extensions)
            and record.size_bytes >= query.min_size_bytes
            and (query.max_size_bytes is None or record.size_bytes <= query.max_size_bytes)
        )

    def snapshot(self, query: FileQuery | None = None) -> CatalogSnapshot:
        return CatalogSnapshot(self.scan_id, self.revision, self.query(query))
