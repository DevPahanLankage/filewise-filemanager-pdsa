"""AVL tree keyed by modification timestamp, with a file-ID bucket per key.

For u timestamp nodes, search and structural updates are O(log u). Returning k
file records from a range takes O(log u + k). Bucket access uses a Python dict.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class AVLNode[T]:
    key: int
    records: dict[str, T] = field(default_factory=dict)
    left: AVLNode[T] | None = None
    right: AVLNode[T] | None = None
    height: int = 1

    @property
    def balance(self) -> int:
        return _height(self.left) - _height(self.right)


def _height(node: AVLNode | None) -> int:
    return node.height if node else 0


class AVLTree[T]:
    def __init__(self) -> None:
        self.root: AVLNode[T] | None = None
        self.record_count = 0
        self.node_count = 0
        self.left_rotations = 0
        self.right_rotations = 0

    @property
    def height(self) -> int:
        return _height(self.root)

    def search(self, key: int) -> tuple[T, ...]:
        node = self._find(key)
        return tuple(node.records.values()) if node else ()

    def _find(self, key: int) -> AVLNode[T] | None:
        node = self.root
        while node:
            if key == node.key:
                return node
            node = node.left if key < node.key else node.right
        return None

    def insert(self, key: int, record_id: str, record: T) -> None:
        existing = self._find(key)
        if existing:
            if record_id not in existing.records:
                self.record_count += 1
            existing.records[record_id] = record
            return
        self.root = self._insert(self.root, key, record_id, record)
        self.node_count += 1
        self.record_count += 1

    def _insert(self, node: AVLNode[T] | None, key: int, record_id: str, record: T) -> AVLNode[T]:
        if node is None:
            return AVLNode(key, {record_id: record})
        if key < node.key:
            node.left = self._insert(node.left, key, record_id, record)
        else:
            node.right = self._insert(node.right, key, record_id, record)
        return self._rebalance(node)

    def delete(self, key: int, record_id: str) -> bool:
        node = self._find(key)
        if node is None or record_id not in node.records:
            return False
        del node.records[record_id]
        self.record_count -= 1
        if not node.records:
            self.root = self._delete_node(self.root, key)
            self.node_count -= 1
        return True

    def _delete_node(self, node: AVLNode[T] | None, key: int) -> AVLNode[T] | None:
        if node is None:
            return None
        if key < node.key:
            node.left = self._delete_node(node.left, key)
        elif key > node.key:
            node.right = self._delete_node(node.right, key)
        else:
            if node.left is None:
                return node.right
            if node.right is None:
                return node.left
            successor = node.right
            while successor.left:
                successor = successor.left
            node.key = successor.key
            node.records = successor.records
            node.right = self._delete_node(node.right, successor.key)
        return self._rebalance(node)

    def range_query(self, start: int | None = None, stop: int | None = None) -> tuple[T, ...]:
        """Return start <= key < stop; None means unbounded."""
        found: list[T] = []

        def visit(node: AVLNode[T] | None) -> None:
            if node is None:
                return
            if start is None or node.key > start:
                visit(node.left)
            if (start is None or node.key >= start) and (stop is None or node.key < stop):
                found.extend(node.records.values())
            if stop is None or node.key < stop:
                visit(node.right)

        visit(self.root)
        return tuple(found)

    def _rebalance(self, node: AVLNode[T]) -> AVLNode[T]:
        node.height = 1 + max(_height(node.left), _height(node.right))
        if node.balance > 1:
            if node.left and node.left.balance < 0:
                node.left = self._rotate_left(node.left)
            return self._rotate_right(node)
        if node.balance < -1:
            if node.right and node.right.balance > 0:
                node.right = self._rotate_right(node.right)
            return self._rotate_left(node)
        return node

    def _rotate_left(self, node: AVLNode[T]) -> AVLNode[T]:
        pivot = node.right
        assert pivot is not None
        node.right = pivot.left
        pivot.left = node
        node.height = 1 + max(_height(node.left), _height(node.right))
        pivot.height = 1 + max(_height(pivot.left), _height(pivot.right))
        self.left_rotations += 1
        return pivot

    def _rotate_right(self, node: AVLNode[T]) -> AVLNode[T]:
        pivot = node.left
        assert pivot is not None
        node.left = pivot.right
        pivot.right = node
        node.height = 1 + max(_height(node.left), _height(node.right))
        pivot.height = 1 + max(_height(pivot.left), _height(pivot.right))
        self.right_rotations += 1
        return pivot

    def validate(self) -> None:
        """Check structure for tests/demonstrations; intentionally O(n)."""
        nodes = records = 0

        def visit(node: AVLNode[T] | None, low: int | None, high: int | None) -> int:
            nonlocal nodes, records
            if node is None:
                return 0
            assert low is None or low < node.key, "BST lower bound violated"
            assert high is None or node.key < high, "BST upper bound violated"
            assert node.records, "Empty timestamp bucket"
            left = visit(node.left, low, node.key)
            right = visit(node.right, node.key, high)
            assert abs(left - right) <= 1, "AVL balance violated"
            assert node.height == 1 + max(left, right), "Incorrect node height"
            nodes += 1
            records += len(node.records)
            return node.height

        visit(self.root, None, None)
        assert nodes == self.node_count
        assert records == self.record_count
