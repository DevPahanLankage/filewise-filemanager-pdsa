# FileWise

A Windows desktop application for the Programming Data Structures and Algorithms
coursework. It discovers files, indexes modification timestamps in a custom AVL
tree, and finds exact duplicate content using file size and SHA-256.

## Run on this computer

The local environment has been prepared. Open PowerShell in this project and run:

```powershell
.\.venv\Scripts\python.exe -m filewise --demo
```

The demo creates a fresh folder under your user profile's `FileWise Samples`
directory. Expect **6 files and 2 exact duplicate groups**, including identical
content under different extensions. No existing files are overwritten.

For normal use:

```powershell
.\.venv\Scripts\python.exe -m filewise
```

You can also double-click `Run-FileWise.bat`. Add one or more folders, set optional
filters, and click **Scan folders**. Double-click a file row to open its containing
folder. Checkboxes synchronize selection between the results tabs.

## Set up another computer

Install Python 3.12 or newer and Git, then run:

```powershell
git clone https://github.com/DevPahanLankage/filewise-filemanager-pdsa.git
cd filewise-filemanager-pdsa
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m filewise --demo
```

If the lock file is incompatible with your Python/platform, install the declared
development dependencies instead: `python -m pip install -e ".[dev]"`, using the
environment's Python executable. The lock file records the versions validated for
this milestone on Python 3.12 / Windows.

## Included in v0.1

- Multiple folder roots and recursive metadata scanning.
- File name, absolute path, extension, size, creation time when available, and
  modification time.
- Protected Windows/app locations, junctions, symbolic links, `.git`, `.venv`,
  and `__pycache__` exclusions.
- Windows shortcuts appear as metadata but are excluded from content comparison.
- A custom AVL tree with timestamp buckets, insertion, search, deletion, all four
  balancing cases, and date-range queries.
- Modification-date, extension, and size filters. Date retrieval uses the AVL
  index before other filters are applied.
- Exact matches across extensions using size buckets and streamed SHA-256 reads.
- File-state validation around hashing, progress, cooperative cancellation, and
  per-file warnings.
- Grouped duplicate review, numeric sorting in All files, newest/tied-newest
  labels, synchronized selection, and logical size estimates.
- Live AVL explorer and a separate insert/search/delete/rotation demonstration.

## Remaining proposal work

The Phase 2 backend now includes TXT/PDF/DOCX extraction, text similarity, static
image perceptual hashing, related-version groups with pair-level evidence, and
directional document differences. Scans and filters run exact and related analysis
through one cancellable background service. The current desktop still displays
exact groups; related results are available to Phase 3 in the same job result.

Related-file and comparison screens, confirmed Windows Recycle Bin operations,
and packaged distribution remain in Phase 3. There is no delete or recycle
operation in this release. See [the Phase 2 API guide](docs/PHASE_2.md).

Try the backend independently of the desktop:

```powershell
.\.venv\Scripts\python.exe -m filewise --analysis-demo
```

Expect 6 files, 2 exact groups, one related document group, and an added line in
the comparison between the original notes and v2. The demo writes fresh sample
files only, and returns a nonzero exit code if analysis is incomplete.

See [the team handoff](docs/TEAM_HANDOFF.md) for ownership, interfaces, acceptance
checks, and the next tasks. The original PDF remains the requirements source.

## Checks

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m filewise --avl-demo
```

Desktop tests use Qt's offscreen platform and disposable temporary files. They do
not open your documents or remove your real files.

## Policies and limitations

- Catalogs are in memory and refreshed by rescanning. Filters reuse the metadata
  snapshot and rerun exact and related analysis; they do not discover newly created files.
- Filters define the comparison scope. A group is shown only when at least two
  files in that scope match. The AVL explorer retains the whole scan's index.
- Dates refer to modification time. Start and end dates include the whole local
  calendar day, represented internally as `[start midnight, next midnight)`.
- Times are integer nanoseconds internally. Creation time is unavailable on
  platforms/filesystems that do not expose it; it is not guessed from Unix ctime.
- Size controls use binary MB (1,048,576 bytes). Zero maximum means unlimited.
- Recommendations reflect modification timestamps, not content quality.
- Estimates are logical file sizes. Hard links, compression, allocation, and
  Recycle Bin retention mean they are not guaranteed recovered physical space.
- AppData is excluded by default. Choose ordinary document folders for scanning.
- Scanning and matching read files; normal OS access-time behavior may apply.
- Cancellation is cooperative between entries/read chunks. A blocked filesystem
  read may take time to return; the window waits for its worker before closing.
- The GUI materializes records in Qt widgets. Very large collections need measured
  performance work and potentially model-based/virtualized views in a later step.
