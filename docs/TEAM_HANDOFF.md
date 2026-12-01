# FileWise team handoff

## Current milestone

Phase 1 foundation and the first shared milestone are implemented: select folders,
scan metadata, index files in an AVL tree, identify exact copies, and display them.
Phase 2 backend analysis and Phase 3 review/comparison/recycling screens are
implemented. See [the API guide](PHASE_2.md), [user guide](USER_GUIDE.md), and
[proposal verification](REQUIREMENTS_VERIFICATION.md).
The code is local desktop Python/PySide6; no server, login, or database is required.
Confirm the language and submission rules against the full coursework brief.

## Ownership

| Owner | Module responsibility | Next action |
| --- | --- | --- |
| Pahan / Phase 1 | `contracts`, `core/scanning`, `core/indexing`, scanning UI and worker infrastructure | Run the demo, study AVL operations, verify the coursework rubric and scanning policies. |
| Binuka / Phase 2 | `core/analysis` | Backend complete with documented coverage and limits; maintain the analysis contracts and regression tests. |
| Nleesha / Phase 3 | Results/comparison UI, application coordination, recycling and distribution | Complete; maintain the portable build, workflow tests, and review/confirmation behavior. |

These are phase responsibilities, following the team's allocation. The initial
Phase 2 and Phase 3 changes were followed by shared integration and corrections
under Pahan's repository, with coding-assistant support. They should not be read
as claims of sole authorship of every line in each final module.

### Main integration, 1 December 2026

PR #6 includes Nileesha's additional recycling implementation (`c4c1411`),
comparison tests (`85a3e8f`), and CI fixes. It overlaps with the completed workflow
on `complete/full-tool`. Main now retains one reviewed native `RecycleService`
and worker/UI path, including its confirmation gate, permanent-delete veto,
receipts and refresh handling. The redundant Send2Trash adapter and competing
plan/service path were consolidated into that implementation.

The new comparison tests are retained with explicit fixture line endings; the
service still preserves original line endings. Additional plan, cancellation,
platform, linked-path and catalog-change regressions cover the consolidated API.
The merged suite passed 131 tests with one permission-dependent symlink skip,
including the opt-in disposable native recycle test. The earlier report's
113-pass result remains a dated record of its original audit, not this merge.

The exact-match baseline is already implemented. Teammate 2 should extend it rather
than create a second scanner or competing duplicate pipeline. The initial results
UI is likewise the starting point for Teammate 3.

## Shared contracts

`contracts/models.py` contains immutable dataclasses. Review changes with affected
teammates before merging.

- `FileRecord`: stable normalized-path UUID, scan ID, absolute path, byte size,
  modification/creation timestamps, OS ctime, device and inode identity. Windows
  path-stat and descriptor-stat ctime are compared only within their own APIs.
- `FileQuery`: inclusive modification lower bound, exclusive upper bound,
  normalized extensions, minimum/maximum byte sizes.
- `ScanOptions`: folder roots and recursion.
- `CatalogSnapshot`: scan ID, catalog revision, and record tuple.
- `ExactGroup`: size/hash group identity, SHA-256, members ordered newest first.
- `AnalysisResult`: source scan/revision, groups, warnings, hashed-file count.
- `Progress` and `Issue`: one reporting convention for background jobs.

Phase 2 adds `AnalysisOptions`, `SimilarityMatch`, `RelatedGroup`,
`RelatedAnalysisResult`, `ExtractedText`, `DiffBlock`, and `DocumentDiff`.
The extended `AnalysisResult` preserves its original fields and adds related
groups, options, and an explicit related-completeness flag. Pair evidence includes
below-threshold pairs inside a connected group, the method version, and threshold.

## Existing service APIs

| Interface | Input | Output |
| --- | --- | --- |
| `ScanService.scan` | `ScanOptions`, optional cancellation event and progress callback | `ScanResult`: complete catalog, issues, excluded-entry count |
| `FileCatalog.query` | `FileQuery` | Tuple of matching records; AVL range first, metadata filters second |
| `FileCatalog.snapshot` | Optional `FileQuery` | Versioned immutable snapshot |
| `FileCatalog.add` | Record belonging to the scan | Insert or refresh record and timestamp index |
| `FileCatalog.remove` | File ID | Boolean; removes record and updates/rebalances AVL |
| `ExactDuplicateService.analyze` | Snapshot, optional cancellation and progress | `AnalysisResult` |
| `AnalysisService.analyze` | Snapshot, optional cancellation and progress | Combined exact and related `AnalysisResult` |
| `ComparisonService.compare` | Left/right `FileRecord`, optional cancellation and progress | Directional `DocumentDiff`, coverage issues, completion flag |

The catalog is owned by one job at a time. The GUI only receives it after that job
finishes. Future concurrent mutation needs explicit synchronization/snapshots.
Treat exposed AVL nodes as read-only outside the indexing module.

## AVL explanation for the coursework

Each distinct full modification timestamp is one node; equal keys hold a dictionary
of records by file ID. Heights and balance factors are maintained on insert/delete.
LL/RR cases use one rotation; LR/RL use two. Removing one record preserves its
timestamp node until the bucket becomes empty. Deleting a two-child node moves the
successor's complete bucket before rebalancing.

For `u` timestamp nodes, search and structural insertion/deletion cost O(log u).
Returning `k` file records from a date range costs O(log u + k). Dictionary bucket
updates are expected O(1). Validation is a separate O(n) diagnostic, not part of
normal per-record insertion. Demonstrate this with the AVL explorer and:

```powershell
.\.venv\Scripts\python.exe -m filewise --avl-demo
```

## Similarity handoff

Coverage, encodings, method versions, thresholds, grouping semantics, and bounded
resource policies are documented in [PHASE_2.md](PHASE_2.md). The worker already
runs combined analysis. The UI displays issues, incomplete-result flags,
pair-level evidence, and timestamp ties. Never present a related group as proof
that every pair exceeds the threshold or as an exact-content match. Audio/video
similarity remains future scope; exact matching already handles their bytes.

## Recycling handoff

`RecycleService.prepare` issues a fixed, deduplicated `RecyclePlan` from catalog
IDs. The review dialog requires acknowledgment and confirmation. `execute` is
single-use and requires `confirmed=True`. It revalidates each file, uses the
Windows recycle-only adapter, and returns per-file `RecycleOutcome` records.
`RecycleJob` removes only confirmed successes through the catalog/AVL service,
recomputes the applied query's groups, and preserves receipts if refresh is
cancelled or fails. Indeterminate outcomes require rescanning. The Windows adapter
refuses protected/linked/non-fixed-drive paths and denies writers while moving a
file. No permanent-delete fallback or bin-emptying operation exists.

## Working together

1. Pull `main` before starting a feature.
2. Create a short feature branch, such as `phase2/text-extraction`.
3. Extend the existing contracts and modules; keep algorithms independent of Qt.
4. Add meaningful tests for the feature and run the existing checks.
5. Review shared-model and integration changes with the affected owner.
6. Merge small working increments and keep `main` runnable.

## Acceptance gates

- Gate 1 (implemented): demo gives 6 files / 2 exact groups; AVL date filtering,
  buckets, search, deletion, and balancing are testable.
- Gate 2: supported documents/images produce calibrated similarity results;
  unsupported formats still receive exact checks; comparison limitations are visible.
- Gate 3: readable document differences and newest-first related groups are integrated.
- Gate 4: selected files move to the Recycle Bin only after review and confirmation;
  cancellation, stale files, unsupported locations, and partial failure are tested.
- Gate 5: verify the full PDF requirements and run the packaged build on the
  agreed Windows demonstration machine.
