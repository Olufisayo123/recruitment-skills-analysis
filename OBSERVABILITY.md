# Observability: tracing and alerts

Every analysis run is traced and checked against alert rules, so a slow,
expensive, low-confidence or silently-degraded run is visible instead of
discovered by a user complaint.

## Traces

Each `POST /api/analyses` creates a trace with five timed spans:

| Span | Attributes |
|---|---|
| `analysis.request` | role/candidate/analysis ids, engine, score |
| `guardrails.scan` | injection sentence count, protected-requirement flags, personal-data counts |
| `engine.analyse` | engine, model, input/output characters, estimated tokens and cost |
| `evidence.verify` | item count, verdict counts, mean confidence, review rate, quotes checked, quote-verification rate, unsupported claims |
| `persistence.write` | — |

Spans are stored in the `trace_spans` table, linked to the analysis and to
the `ai_runs` record via `trace_id`, and emitted as one structured JSON log
line per trace (`OBSERVABILITY_LOG=0` disables the log line). Fetch a trace
with `GET /api/traces/<trace_id>`; the AI Monitor tab shows p95 response
time, fallback-run count, alert counts, recent alerts and trace ids.

**Privacy rule:** traces, logs and webhook payloads contain counts, timings,
engine/model names and ids only — never document text, candidate names or
evidence quotes. Error spans record the exception type, not its message.

## Alerts

After each run, metrics are checked against thresholds (environment-tunable,
see `.env.example`):

| Rule | Severity | Default threshold |
|---|---|---|
| `analysis_error` | critical | any unhandled analysis failure |
| `unverified_quotes` | critical | quote verification < 98% |
| `unsupported_claims` | critical | any met/partial verdict without verifiable CV evidence |
| `llm_fallback` | warning | LLM failed, local engine produced the report |
| `prompt_injection_detected` | warning | instruction-like text in JD/CV, excluded from evidence |
| `protected_requirement_phrasing` | warning | JD phrasing tied to protected characteristics |
| `slow_run` | warning | duration > 90,000 ms |
| `low_confidence` | warning | mean confidence < 60% |
| `high_cost` | warning | estimated cost > $0.50 per run |
| `high_review_rate` | warning | > 60% of verdicts need human review |

Alerts are stored in the `alerts` table, returned in the analysis response,
listed at `GET /api/alerts`, and shown in the AI Monitor. Set
`ALERT_WEBHOOK_URL` to also POST each run's alerts as JSON to a webhook
(Slack/Teams/PagerDuty-style endpoints); webhook failure never fails the
analysis request.

A failed analysis returns HTTP 502 with its `trace_id`, and the error trace
and critical alert are still persisted — failures are observable, not silent.

## Operating notes

- Thresholds are starting points for a small deployment; tune them from the
  monitor data (for example, set `ALERT_MAX_DURATION_MS` from observed p95).
- Alert volume is itself a signal: repeated `llm_fallback` means the model
  provider or key needs attention; repeated `high_review_rate` usually means
  document quality or prompt/model drift — re-run the eval suite
  (`EVALS.md`) before changing thresholds to silence it.
- Existing databases migrate automatically: `trace_spans`/`alerts` tables
  are created and `ai_runs.trace_id` is added on first connect.
