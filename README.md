# Recruitment Skills Analysis

**Version 1.5.0** — see [CHANGELOG.md](CHANGELOG.md) for release notes.

A system that helps recruitment teams analyse job requirements and candidate
skills — built for talent-assessment workflows of the kind SHL specialises in:
evidence-based people decisions, with a human always making the final call.

## What it does

- **Accepts job descriptions and candidate CVs** — paste them in, or upload
  **PDF, DOCX**, `.txt` or `.md` files. Extracted text is shown for review
  before saving, so evidence quotes come from text a human has checked.
- **Extracts relevant skills** — using an LLM when an API key is configured,
  or a built-in skill taxonomy engine when it isn't.
- **Compares candidate experience against documented job requirements** —
  every requirement gets a verdict: `met`, `partial`, `gap`, or `uncertain`.
- **Generates evidence-based skills-gap reports** — match score, strengths,
  gaps, suggested interview probes, and a downloadable Markdown report.
- **Explains its findings from the original documents** — each verdict pairs a
  verbatim quote from the job description with a verbatim quote from the CV.
  Quotes are automatically checked against the source text; a quote that
  cannot be verified downgrades the verdict to `uncertain`.
- **Flags uncertain results for human review** — uncertain or low-confidence
  verdicts go to a review queue where a reviewer confirms or overrides them.
- **Shows its working** — saving scrolls to the new record with a
  “Saved ✓” badge (errors appear beside the form and your text is kept as a
  draft), and analysis shows a live elapsed-time banner, blocks duplicate
  submissions, and opens the finished report.
- **Monitors AI accuracy, cost, and response times** — the AI Monitor shows
  run volume, average response time, mean confidence, estimated tokens and
  cost, and reviewer-agreement rate as the accuracy measure.
- **Traces every run and alerts on degradation** — timed spans with quality
  metrics, critical alerts for unverified quotes/unsupported claims/errors,
  warnings for LLM fallback, slow or costly runs, optional webhook. See
  [OBSERVABILITY.md](OBSERVABILITY.md).
- **Guardrails on every run** — prompt-injection detection, personal-data
  redaction in reports, protected-characteristic JD phrasing flagged for
  human review, and fairness invariance (name/pronoun swaps must not change
  verdicts) enforced in the eval gate.
- **Deployable with guardrails** — optional Basic sign-in, security
  headers, `/healthz`, a pre-deployment check, failure drills
  (LLM fallback, rollback) and model-comparison tooling; reviewer
  feedback is captured under each report.
- **Ships behind an AI eval gate** — 24 labelled synthetic cases score verdict
  accuracy, gap recall, quote verification and unsupported claims in CI;
  a missed pass mark blocks the release. See [EVALS.md](EVALS.md).

The system is decision support only. It never auto-rejects a candidate, and it
judges only documented skills — never inferred personal characteristics.

## Quick start

Requires Python 3.10+. DOCX, TXT and Markdown uploads use only the standard
library. For reliable PDF extraction, install the one dependency:

```bash
pip install -r requirements.txt   # pypdf, for PDF uploads
python3 app.py
# open http://localhost:8000
```

Without pypdf the app still runs and handles simple text-based PDFs with a
built-in fallback parser. Scanned/image-only PDFs have no text layer and need
OCR before upload; the uploader reports that clearly instead of saving an
empty CV. Uploads are limited to 10 MB.

Data is stored in a local SQLite file (`recruitment.db`).

### Optional: enable the LLM engine

Without configuration, the local taxonomy engine runs (free, offline,
deterministic). To use any OpenAI-compatible chat-completions API instead:

```bash
export LLM_API_KEY="your-key"
export LLM_MODEL="gpt-4o-mini"                 # optional
export LLM_BASE_URL="https://api.openai.com/v1" # optional
export LLM_COST_PER_1K_TOKENS_USD="0.00015"     # optional, for cost estimates
python3 app.py
```

If the LLM call fails, the system falls back to the local engine and records
that in the AI Monitor. See `.env.example` for all settings.

### Docker

```bash
docker build -t recruitment-skills-analysis .
docker run -p 127.0.0.1:8000:8000 -v recruitment-data:/data recruitment-skills-analysis
```

### Deploying on a server

See **[DEPLOYMENT.md](DEPLOYMENT.md)** for full instructions: Docker Compose
with Caddy or nginx (HTTPS + login in front of the app), a no-Docker systemd
setup, firewall rules, backups, updates, and troubleshooting. Ready-made
configs are in `docker-compose.yml` and the `deploy/` folder. The app has no
built-in accounts and stores candidate CVs, so never expose it directly to
the internet.

## AI evals

```bash
python3 scripts/run_evals.py            # local engine, CI-safe
python3 scripts/run_evals.py --engine llm   # needs LLM_API_KEY
```

24 labelled synthetic cases (82 requirements) with pass marks for accuracy,
gap recall, quote verification and unsupported claims. GitHub Actions runs
them on every push and pull request. See [EVALS.md](EVALS.md) for metrics,
the failures the first run caught, and honest limitations.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Project layout

```
app.py                    Entry point
recruitment/
  skills.py               Skill taxonomy + verbatim-quote checking
  analysis.py             LLM engine + local fallback engine, scoring
  documents.py            PDF / DOCX / TXT / Markdown text extraction
  db.py                   SQLite schema and queries (incl. monitor stats)
  server.py               HTTP API and static file serving (stdlib only)
static/
  index.html  styles.css  app.js    Browser UI (no build step)
tests/
  test_analysis.py
Dockerfile  docker-compose.yml  DEPLOYMENT.md  deploy/  .env.example  requirements.txt
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/version` | App name and version (e.g. `1.5.0`) |
| POST | `/api/extract` | Upload `{filename, content_base64}` (PDF/DOCX/TXT/MD), returns extracted text |
| GET / POST | `/api/roles` | List / add roles (job descriptions) |
| DELETE | `/api/roles/:id` | Delete a role |
| GET / POST | `/api/candidates` | List / add candidates (CVs) |
| DELETE | `/api/candidates/:id` | Delete a candidate |
| GET / POST | `/api/analyses` | List reports / run an analysis `{role_id, candidate_id}` |
| GET | `/api/analyses/:id` | Full report with evidence matrix |
| GET | `/api/analyses/:id/report.md` | Download the report as Markdown |
| GET | `/api/review-queue` | Uncertain verdicts awaiting human review |
| POST | `/api/items/:id/review` | `{decision: "confirm"}` or `{decision: "override", verdict, note}` |
| GET | `/api/monitor` | Accuracy, cost, response-time and volume stats |

## Extending the skill taxonomy

Edit `SKILLS` in `recruitment/skills.py`: each entry is a canonical skill name
mapped to a category, search aliases, and related (transferable) skills. The
taxonomy ships with data/engineering, people & assessment, care & support,
cleaning & domestic, and general professional skills.

## Notes for production use

- Put it behind your organisation's authentication before exposing it beyond
  localhost — CVs are personal data, so handle retention and access under your
  own GDPR / data-protection policy. DEPLOYMENT.md shows how.
- Uploaded PDF/DOCX files are converted to text and shown for review before
  saving, which keeps the evidence quotes exact. Password-protected PDFs and
  old-style `.doc` files are rejected with an explanatory message.
- Reviewer agreement is only as meaningful as your review discipline: review
  a sample of confident verdicts too, not just the flagged ones.

## Working with AI agents

This project is built with an AI coding agent under human direction. The
specification, agent instructions, review checklist, decision log and
rejected-output log live in [docs/agent/](docs/agent/).
