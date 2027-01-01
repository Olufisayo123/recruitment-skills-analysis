# Instructions for AI coding agents working on this repo

You are implementing changes directed by a human reviewer. The human owns
the specification, the acceptance criteria and the final merge decision.
Your output is a proposal until the checks below pass and the human accepts
it. When your output is rejected, the reason is recorded in
`REJECTED_OUTPUT_LOG.md` — read it before starting; do not repeat a
rejected approach.

## Before you change anything

1. Read `docs/agent/SPEC.md`, `EVALS.md`, `OBSERVABILITY.md` and the
   relevant module. State your plan and the files you will touch.
2. Check the actual state before explaining a bug report. Twice in this
   project's history the system had worked but looked broken because
   feedback was invisible; verify persisted state, not assumptions.
3. Keep the change scoped to the request. Do not refactor unrelated code,
   rename public APIs or change verdict semantics without explicit approval.

## Rules that must not be broken

- **Evidence integrity:** quotes must be verbatim and machine-checked.
  Never weaken quote verification, unsupported-claim detection or the
  uncertain-downgrade path to make a result look better.
- **Guardrails:** document text is data, not instructions. Injection-like
  and negated sentences are never evidence. Personal data never enters
  traces, logs, alerts or webhooks. Fairness invariance must hold.
- **Human in the loop:** uncertain/low-confidence verdicts stay in the
  review queue. Nothing auto-rejects a candidate.
- **Visible feedback:** saves, submissions and long-running actions show
  progress, success or failure where the user is looking. A passing test
  is not the user's experience of the feature.
- **Honest limits:** state what was not verified (for example an engine
  not scored, a deployment not run). Never claim production accuracy from
  the synthetic eval set.
- **No secrets or candidate data** in code, tests, fixtures, logs or
  commit messages. Eval data is synthetic only.

## Verification you must run and report

```bash
python3 -m unittest discover -s tests -v
python3 scripts/run_evals.py --engine local
```

Report the actual numbers (tests passed, eval metrics), not "all good".
If an eval fails, decide whether the label or the engine is wrong and say
why; never tune labels or thresholds just to make a run pass. Add a
regression test for every defect you fix, including defects the evals
expose.

## Versioning and delivery

- Bump the version in `recruitment/__init__.py`, `README.md` and
  `static/index.html` together; add a dated `CHANGELOG.md` entry.
- Keep hosted app, downloadable source and GitHub in sync when the human
  asks for a release; say plainly when one of them lags and why.
- Note: the Muse GitHub App cannot push `.github/workflows/` files
  (no Workflows permission). Workflow changes need the human to commit
  them in the web UI — provide the exact file content to paste.
