# Human review checklist for agent-produced changes

Use before accepting any change an AI agent produced. Reject and log the
reason in `REJECTED_OUTPUT_LOG.md` when an item fails; "mostly fine" is
how the failures in that log happened.

## Specification and scope

- [ ] The change matches the spec/acceptance criteria it claims to meet.
- [ ] Scope is limited to the request; no silent refactors, renames or
      semantic changes to verdicts, scoring or thresholds.
- [ ] New behaviour is documented (README/CHANGELOG/module docstring).

## Evidence and guardrails

- [ ] Quotes still verified verbatim; unverifiable quotes still downgrade
      to `uncertain` and enter the review queue.
- [ ] Injection-like and negated text still excluded from evidence.
- [ ] No personal data in traces, logs, alerts, webhooks, tests or
      fixtures; report redaction still applied.
- [ ] Fairness invariance holds (eval suite) and protected-characteristic
      JD phrasing is still flagged, not acted on.
- [ ] Nothing auto-rejects a candidate; human review path intact.

## Quality evidence

- [ ] Full unit suite run and reported with numbers.
- [ ] Eval suite run; metrics compared with the previous release, not
      just "PASS". Any label/threshold change has a written justification.
- [ ] Every fixed defect has a regression test that fails without the fix.
- [ ] Failure paths exercised: LLM fallback, analysis error trace/alert,
      corrupt/oversized upload, empty documents.

## User experience

- [ ] Saves and long actions show progress and confirmation where the
      user is looking; errors beside the field; drafts survive tab switches.
- [ ] Checked in the running app, not only in tests.

## Release hygiene

- [ ] Version bumped consistently; changelog dated and honest about limits.
- [ ] Hosted app, downloadable source and GitHub states stated plainly,
      including anything that lags and why.
- [ ] No secrets, tokens or real candidate data anywhere in the change.
