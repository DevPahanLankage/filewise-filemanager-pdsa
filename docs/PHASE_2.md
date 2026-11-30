# Phase 2 backend handoff

## Entry points

```python
from threading import Event
from filewise.contracts.models import AnalysisOptions
from filewise.core.analysis.service import AnalysisService
from filewise.core.analysis.comparison import ComparisonService

options = AnalysisOptions(text_threshold=0.35, image_threshold=0.90)
cancel = Event()
snapshot = catalog.snapshot(query)  # Existing Phase 1 catalog and FileQuery.
result = AnalysisService(options).analyze(snapshot, cancel, progress_callback)
diff = ComparisonService(options).compare(left_record, right_record, cancel, progress_callback)
```

These are local service calls. `application/workers.py` already invokes the
combined service outside the GUI thread. Phase 3 reads
`job_result.analysis.related_groups`, `.issues`, `.related_complete`, and
`.analysis_options`. `scan_id` and `catalog_revision` identify the source snapshot.
Fetch both comparison records from the current catalog; do not construct them
from file names. Run comparison in a worker as well. Set the cancellation event
to stop; cancellation raises `OperationCancelled` and discards partial results.

## Implemented behavior

- Exact detection retains size/SHA-256 matching across readable formats and
  extensions, including files not supported for similarity.
- TXT uses UTF-8 (optional BOM) or BOM-marked UTF-16. Other encodings produce
  `unsupported_encoding`; no silent lossy decoding is used.
- PDF uses the existing text layer. Encrypted files produce `encrypted`.
  Pages without text produce `partial_text` or `no_comparable_text`. OCR is outside
  this proposal's initial scope. See [pypdf extraction documentation](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).
- DOCX covers body paragraphs and table cells, including nested tables, in body
  order. Repeated references to merged cells are emitted once. Headers, footers,
  text boxes, embedded objects, and tracked revisions are outside this extractor's
  coverage. Formatting changes are not compared. Body traversal uses
  [python-docx document APIs](https://python-docx.readthedocs.io/en/latest/api/document.html).
- Document similarity compares extracted text across TXT/PDF/DOCX, using Unicode
  NFKC/case normalization and pairwise smoothed TF-IDF/cosine. Combining marks are
  preserved. Token frequencies are prepared once per file. Method ID:
  `tfidf-cosine-pair-v1`. Scores are content-overlap heuristics, not probabilities
  or proof of semantic equivalence; word order does not affect this metric.
- Static JPG/JPEG/PNG and optional BMP/GIF/TIFF/WebP use the existing 64-bit DCT
  perceptual hash. EXIF orientation is applied and transparency is composited on
  white. Multi-frame images produce `unsupported` instead of comparing only one
  frame. Method ID: `phash64-dct-v1`; score is `1 - hamming_distance / 64`.
- Files are checked before/after reading, after parsing/hashing, and before
  result construction. A changed file and its incident similarity edges are
  removed, with `changed` warnings. Windows path/descriptor ctime semantics are
  kept separate. Results remain a metadata-validated snapshot; rescanning is how
  the app discovers later changes. Source files are never modified by analysis.

## Group semantics and recommendations

Qualifying pairs form connected groups. A-B and B-C can connect A and C even when
A-C is below threshold. Each group retains **all** intra-group pair scores,
including below-threshold scores. Each `SimilarityMatch` identifies the two file
IDs, method version, score, threshold, and `qualifies` property.

- `average_similarity`: arithmetic mean over all intra-group pairs.
- `average_link_similarity`: mean over qualifying links only; label it that way.
- `has_indirect_matches`: indicates a below-threshold pair within the group.
- `members`: descending modification time, stable path order for ties.
- `recommended_file_id`: first member; an advisory timestamp recommendation.
- `newest_file_ids`: all members tied for the newest timestamp.

The initial thresholds (0.35 text / 0.90 images) are configurable heuristic defaults.
Tests check edited versus unrelated text, cross-format documents, chained groups,
resized/recompressed images, orientation, and unrelated image patterns. Evaluate
additional real coursework files before changing thresholds. The UI must keep
method-specific scores separate and never infer exact binary equality from them.

## Document differences

`ComparisonService.compare(left, right)` reports changes **from left to right**.
Blocks are `equal`, `added`, `removed`, or `changed`. They include zero-based line
offsets and both sides' text lines, retaining line endings. Joining all left/right
lines reconstructs each side's extracted text. Identical content returns equal
blocks. An unreadable, stale, unsupported, or empty-text input returns no blocks
and `complete=False`, with issues. Partial PDF extraction can return blocks with
coverage warnings and `complete=False`; present the limitation prominently.

This is a plain-text comparison of supported extraction coverage. It does not
render original page layout, compare document formatting, or merge documents.
The implementation uses [Python difflib](https://docs.python.org/3/library/difflib.html).

## Resource and cancellation policies

Defaults are configurable through `AnalysisOptions`:

| Limit | Default | Behavior |
| --- | --- | --- |
| Input file bytes | 64 MiB | Similarity/extraction warning; exact streaming still runs |
| Extracted characters per file | 1,000,000 | Explicit `resource_limit` |
| Total retained extracted characters | 16,000,000 | Additional files get `resource_limit` |
| Pair comparisons per analysis | 250,000 | A modality that exceeds the remaining budget is skipped with `comparison_limit`; narrow filters |
| Lines per document for differences | 10,000 | Explicit `resource_limit`, no misleading empty diff |

Images additionally have a 25-million-pixel decode limit and Pillow decompression
checks. Related results set `complete=False` (combined result:
`related_complete=False`) whenever eligible content is skipped, stale, or only
partially extracted. Exact results remain available. Do not translate a skipped
comparison into a definitive "no similar files" message.

Progress uses the existing `Progress` contract, with extraction, pair-comparison,
and document-difference stages. Cancellation is checked between read chunks,
document blocks/pages, image DCT rows, comparisons, and grouping operations.
Third-party parsing/decoding and an individual difflib matching operation cannot
be interrupted halfway; cancellation is cooperative and waits for that work unit.
Input/text limits do not sandbox third-party parsers or bound every internal
decompression allocation. Large-directory UI virtualization remains Phase 3 work.

## Verification

```powershell
.\.venv\Scripts\python.exe -m filewise --analysis-demo
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

`tests/test_phase2.py` covers the review regressions, extraction coverage,
directional differences, budgets, cancellation, stale inputs, recommendations,
cross-format matching, Unicode, and image variants. Existing exact/AVL/desktop
tests continue to run. Related/comparison screens, selected-file review, confirmed
recycling, and portable distribution are now implemented. See USER_GUIDE.md and
REQUIREMENTS_VERIFICATION.md for the completed application workflow.
