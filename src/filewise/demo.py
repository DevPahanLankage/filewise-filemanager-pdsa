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
