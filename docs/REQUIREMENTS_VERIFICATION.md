# Proposal verification

Source of truth: `FileWise_ PDSA Proposal.pdf`, all three pages. This matrix maps
the implemented initial scope; it does not add audio/video similarity, OCR, saved
history, accounts, or automatic deletion to the proposal.

| Proposal requirement | Implementation and verification |
| --- | --- |
| Windows desktop and multiple selected folders | PySide6 window; recursive scanner, overlap tests, native startup self-check |
| Name, location, extension, size, creation/modification dates | FileRecord and all/duplicate/related rows; metadata tests |
| Date/type/size filters; sorting | FileQuery and AVL range followed by metadata filters; scan/filter desktop and numeric-sort tests |
| Size then SHA-256 across readable types | ExactDuplicateService; renamed/cross-extension/equal-size nonduplicate/empty-file tests |
| TXT/PDF/DOCX content similarity | TextExtractionService and TF-IDF/cosine; body/table, actual text-bearing PDF, cross-format and Unicode tests |
| JPG/PNG perceptual comparison | ImageHashingService; resized, recompressed, oriented and unrelated-pattern fixtures |
| Exact and potentially related groups with scores | Exact/related trees and pair-evidence panel; chain-score and grouping tests |
| Newest-first recommendation; earlier files retained | Descending timestamps, newest/tied-newest labels, stable path tie order |
| Added/removed/changed document contents | ComparisonService and directional side-by-side UI; cross-format and complete workflow tests |
| Shortcuts excluded from content comparison | Metadata-only .lnk records; exact/similarity policy tests |
| Protected system/app directories avoided by default | ScanPolicy; protected roots, links/junctions, access-failure tests |
| Unsupported similarity formats still exact-checked | Combined AnalysisService keeps exact matching independent of extraction eligibility/limits |
| Multi-selection and estimated recoverable size | ID-based synchronized checkboxes, logical-size total, reviewed-plan deduplication tests |
| Review and confirmation before Windows recycling | Review dialog with fixed full paths and acknowledgment; default cancel, no move on scan or selection |
| No automatic or permanent deletion | RecycleService confirmation gate, single-use plans, Windows recycle-only operation and permanent-delete veto test |
| Recycling outcomes accurately update the app | Per-file receipts, stale/locked/partial/cancelled outcomes, catalog/AVL deletion, recomputed groups; rescan required after uncertain refresh |
| AVL primary structure keyed by modification time | Custom AVLTree with identical-key buckets, O(log u) structural operations and O(log u+k) range retrieval |
| Demonstrate insertion/search/deletion/rotations | Live explorer, isolated operation demo, randomized invariant tests, four rotations, deletion cases |

## Verification commands

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m filewise --self-check
.\.venv\Scripts\python.exe -m filewise --analysis-demo
.\.venv\Scripts\python.exe -m filewise --avl-demo
.\.venv\Scripts\python.exe scripts/audit_project.py --output artifacts/audit/extended-audit.json
```

The normal suite uses a test-only move adapter for recycling and never recycles
real user documents. The permanent-delete veto test mocks the Windows operation.
The independent audit script uses generated temporary fixtures only: mixed AVL
operations and range checks against a separate reference, 1,002-file discovery
and byte-verified duplicate groups, catalog queries/removals, malformed formats,
and reconstruction of both sides of document differences. It never recycles.
For a real native operation on one freshly created disposable fixture only:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_recycling.py --run-recycle
```

That opt-in test leaves its disposable sample in the Windows Recycle Bin. It does
not empty the bin. A symbolic-link test may skip when Windows denies link creation.
The packaged native path can also be checked explicitly with
`dist/FileWise/FileWise.exe --self-check-recycle`: this creates fresh samples and
recycles one of those samples through the actual GUI worker and native adapter.
It accepts no target path and never recycles existing user documents. The normal
`--self-check` remains non-destructive and also verifies PDF, DOCX, and PNG support.

Build and smoke-test the portable package:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
```

This runs tests, builds `dist/FileWise/FileWise.exe`, starts its non-destructive
`--self-check`, and creates `dist/FileWise-Windows.zip`. The self-check exercises
native GUI construction, data assets, scan/analysis/comparison, and recycling
dependency imports; it does not perform a recycle operation. GitHub Actions also
builds and uploads the portable archive after the normal checks.

## Practical bounds

Windows 10/11, in-memory scans, local fixed-drive recycling, supported extraction
coverage, and resource limits are described in USER_GUIDE.md and PHASE_2.md.
Similarity is a review heuristic, not semantic version history. The initial
thresholds are configurable and checked against representative fixtures rather
than claimed to be universally accurate. Testing cannot guarantee every third-party
document layout or filesystem behavior. Use the warnings and explicit review flow.

Windows behavior follows the documented [IFileOperation flags](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifileoperation-setoperationflags),
[pre-delete veto](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifileoperationprogresssink-predeleteitem),
and [post-delete confirmation](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifileoperationprogresssink-postdeleteitem).
