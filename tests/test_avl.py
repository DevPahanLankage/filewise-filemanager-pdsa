import random

import pytest

from filewise.core.indexing.avl import AVLTree
from filewise.core.indexing.demo import operation_demo


@pytest.mark.parametrize(
    ("keys", "left_rotations", "right_rotations"),
    [([30, 20, 10], 0, 1), ([10, 20, 30], 1, 0), ([30, 10, 20], 1, 1), ([10, 30, 20], 1, 1)],
)
def test_four_rotation_cases(keys, left_rotations, right_rotations):
    tree = AVLTree[int]()
    for key in keys:
        tree.insert(key, str(key), key)
        tree.validate()
    assert tree.root.key == 20
    assert tree.left_rotations == left_rotations
    assert tree.right_rotations == right_rotations
    assert tree.range_query() == (10, 20, 30)


def test_timestamp_bucket_preserves_other_files_and_replaces_same_id():
    tree = AVLTree[str]()
    tree.insert(10, "a", "first")
    tree.insert(10, "b", "second")
    tree.insert(10, "a", "updated")
    assert tree.search(10) == ("updated", "second")
    assert tree.node_count == 1
    assert tree.record_count == 2
    assert tree.delete(10, "a")
    assert tree.search(10) == ("second",)
    assert not tree.delete(10, "missing")
    assert tree.delete(10, "b")
    tree.validate()
    assert tree.root is None


def test_range_boundaries_and_unbounded_queries():
    tree = AVLTree[int]()
    for key in (20, 10, 30, 25, 40):
        tree.insert(key, str(key), key)
    assert tree.range_query(20, 30) == (20, 25)
    assert tree.range_query(None, 20) == (10,)
    assert tree.range_query(30) == (30, 40)
    assert tree.range_query(20, 20) == ()
    assert tree.search(99) == ()


@pytest.mark.parametrize("seed", [12, 83, 204])
def test_random_insert_delete_and_ranges_against_independent_reference(seed):
    rng = random.Random(seed)
    tree = AVLTree[tuple[int, str]]()
    expected: dict[int, dict[str, tuple[int, str]]] = {}
    for step in range(1200):
        key = rng.randrange(80)
        identity = str(rng.randrange(8))
        if rng.random() < 0.6:
            value = (step, identity)
            tree.insert(key, identity, value)
            expected.setdefault(key, {})[identity] = value
        else:
            existed = key in expected and identity in expected[key]
            assert tree.delete(key, identity) == existed
            if existed:
                del expected[key][identity]
                if not expected[key]:
                    del expected[key]
        tree.validate()
        start, stop = sorted((rng.randrange(90), rng.randrange(90)))
        reference = tuple(
            value
            for key in sorted(expected)
            if start <= key < stop
            for value in expected[key].values()
        )
        assert tree.range_query(start, stop) == reference
    for key in list(expected):
        for identity in list(expected[key]):
            assert tree.delete(key, identity)
            tree.validate()
    assert tree.range_query() == ()


def test_deletion_rebalances_and_keeps_successor_bucket():
    tree = AVLTree[str]()
    for key in (20, 10, 30, 25, 40, 5, 15):
        tree.insert(key, str(key), str(key))
    tree.insert(25, "extra", "also-25")
    assert tree.delete(20, "20")
    tree.validate()
    assert tree.search(25) == ("25", "also-25")
    for key in (40, 30, 5, 10, 15):
        tree.delete(key, str(key))
        tree.validate()
    assert tree.record_count == 2


def test_operation_demo_explains_required_operations():
    result = operation_demo()
    for text in ("LL:", "RR:", "LR:", "RL:", "Search", "Range", "Delete", "checks passed"):
        assert text in result
