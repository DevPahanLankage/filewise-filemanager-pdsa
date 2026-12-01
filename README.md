# FileWise

FileWise is a Windows desktop application for the Programming Data Structures and
Algorithms coursework: exact duplicate detection, related document/image versions,
document comparison, and reviewed Windows Recycle Bin operations. The primary
coursework structure is a custom AVL tree keyed by file modification timestamps.

## Run

On this prepared checkout:

```powershell
.\.venv\Scripts\python.exe -m filewise --demo
```

Or double-click `Run-FileWise.bat`. The demo creates six fresh files under your
profile's `FileWise Samples` folder: two exact groups and one related document
group. It never overwrites existing files. Run without `--demo` to choose your own
folders. Scanning, analysis, and selection do not remove files.

For the portable Windows x64 build, extract all of `dist/FileWise-Windows.zip`
and run `FileWise/FileWise.exe`. Keep the `_internal` folder beside the executable.
Python is not required on the computer running that build.

## Set up another computer

Install Git and Python 3.12 on Windows 10/11, then:

```powershell
git clone https://github.com/DevPahanLankage/filewise-filemanager-pdsa.git
cd filewise-filemanager-pdsa
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m filewise --demo
```

The lock file contains the validated Windows development/build environment.
For a different compatible Python environment, install the declared dependencies
using the environment's Python: `python -m pip install -e ".[dev,build]"`.

## Implemented workflow

- Recursive multi-folder discovery with all required metadata and overlap handling.
- Custom AVL insertion/search/deletion, timestamp buckets, rotations, live explorer,
  and date-range retrieval before extension/size filters.
- Streamed size/SHA-256 exact checks across readable types and extensions.
- TXT/PDF/DOCX text similarity; static JPG/PNG and other image perceptual hashing.
- Exact/related groups, newest and tied-newest labels, all pair-level scores and
  thresholds, numeric/date sorting, and synchronized multi-file selection.
- Directional document differences with added/removed/changed text, optional
  unchanged context, and explicit partial-extraction warnings.
- Fixed review plans, selected logical size, acknowledgment, explicit confirmation,
  local Windows recycling, and per-file outcome receipts.
- Revalidation, writer exclusion during moves, a permanent-delete veto, partial
  failure/cancellation handling, and catalog/AVL/group refresh after confirmed moves.
- Background scan/comparison/recycle work and cooperative shutdown/cancellation.
- Portable executable build and packaged startup smoke check.

Read [the user guide](docs/USER_GUIDE.md) for the exact steps, [proposal verification](docs/REQUIREMENTS_VERIFICATION.md)
for coverage and evidence, [the team handoff](docs/TEAM_HANDOFF.md) for ownership,
and [the analysis API guide](docs/PHASE_2.md) for algorithms and limits.
`FileWise_ PDSA Proposal.pdf` remains the source of requirements.

## Project report

For personal viva preparation, see [the viva report folder](viva-reports/README.txt):
separate first-person reports for Pahan, Binuka and Nileesha, plus a full team
report. Each is available as a bookmarked PDF and an editable Word document,
with short introductions, worked examples, likely questions and revision sheets.

[Download the project report](reports/FileWise_Project_Report.pdf) for the
proposal comparison, Pahan/Binuka/Nleesha phase contributions, resolved defects,
fresh verification results, screenshots, limits, and demonstration plan.
It records the audited application revision rather than claiming later changes
were part of that test run. Saved evidence and editable content are in `reports/`.

The PDF renderer is separate from application dependencies. To regenerate it,
use Python with PyMuPDF installed and Windows Segoe UI fonts:
`python scripts/build_report.py`. This renders the saved evidence; it does not
rerun tests. For the independent generated-fixture audit, run
`.venv\Scripts\python.exe scripts/audit_project.py`.

## Verify and build

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m filewise --self-check
.\.venv\Scripts\python.exe -m filewise --analysis-demo
.\.venv\Scripts\python.exe -m filewise --avl-demo
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
```

Normal tests use disposable fixtures and a test-only move adapter. A separate,
explicit opt-in native recycling test is documented in the verification guide.
GitHub Actions runs checks, builds/smoke-tests the executable, and uploads the
portable archive as `FileWise-Windows`.

## Scope and limits

Results are in memory. Rescan to discover later changes or restored files. Similarity
scores are heuristics; newest modification time is advisory. Recycling requires a
local fixed drive and an available Windows Recycle Bin. Network/removable locations,
protected folders, links, and files open for writing are refused for recycling.
Files move only after review/confirmation; no permanent-delete fallback is offered.
Recycling does not immediately reclaim disk space, and estimates are logical bytes.

TXT coverage is UTF-8 or BOM-marked UTF-16. PDF text layers and DOCX body paragraphs/
tables are compared; original formatting, headers/footers, tracked revisions,
embedded content, and image-only PDF text are outside extraction coverage. Warnings
and completeness flags identify unsupported, stale, unreadable, or bounded-out
comparisons. OCR, audio/video similarity, saved history, and automatic cleanup
are outside the proposal's initial scope. See the guides for resource limits.
