# Changelog

All notable changes to Recruitment Skills Analysis are documented here.
Versions follow [Semantic Versioning](https://semver.org/): MAJOR for
breaking changes, MINOR for new features, PATCH for fixes.

## [1.1.0] — 2026-12-29

Save and analysis feedback, so the app always shows what it is doing:

- Saving a role or candidate now scrolls to the new record and marks it
  with a green “Saved ✓” badge; the save button shows “Saving…” and is
  disabled while the request runs, so a record cannot be submitted twice
  by accident.
- If a save fails, the reason appears beside the form and the typed text
  is kept. Unsaved form text is also kept as a local draft across tab
  switches and page reloads, and cleared once the record saves.
- Running an analysis shows a live “Analysing… Ns elapsed” banner that
  stays visible on every tab, disables the Analyse button against
  duplicate submissions, keeps your role/candidate selections when you
  switch tabs, and scrolls to the finished report with an
  “Analysis complete ✓” message.
- The app now reports its version: shown in the page header, returned by
  `GET /api/version`, and printed on startup.

## [1.0.0] — 2026-12-28

First release:

- Job descriptions and candidate CVs by paste or PDF/DOCX/TXT/Markdown
  upload, with extracted text shown for review before saving.
- Skills extraction (LLM engine with local taxonomy fallback) and
  candidate-vs-requirements comparison: `met`, `partial`, `gap`, or
  `uncertain` for every requirement.
- Evidence-based skills-gap reports with verbatim quotes from the job
  description and CV, automatically checked against the source documents,
  plus match score, strengths, gaps, and suggested interview probes.
- Human review queue for uncertain or low-confidence verdicts.
- AI Monitor for accuracy (reviewer agreement), estimated cost, and
  response times.
- Server deployment guides and configs (Docker Compose + Caddy or nginx,
  and Python + systemd).
