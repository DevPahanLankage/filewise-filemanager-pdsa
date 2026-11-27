from filewise.core.indexing.avl import AVLTree


def operation_demo() -> str:
    lines = ["AVL OPERATION DEMONSTRATION", "", "Keys below represent modification timestamps."]
    for name, keys in (
        ("LL", (30, 20, 10)),
        ("RR", (10, 20, 30)),
        ("LR", (30, 10, 20)),
        ("RL", (10, 30, 20)),
    ):
        tree: AVLTree[int] = AVLTree()
        for key in keys:
            tree.insert(key, str(key), key)
        tree.validate()
        lines.append(
            f"{name}: insert {keys} -> root {tree.root.key}, "
            f"left rotations {tree.left_rotations}, right rotations {tree.right_rotations}"
        )

    tree = AVLTree[int]()
    for key in (20, 10, 30, 25, 40):
        tree.insert(key, str(key), key)
    tree.insert(20, "second-file", 200)
    lines.extend(
        [
            "",
            f"Search key 20 (two files share the key): {tree.search(20)}",
            f"Range [20, 31): {tree.range_query(20, 31)}",
        ]
    )
    tree.delete(20, "20")
    lines.append(f"Delete one file at key 20; bucket remains: {tree.search(20)}")
    tree.delete(20, "second-file")
    tree.validate()
    lines.extend(
        [
            f"Delete the last file at key 20; remove and rebalance node: {tree.range_query()}",
            "All BST, height, bucket-count, and AVL balance checks passed.",
            "",
            "For u timestamp nodes and k returned files:",
            "Search / structural update: O(log u). Date range: O(log u + k).",
            "This demo uses a separate tree and never changes scanned files.",
        ]
    )
    return "\n".join(lines)
