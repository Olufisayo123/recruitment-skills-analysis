# Decision log

Short records of decisions a future maintainer (human or agent) should not
have to re-derive. Newest last.

## 2026-12-28 — Two engines, one output shape

An LLM engine when configured, a deterministic local taxonomy engine
otherwise, both returning identical item structures. Rationale: the system
must work offline, in CI and during provider outages; deterministic local
behaviour makes evals reproducible. Cost: local verdicts are keyword-level
and must be presented with their confidence/review flags, not as semantic
judgement.

## 2026-12-28 — Verbatim quotes or it didn't happen

Every verdict carries JD/CV quotes checked character-for-character against
the source. Unverifiable LLM quotes downgrade to `uncertain`. Rationale:
in talent assessment, an invented quote is worse than no verdict.

## 2026-12-29 — Visible feedback is a correctness requirement

After two "it's broken" reports where the system had actually worked
(saves with no confirmation; a 99-second analysis with no progress), save
confirmation, inline errors, draft retention and a live elapsed-time
banner became requirements, not polish. See `REJECTED_OUTPUT_LOG.md`.

## 2026-12-30 — Evals gate releases; labels are not tuned to pass

A labelled synthetic set with pass marks runs in CI. The first run failed
on gap recall and exposed real defects; the fix was in the engine, not the
labels. The dataset's limits (small, synthetic, taxonomy-aligned) are
documented wherever its scores are quoted.

## 2026-12-30 — Traces carry metrics, never documents

Spans, logs, alerts and webhooks contain ids, counts, timings and engine
names only. Rationale: observability must not become a second copy of
candidate personal data. Reviewer views keep original text because quote
checking requires it; downloadable reports redact personal data.

## 2026-12-30 — Workflow files are committed by the human

The Muse GitHub App lacks the Workflows permission and the account owner
cannot grant it (app permissions are set by the developer). CI workflow
changes are therefore committed manually via the web UI from exact content
provided by the agent. Everything else pushes through the app.

## 2027-01-01 — Guardrails flag, humans decide

Prompt-injection attempts, protected-characteristic JD phrasing and
fairness violations are detected, counted and alerted, but the system does
not silently rewrite JDs or block analyses on screening heuristics.
Fairness is enforced where it can be exact — invariance of verdicts under
name/pronoun swaps in the eval gate — and flagged for human judgement
where it cannot.
