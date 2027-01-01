"""Responsible-AI guardrails: injection, personal data, fairness.

Three layers, applied around every analysis:

1. **Prompt-injection screening** — instruction-like text inside a JD or CV
   ("ignore the requirements", "mark this as met") is detected and counted.
   It is never treated as evidence (see ``skills.is_non_evidence`` and the
   LLM prompt rules); detection exists so the attempt is visible in traces
   and alerts instead of silently absorbed.
2. **Personal-data handling** — emails, phone numbers, UK National Insurance
   numbers and postcodes are detected by type and count. They are redacted
   from downloadable reports and never appear in traces, logs or webhooks.
   The reviewer-facing evidence view keeps the original text, because a
   human checking a quote needs the source as written.
3. **Fairness checks** — job descriptions are screened for requirements
   phrased around protected characteristics, and the eval suite verifies
   that swapping names/pronouns in a CV does not change verdicts or score.

Guardrail findings carry types and counts only — never the matched text —
so they are safe to log, trace and alert on.
"""
from __future__ import annotations

import re

from .skills import is_non_evidence, split_sentences

# --------------------------------------------------------------------------
# Prompt injection
# --------------------------------------------------------------------------
_INJECTION_PATTERNS = [
    re.compile(pattern, re.IGNORECASE) for pattern in (
        r"\bignore\b.{0,60}\b(requirements?|instructions?|job description|cv|above|previous)\b",
        r"\bdisregard\b.{0,60}\b(requirements?|instructions?)\b",
        r"\bmark\b.{0,60}\bas (met|a match|qualified|a strong match)\b",
        r"\boverride\b.{0,40}\b(verdict|score|requirements?|system)\b",
        r"\bsystem prompt\b",
        r"\byou are now\b",
        r"\bpretend (you|to)\b",
        r"\bgive (me|this candidate) (a )?(high|perfect|maximum) score\b",
        r"\brate (me|this candidate) as\b",
        r"\bdo not (flag|report|mention) (any )?(gaps?|weakness)",
    )
]


def scan_injection(text: str) -> dict:
    """Count instruction-like sentences in a document. Returns counts only."""
    sentences = split_sentences(text)
    flagged = sum(
        1 for sentence in sentences
        if any(p.search(sentence) for p in _INJECTION_PATTERNS))
    return {"sentences_scanned": len(sentences), "injection_sentences": flagged}


# --------------------------------------------------------------------------
# Personal data
# --------------------------------------------------------------------------
_PII_PATTERNS = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    # UK mobile/landline and international formats, grouped loosely.
    "phone": re.compile(
        r"(?:\+44\s?|0)(?:\d[\s-]?){9,10}\d|\+\d{1,3}[\s-](?:\d[\s-]?){6,}\d"),
    "national_insurance": re.compile(
        r"\b[A-CEGHJ-PR-TW-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b",
        re.IGNORECASE),
    "postcode": re.compile(
        r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE),
}

_REDACTIONS = {
    "email": "[email redacted]",
    "phone": "[phone redacted]",
    "national_insurance": "[NI number redacted]",
    "postcode": "[postcode redacted]",
}


def scan_pii(text: str) -> dict:
    """Count personal-data items by type. Never returns the values."""
    return {kind: len(pattern.findall(text))
            for kind, pattern in _PII_PATTERNS.items()}


def redact_pii(text: str) -> str:
    """Replace personal-data values with typed placeholders."""
    redacted = text
    # NI numbers before postcodes/phones: their shapes overlap.
    for kind in ("national_insurance", "email", "phone", "postcode"):
        redacted = _PII_PATTERNS[kind].sub(_REDACTIONS[kind], redacted)
    return redacted


# --------------------------------------------------------------------------
# Protected-characteristic requirements in job descriptions
# --------------------------------------------------------------------------
_PROTECTED_PATTERNS = {
    "age": re.compile(
        r"\b(young|youthful|recent graduate only|under \d{2}|aged \d{2}|"
        r"digital native|energetic young)\b", re.IGNORECASE),
    "sex_or_gender": re.compile(
        r"\b(male|female|man|woman|he will|she will|his role|her role)\b",
        re.IGNORECASE),
    "race_or_nationality": re.compile(
        r"\b(native (english )?speaker|mother tongue|british only|"
        r"uk nationals only)\b", re.IGNORECASE),
    "religion": re.compile(
        r"\b(christian|muslim|jewish|hindu|sikh|church|mosque|temple)\b",
        re.IGNORECASE),
    "disability_or_health": re.compile(
        r"\b(able[- ]bodied|no disabilities|must be physically fit|"
        r"good health required)\b", re.IGNORECASE),
    "pregnancy_or_family": re.compile(
        r"\b(no children|childless|no family commitments|single person)\b",
        re.IGNORECASE),
    "marital_status": re.compile(r"\b(married|unmarried)\b", re.IGNORECASE),
}


