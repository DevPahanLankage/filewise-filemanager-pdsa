# FileWise user guide

FileWise is a Windows 10/11 desktop application. It finds exact copies and
potentially related document/image versions. It never removes files during a scan.

## Start

For the portable build, extract the whole `FileWise-Windows.zip` archive and run
`FileWise/FileWise.exe`. Keep its `_internal` folder beside the executable.
For a source checkout, install the dependencies in README.md and run:

```powershell
.\.venv\Scripts\python.exe -m filewise --demo
```

The demo creates six fresh sample files, with two exact duplicate groups and one
related document group. It never overwrites your existing files.

## Scan and inspect

1. Add one or more folders. Subfolders are included; overlapping roots are deduplicated.
2. Optionally filter by extensions, modification dates, and minimum/maximum MB.
3. Click **Scan folders**. Cancel stops cooperatively and preserves previous results.
4. Use **Exact duplicates**, **All files**, **Related files**, and **Warnings**.
5. Click column headings to sort. Double-click a file row to open its containing folder.

Dates in the filter refer to modification time and include both selected calendar
days. Size controls use binary MB. Changing filters requires **Apply filters**;
scan again to discover new or modified files.
Historical dates that Windows cannot format locally are shown with an explicit
UTC label. Dates outside Python's calendar range are shown as unavailable.
An unrepresentable date filter produces a warning before any scan starts.
Scan settings collapse after completion to leave room for results. Click
**Show scan settings** to change folders or filters again.

Exact groups use matching size and SHA-256. Related groups use extracted document
text or image perceptual hashes. Their percentages are method-specific content
scores, not probabilities. Related files can contain different useful information.
Select a related group or member to inspect pair-level scores, thresholds, and
direct/below-threshold relationships. A connected group can include indirectly
related members. The newest/tied-newest labels reflect timestamps, not content quality.

## Compare documents

Open **Compare documents**, select the original and comparison document, and click
**Compare documents**. Full locations distinguish equal names in different folders.
Changes read from left to right. Added, removed, and changed text is shown with line
labels. Enable **Show unchanged text** for context. If extraction is incomplete,
the available blocks remain visible with a coverage warning. A new scan/filter
invalidates old comparison output.

TXT, PDF text layers, and DOCX body paragraphs/tables are supported. Scanned PDFs
need OCR, which is outside the initial project scope. DOCX formatting, headers,
footers, text boxes, embedded content, and tracked revisions are outside extraction
coverage. Audio/video similarity remains future scope; exact matching still works.
Static JPG/PNG and several additional static image formats are supported. Review
Warnings for unsupported encodings, corrupt files, resource limits, and missing text.

## Review and recycle

1. Check files in any results view. The same file is counted only once across tabs.
2. **Select older copies** checks strictly older members of exact groups only;
   it does not recycle anything and leaves timestamp ties for manual review.
3. Click **Review selection**. Inspect every file's full location and the selected
   logical size. A notice identifies selections containing every copy of an exact group.
4. Tick the review acknowledgment, then **Move to Recycle Bin**. Cancel leaves the
   files untouched. No permanent-delete option is provided.
5. Inspect **Recycle results** for each file's outcome. Confirmed successes leave
   the catalog and AVL index; remaining groups are recomputed. Failed/locked files
   remain available. Cancel stops unattempted files; completed moves remain in effect.

Recycling supports local fixed drives with an available Windows Recycle Bin.
Network/removable locations, protected paths, links/junctions, and files open for
writing are refused. Files are revalidated against their scanned state before moving.
Windows recycle flags and a progress callback veto permanent-delete requests.
An uncertain outcome requires checking the Windows Recycle Bin and rescanning.
If refresh is cancelled or fails after a move, FileWise preserves the receipt and
requests a rescan rather than showing old duplicate groups as current.

Restore recycled files using Windows Recycle Bin. Moving files there does not
immediately reclaim disk space. Estimates are logical bytes; hard links,
compression, filesystem allocation, and bin retention affect actual savings.

## Coursework demonstration

The **AVL explorer** shows the scan's live timestamp tree, file buckets, heights,
balance factors, and rotation count. **Run operation demo** uses an isolated tree
to demonstrate insert/search/delete, identical-key buckets, and LL/RR/LR/RL cases.
Date filtering uses the actual AVL index before extension/size filters. Confirmed
recycling also deletes records through that index.

Results are held in memory. Rescan after restarting or restoring files. Analysis
has configurable resource limits and cooperative cancellation; individual parser,
decoder, or Windows file-operation calls must return before cancellation completes.
