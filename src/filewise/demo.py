from __future__ import annotations

import os
import tempfile
from pathlib import Path
from time import time_ns


def create_demo_folder(base: Path | None = None) -> Path:
    """Create a fresh, isolated example. Never overwrite existing user files."""
    base = base or Path.home() / "FileWise Samples"
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="demo-", dir=base))
    notes = "FileWise project notes\nScan folders, compare content, review every decision.\n"
    checklist = "Select folders\nReview duplicates\nKeep the useful copies\n"
    files = {
        "Downloads/project-notes.txt": notes,
        "Backups/project-notes-copy.txt": notes,
        "Downloads/checklist.txt": checklist,
        "Backups/checklist-copy.md": checklist,
        "Documents/project-notes-v2.txt": notes + "Next: add document similarity.\n",
        "Documents/reading-list.txt": "AVL trees\nSHA-256 hashing\nQt desktop interfaces\n",
    }
    now = time_ns()
    for position, (relative, content) in enumerate(files.items()):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        modified = now - (len(files) - position) * 86_400_000_000_000
        os.utime(path, ns=(modified, modified))
    return root


def run_analysis_demo() -> int:
    """Exercise the real Phase 2 APIs on newly generated disposable examples."""
    from filewise.contracts.models import ScanOptions
    from filewise.core.analysis.comparison import ComparisonService
    from filewise.core.analysis.service import AnalysisService
    from filewise.core.scanning.scanner import ScanService

    root = create_demo_folder()
    snapshot = ScanService().scan(ScanOptions((root,))).catalog.snapshot()
    result = AnalysisService().analyze(snapshot)
    print(f"Demo folder: {root}")
    print(
        f"Files: {len(snapshot.records)} | Exact groups: {len(result.exact_groups)} "
        f"| Related groups: {len(result.related_groups)}"
    )
    for group in result.related_groups:
        print(f"\n{group.similarity_type}: " + ", ".join(record.name for record in group.members))
        print(
            f"Average over all pairs: {group.average_similarity:.1%}; "
            f"indirect relationships: {group.has_indirect_matches}"
        )
    records = {record.name: record for record in snapshot.records}
    diff = ComparisonService().compare(
        records["project-notes.txt"], records["project-notes-v2.txt"]
    )
    print("\nDocument changes (original -> v2):")
    for block in diff.blocks:
        if block.kind != "equal":
            print(f"  {block.kind}: {''.join(block.right_lines or block.left_lines).strip()}")
    print(f"\nWarnings: {len(result.issues) + len(diff.issues)}")
    return 0 if result.related_complete and diff.complete else 1