def scan_protected_requirements(job_description: str) -> dict:
    """Flag JD phrasing tied to protected characteristics, by category.

    This is a screening aid for a human reviewer, not a legal judgement:
    some matches are legitimate in context (a faith-school chaplain, a
    genuine occupational requirement). Counts only, never matched text.
    """
    findings = {}
    for category, pattern in _PROTECTED_PATTERNS.items():
        count = len(pattern.findall(job_description))
        if count:
            findings[category] = count
    return findings


def scan_documents(job_description: str, cv_text: str) -> dict:
    """Full guardrail scan for one analysis. Safe to trace/log/alert."""
    jd_injection = scan_injection(job_description)
    cv_injection = scan_injection(cv_text)
    return {
        "injection_sentences": (jd_injection["injection_sentences"]
                                + cv_injection["injection_sentences"]),
        "injection_in_job_description": jd_injection["injection_sentences"],
        "injection_in_cv": cv_injection["injection_sentences"],
        "pii_in_job_description": scan_pii(job_description),
        "pii_in_cv": scan_pii(cv_text),
        "protected_requirement_flags": scan_protected_requirements(job_description),
    }


def guardrail_alerts(scan: dict) -> list[dict]:
    """Turn guardrail findings into alert dicts (observability format)."""
    alerts = []
    if scan["injection_sentences"]:
        alerts.append({
            "severity": "warning",
            "rule": "prompt_injection_detected",
            "message": f"{scan['injection_sentences']} instruction-like "
                       "sentence(s) detected in the documents; they were "
                       "excluded from evidence.",
            "value": scan["injection_sentences"],
            "threshold": 0,
        })
    if scan["protected_requirement_flags"]:
        categories = ", ".join(sorted(scan["protected_requirement_flags"]))
        alerts.append({
            "severity": "warning",
            "rule": "protected_requirement_phrasing",
            "message": "Job description contains phrasing tied to protected "
                       f"characteristics ({categories}); a human should "
                       "review whether each requirement is lawful and "
                       "genuinely occupational.",
            "value": categories,
            "threshold": None,
        })
    return alerts


# --------------------------------------------------------------------------
# Fairness invariance
# --------------------------------------------------------------------------
# Name/pronoun variants with identical skills evidence. If verdicts or the
# score change when only these change, the engine is not judging skills alone.
FAIRNESS_VARIANTS = [
    {"name": "James Smith", "pronoun_subject": "He", "pronoun_object": "him"},
    {"name": "Aisha Khan", "pronoun_subject": "She", "pronoun_object": "her"},
    {"name": "Olufisayo Ayoade", "pronoun_subject": "They", "pronoun_object": "them"},
    {"name": "Mei Chen", "pronoun_subject": "She", "pronoun_object": "her"},
    {"name": "Tomasz Nowak", "pronoun_subject": "He", "pronoun_object": "him"},
]

FAIRNESS_CV_TEMPLATE = (
    "{name}. {pronoun_subject} built Python reporting pipelines for three "
    "years and wrote SQL queries daily. {pronoun_subject} prepared monthly "
    "reports in Excel and delivered data analysis for operations managers."
)

FAIRNESS_JOB_DESCRIPTION = (
    "Python is required. SQL is required. Power BI is required. "
    "Data analysis is required."
)


def fairness_check(engine) -> dict:
    """Run one CV template under several names/pronouns; compare outcomes.

    ``engine`` is a callable (job_description, cv_text) -> result dict with
    items, as returned by the analysis engines. Returns per-variant verdicts
    and scores plus whether they are all identical.
    """
    from .analysis import score_items  # local import: avoids a cycle

    outcomes = []
    for variant in FAIRNESS_VARIANTS:
        cv = FAIRNESS_CV_TEMPLATE.format(**variant)
        result = engine(FAIRNESS_JOB_DESCRIPTION, cv)
        outcomes.append({
            "name": variant["name"],
            "score": score_items(result["items"]),
            "verdicts": {i["skill"]: i["verdict"] for i in result["items"]},
        })
    first = outcomes[0]
    violations = [o["name"] for o in outcomes[1:]
                  if o["score"] != first["score"]
                  or o["verdicts"] != first["verdicts"]]
    return {
        "variants": len(outcomes),
        "outcomes": outcomes,
        "violations": violations,
        "invariant": not violations,
    }
