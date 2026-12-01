FILEWISE - PERSONAL AND TEAM VIVA REPORTS
Prepared: 1 December 2026

START HERE

Pahan: read Pahan_Phase_1_Personal_Report.pdf.
Binuka: read Binuka_Phase_2_Personal_Report.pdf.
Nileesha: read Nileesha_Phase_3_Personal_Report.pdf.
All three: read FileWise_Full_Team_Viva_Report.pdf.

Each report also has an editable .docx Word copy with the same content.
The PDFs have navigation bookmarks and fixed page layouts. Word may paginate
differently depending on the fonts and application used to open it.

WHAT IS IN A PERSONAL REPORT?

A 30-second introduction, a longer first-person explanation, a walkthrough of
the actual phase, worked examples, likely viva questions with spoken answers,
and a final revision sheet with a demonstration order.

HOW TO PRACTISE

Start with the short introduction. Close the report and explain the process in
your own words. Demonstrate one example. Ask another teammate to interrupt with
"why?" or "what if it fails?" Learn the decisions and examples, not every sentence.

These are first-person practice drafts based on the team's assigned phases and
the verified code. Adapt wording to your real experience. Do not invent personal
struggles, working hours or sole authorship. Later shared integration is identified
so that nobody has to claim another person's original work or a shared correction.
The reports acknowledge coding-assistant support where relevant.

EVIDENCE AND DATES

The recorded 113-pass / one-skip verification belongs to the full audit dated
30 November 2026, at runtime commit f62f45c. Preparing these learning reports on
1 December does not imply another test run. Application behavior was checked
against the current source; no application feature was changed for these reports.
The earlier technical audit PDF remains in reports/FileWise_Project_Report.pdf.

EDIT OR REBUILD

Edit the Word copies directly for personal rehearsal. The structured source is
in source/pahan.json, binuka.json, nileesha.json and team.json.

For PDF regeneration, use Python with PyMuPDF and Windows Segoe UI fonts:
  python viva-reports/build_reports.py --format pdf

For Word regeneration, the prepared project environment has python-docx:
  .venv\Scripts\python.exe viva-reports/build_reports.py --format docx

These document tools do not add dependencies to the FileWise application.
