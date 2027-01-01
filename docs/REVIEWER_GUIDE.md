# Reviewer feedback guide

For recruiting a small number of real reviewers (recruiters, hiring
managers, careers advisers) to evaluate the system before wider use.
Feedback is captured in the app under each report ("Reviewer feedback":
1–5 rating, role, comment) and summarised in the AI Monitor.

## Who to ask

- 3–5 people who actually screen CVs. Diversity of role matters more than
  volume: at least one recruiter and one hiring manager if possible.
- Tell them plainly: this is decision support being evaluated, their
  feedback rates the *report*, and nothing they see affects a real
  candidate. Use synthetic or consented CVs only — never send a real
  candidate's CV to a reviewer without that candidate's consent.

## Session script (20 minutes)

1. Give the reviewer one job description and two CVs (one strong, one
   mixed). Ask them to skim both CVs first and note their own shortlist
   judgement before seeing the report.
2. Run the analysis together. Ask them to check three verdicts against the
   quoted evidence: is the quote real, and does it support the verdict?
3. Work the review queue: confirm or override each flagged item and say
   why out loud.
4. Ask the five questions below, then have them submit the in-app rating.

## Questions

1. Did any verdict surprise you? Was the evidence quote convincing?
2. Did the report miss a strength or a gap you spotted?
3. Would the interview probes help you test the gaps?
4. Did anything feel unfair or based on something other than skills?
5. Would you trust this to prepare a shortlist discussion? What would
   need to change first?

## Recording and acting on feedback

- Ratings and comments land in the `feedback` table and AI Monitor
  (count + average rating); review-queue overrides feed the
  reviewer-agreement accuracy measure.
- Log themes, not just scores: a repeated "missed transferable skill"
  theme becomes an eval case first, then a taxonomy/prompt fix, then a
  re-run of the eval gate. Never fix from one comment alone.
- Record who reviewed (role only, no personal data needed), when, and
  what changed as a result — that record is the evidence that real users
  shaped the system.
