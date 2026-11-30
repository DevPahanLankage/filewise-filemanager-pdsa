"""Independent reference checks on generated fixtures, without recycling anything."""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from filewise.contracts.models import FileQuery, ScanOptions
from filewise.core.analysis.comparison import ComparisonService
from filewise.core.analysis.service import AnalysisService
from filewise.core.indexing.avl import AVLTree
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def audit() -> dict:
    started = perf_counter()
    operations = ranges = 0
    for seed in range(8):
        rng = random.Random(seed)
        tree = AVLTree[tuple[int, str]]()
        expected = {}
        for _ in range(2500):
            key, identity = rng.randrange(-300, 300), str(rng.randrange(8))
            if rng.random() < 0.6:
                value = (key, identity)
                tree.insert(key, identity, value)
                expected[key, identity] = value
            else:
                existed = (key, identity) in expected
                assert tree.delete(key, identity) == existed
                expected.pop((key, identity), None)
            operations += 1
            if operations % 25 == 0:
                tree.validate()
                lower, upper = sorted((rng.randrange(-350, 350), rng.randrange(-350, 350)))
                assert set(tree.range_query(lower, upper)) == {
                    value for (key, _), value in expected.items() if lower <= key < upper
                }
                ranges += 1
        for key, identity in list(expected):
            assert tree.delete(key, identity)
        tree.validate()
        assert tree.record_count == tree.node_count == 0

    scanner = ScanService(ScanPolicy(protected_roots=()))
    rng = random.Random(27182)
    with TemporaryDirectory(prefix="filewise-audit-") as temporary:
        root = Path(temporary)
        corpus = root / "corpus"
        corpus.mkdir()
        expected_exact = defaultdict(list)
        for number in range(1000):
            directory = corpus / f"folder-{number % 10}"
            directory.mkdir(exist_ok=True)
            extension = (".bin", ".mp4", ".data", ".lnk")[number % 4]
            content = f"Fixture content family {number % 83}; independent exact reference".encode()
            path = directory / f"sample-{number:04d}{extension}"
            path.write_bytes(content)
            if extension != ".lnk":
                expected_exact[content].append(path)
        # Equal names and Unicode locations must retain independent identities.
        for folder in ("Sinhala-සිංහල", "Other"):
            path = corpus / folder / "same-name.txt"
            path.parent.mkdir()
            path.write_text("A document in two different locations.", encoding="utf-8")
            expected_exact[path.read_bytes()].append(path)
        scan = scanner.scan(ScanOptions((corpus, corpus / "folder-0")))
        snapshot = scan.catalog.snapshot()
        assert len(snapshot.records) == 1002
        assert len({record.file_id for record in snapshot.records}) == 1002
        combined = AnalysisService().analyze(snapshot)
        actual = {frozenset(r.path for r in group.members) for group in combined.exact_groups}
        reference = {frozenset(paths) for paths in expected_exact.values() if len(paths) > 1}
        assert actual == reference
        for _ in range(100):
            low, high = sorted((rng.randrange(30, 100), rng.randrange(30, 100)))
            extensions = frozenset({rng.choice((".bin", ".data", ".mp4", ".txt"))})
            query = FileQuery(extensions=extensions, min_size_bytes=low, max_size_bytes=high)
            assert {r.file_id for r in scan.catalog.query(query)} == {
                r.file_id
                for r in snapshot.records
                if r.extension in extensions and low <= r.size_bytes <= high
            }
        for record in rng.sample(list(snapshot.records), 100):
            assert scan.catalog.remove(record.file_id)
        scan.catalog.index.validate()
        assert len(scan.catalog) == scan.catalog.index.record_count == 902

        malformed = root / "malformed"
        malformed.mkdir()
        for extension in (".pdf", ".docx", ".jpg", ".png", ".gif", ".webp", ".tiff"):
            (malformed / ("broken" + extension)).write_bytes(b"Invalid generated format fixture")
        (malformed / "bad-encoding.txt").write_bytes(b"\xff\xfe\x01")
        for name in ("valid-a.txt", "valid-b.txt"):
            (malformed / name).write_text("Readable surviving document.", encoding="utf-8")
        invalid_scan = scanner.scan(ScanOptions((malformed,)))
        invalid_result = AnalysisService().analyze(invalid_scan.catalog.snapshot())
        assert not invalid_result.related_complete
        assert len({issue.path for issue in invalid_result.issues}) == 8
        assert any(
            {record.name for record in group.members} == {"valid-a.txt", "valid-b.txt"}
            for group in invalid_result.exact_groups
        )

        diff_root = root / "differences"
        diff_root.mkdir()
        for _ in range(60):
            left_lines = [f"Line {rng.randrange(50)}\n" for _ in range(rng.randrange(1, 50))]
            right_lines = left_lines.copy()
            for _ in range(rng.randrange(1, 8)):
                position = rng.randrange(len(right_lines) + 1)
                right_lines[position:position] = [f"Edited {rng.randrange(100)}\n"]
            left_text, right_text = "".join(left_lines), "".join(right_lines)
            (diff_root / "left.txt").write_text(left_text, encoding="utf-8", newline="\n")
            (diff_root / "right.txt").write_text(right_text, encoding="utf-8", newline="\n")
            records = {r.name: r for r in scanner.scan(ScanOptions((diff_root,))).catalog.query()}
            result = ComparisonService().compare(records["left.txt"], records["right.txt"])
            assert result.complete
            assert (
                "".join(line for block in result.blocks for line in block.left_lines) == left_text
            )
            assert (
                "".join(line for block in result.blocks for line in block.right_lines) == right_text
            )

    return {
        "status": "passed",
        "avl_mixed_operations": operations,
        "avl_reference_ranges": ranges,
        "generated_scan_files": 1002,
        "catalog_reference_queries": 100,
        "catalog_removals": 100,
        "malformed_inputs_reported": 8,
        "directional_diff_reconstructions": 60,
        "elapsed_seconds": round(perf_counter() - started, 3),
        "scope": "Fresh temporary fixtures only; no recycle or user-file writes",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    evidence = audit()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))
