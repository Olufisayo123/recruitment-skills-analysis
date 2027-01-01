# Changelog

All notable changes to Recruitment Skills Analysis are documented here.
Versions follow [Semantic Versioning](https://semver.org/): MAJOR for
breaking changes, MINOR for new features, PATCH for fixes.

## [1.5.0] — 2027-01-01

Deployment hardening, reviewer feedback and failure drills (Week 3):

- Optional HTTP Basic sign-in (`APP_PASSWORD`/`APP_USERNAME`), security
  headers on every response, and a public `GET /healthz` health endpoint.
  `scripts/deploy_check.py` gates a deployment on bind address, auth,
  database and engine configuration.
- Reviewer feedback capture under each report (1–5 rating, role, comment)
  with inline confirmation, stored and summarised in the AI Monitor;
  `docs/REVIEWER_GUIDE.md` covers recruiting reviewers, a session script
  and how feedback becomes eval cases before fixes.
- `scripts/drills.py` exercises LLM-outage fallback with alerting,
  backup/delete/restore rollback, and guardrail/trace hygiene against a
  throwaway database. `scripts/compare_models.py` compares engines/models
  on the labelled eval set and fails on pass-mark misses or accuracy /
  gap-recall regressions before a model switch.

## [1.4.0] — 2027-01-01

Responsible-AI guardrails and the agent working log (Week 2):

- Guardrail scan on every analysis (`recruitment/guardrails.py`, traced as
  `guardrails.scan`): prompt-injection sentences detected, counted and
  alerted; personal data (email, phone, NI number, postcode) counted by
  type and redacted from downloadable reports; job-description phrasing
  tied to protected characteristics flagged for human review. Findings
  carry types and counts only, never matched text.
- Fairness invariance in the eval gate: the same CV under five
  names/pronouns must produce identical verdicts and score; any violation
  fails CI.
- Published the agent working log in `docs/agent/`: specification with
  acceptance criteria, agent instructions, human review checklist,
  decision log and a rejected-output log recording real failures and the
  checks that caught them.

## [1.3.0] — 2026-12-30

Tracing and alerting for AI runs (Week 1 observability):

- Every analysis produces a trace of timed spans (`analysis.request`,
  `engine.analyse`, `evidence.verify`, `persistence.write`) with quality
  attributes: verdict counts, mean confidence, review rate,
  quote-verification rate, unsupported claims, tokens and cost. Spans are
  persisted, linked by `trace_id`, and emitted as one structured JSON log
  line. Traces/logs/webhooks contain ids and metrics only, never document
  text or candidate names.
- Alert rules with environment-tunable thresholds: analysis errors,
  unverified quotes and unsupported claims (critical); LLM fallback, slow
  runs, low confidence, high cost and high review rate (warning). Alerts
  are persisted, shown in the AI Monitor, returned with the analysis, and
  optionally POSTed to `ALERT_WEBHOOK_URL`.
- Failed analyses return 502 with a `trace_id`; the error trace and alert
  are still recorded.
- New endpoints: `GET /api/alerts`, `GET /api/traces/<trace_id>`; monitor
  gains p95 duration, fallback count and alert counts. Existing databases
  migrate automatically. See OBSERVABILITY.md.

## [1.2.0] — 2026-12-30

AI eval suite with a CI release gate:

- 24 synthetic, labelled job-description/CV pairs (82 requirements) in
  `evals/dataset.json`, including prompt-injection and negated-experience
  cases. No real candidate data.
- `scripts/run_evals.py` scores verdict accuracy, macro F1, gap
  precision/recall, requirement coverage, extra predictions, verbatim-quote
  verification, unsupported claims, human-review rate, latency and estimated
  cost, for the local engine or a configured LLM. Missed pass marks exit
  non-zero.
- GitHub Actions runs unit tests plus the evals on every push and pull
  request and uploads the eval report.
- First eval run failed on gap recall (66.7% vs an 80% pass mark) and
  exposed three defects, all fixed with regression tests: prompt injection
  in a CV counted as evidence, negated experience counted as a partial
  match, and "managed a team" was not recognised as leadership evidence.
- See EVALS.md for metrics, pass marks, results and limitations.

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
