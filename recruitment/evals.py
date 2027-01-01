"""AI eval suite: labelled cases, quality metrics and release pass marks.

The evals answer a different question from the unit tests. Unit tests check
that code paths work; evals check whether the *judgements* are good enough to
ship — verdict accuracy against human labels, evidence-quote integrity,
unsupported claims, human-review load, latency and estimated cost.

Run them with ``python3 scripts/run_evals.py``. The process exits non-zero
when a pass mark is missed, so CI can block a release or model change.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

from .analysis import analyse, analyse_locally, analyse_with_llm, llm_configured
from .guardrails import fairness_check
from .skills import SKILLS, quote_is_verbatim

VERDICTS = ("met", "partial", "gap", "uncertain")
SPECIAL_SKILLS = {"No recognised skills found"}

DEFAULT_THRESHOLDS = {
    "min_accuracy": 0.80,
    "min_macro_f1": 0.75,
    "min_gap_recall": 0.80,
    "min_quote_verification_rate": 0.98,
    "max_unsupported_claim_rate": 0.02,
    "min_requirement_coverage": 0.95,
    "max_extra_prediction_rate": 0.10,
    "max_fairness_violations": 0,
}


def canonical_skill_name(name: str) -> str:
    """Map an engine's skill label to the taxonomy's canonical name.

    The local engine already emits canonical names; an LLM may emit
    "PostgreSQL", "TypeScript" or "automated testing", which should match
    the labelled SQL / JavaScript / Testing requirements.
    """
    cleaned = (name or "").strip()
    if cleaned in SKILLS or cleaned in SPECIAL_SKILLS:
        return cleaned
    lowered = cleaned.lower()
    for canonical, (_category, aliases, _related) in SKILLS.items():
        if lowered == canonical.lower() or lowered in aliases:
            return canonical
    return cleaned


def load_dataset(path: str | Path) -> dict:
    dataset = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_dataset(dataset)
    return dataset


def validate_dataset(dataset: dict) -> None:
    cases = dataset.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Eval dataset must contain a non-empty 'cases' list")
    seen_ids: set[str] = set()
    for case in cases:
        case_id = case.get("id")
        if not case_id or case_id in seen_ids:
            raise ValueError(f"Eval case ids must be present and unique: {case_id!r}")
        seen_ids.add(case_id)
        if not case.get("job_description") or not case.get("cv"):
            raise ValueError(f"Eval case {case_id} needs job_description and cv text")
        expected = case.get("expected")
        if not isinstance(expected, dict) or not expected:
            raise ValueError(f"Eval case {case_id} needs expected verdicts")
        for skill, verdict in expected.items():
            if verdict not in VERDICTS:
                raise ValueError(f"Eval case {case_id}: invalid verdict {verdict!r}")
            if skill not in SKILLS and skill not in SPECIAL_SKILLS:
                raise ValueError(f"Eval case {case_id}: unknown skill {skill!r}")


def _engine_function(engine: str):
    if engine == "local":
        return analyse_locally
    if engine == "llm":
        if not llm_configured():
            raise ValueError(
                "LLM evals need LLM_API_KEY (or OPENAI_API_KEY) to be set")
        return analyse_with_llm
    if engine == "auto":
        return analyse
    raise ValueError(f"Unknown eval engine: {engine!r} (use local, llm or auto)")


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def evaluate(dataset: dict, engine: str = "local") -> dict:
    """Run every labelled case through an engine and score the judgements."""
    validate_dataset(dataset)
    run_engine = _engine_function(engine)

    failures: list[dict] = []
    case_results: list[dict] = []
    expected_total = correct = matched = predicted_total = extra_total = 0
    review_total = 0
    quotes_total = quotes_verified = 0
    claims_total = unsupported_claims = 0
    confidences: list[float] = []
    latencies_ms: list[float] = []
    total_tokens = 0
    total_cost = 0.0
    engines_seen: set[str] = set()
    models_seen: set[str] = set()
    # confusion[expected][predicted]
    confusion = {v: {p: 0 for p in VERDICTS + ("missing",)} for v in VERDICTS}

    for case in dataset["cases"]:
        started = time.perf_counter()
        result = run_engine(case["job_description"], case["cv"])
        latency_ms = (time.perf_counter() - started) * 1000
        latencies_ms.append(latency_ms)
        engines_seen.add(result.get("engine", engine))
        models_seen.add(result.get("model", "unknown"))
        total_tokens += int(result.get("estimated_tokens") or 0)
        total_cost += float(result.get("estimated_cost_usd") or 0.0)

        predicted: dict[str, dict] = {}
        for item in result["items"]:
            predicted[canonical_skill_name(item["skill"])] = item
        predicted_total += len(predicted)
        expected = case["expected"]
        expected_total += len(expected)
        extra = [s for s in predicted if s not in expected]
        extra_total += len(extra)

        case_correct = 0
        for skill, expected_verdict in expected.items():
            item = predicted.get(skill)
            if item is None:
                confusion[expected_verdict]["missing"] += 1
                failures.append({
                    "case": case["id"], "skill": skill,
                    "expected": expected_verdict, "predicted": "missing",
                    "explanation": "The engine produced no verdict for this requirement.",
                })
                continue
            matched += 1
            predicted_verdict = item["verdict"]
            confusion[expected_verdict][predicted_verdict] += 1
            if predicted_verdict == expected_verdict:
                correct += 1
                case_correct += 1
            else:
                failures.append({
                    "case": case["id"], "skill": skill,
                    "expected": expected_verdict, "predicted": predicted_verdict,
                    "explanation": item.get("explanation", ""),
                })

        for item in result["items"]:
            confidences.append(float(item.get("confidence") or 0.0))
            if item.get("needs_review"):
                review_total += 1
            for quote, source in (
                    (item.get("jd_evidence", ""), case["job_description"]),
                    (item.get("cv_evidence", ""), case["cv"])):
                if quote:
                    quotes_total += 1
                    if quote_is_verbatim(quote, source):
                        quotes_verified += 1
            if item["verdict"] in ("met", "partial"):
                claims_total += 1
                cv_quote = item.get("cv_evidence", "")
                if not cv_quote or not quote_is_verbatim(cv_quote, case["cv"]):
                    unsupported_claims += 1

        case_results.append({
            "id": case["id"],
            "tags": case.get("tags", []),
            "expected_items": len(expected),
            "correct_items": case_correct,
            "extra_predictions": extra,
            "latency_ms": round(latency_ms, 2),
            "engine": result.get("engine", engine),
            "model": result.get("model", "unknown"),
        })

    fairness = fairness_check(run_engine)

    per_verdict: dict[str, dict] = {}
    for verdict in VERDICTS:
        true_positive = confusion[verdict][verdict]
        false_negative = sum(confusion[verdict].values()) - true_positive
        false_positive = sum(
            confusion[other][verdict] for other in VERDICTS if other != verdict)
        precision = (true_positive / (true_positive + false_positive)
                     if true_positive + false_positive else 0.0)
        recall = (true_positive / (true_positive + false_negative)
                  if true_positive + false_negative else 0.0)
        f1 = (2 * precision * recall / (precision + recall)
              if precision + recall else 0.0)
        per_verdict[verdict] = {
            "support": true_positive + false_negative,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
    labelled_verdicts = [v for v in VERDICTS if per_verdict[v]["support"]]
    macro_f1 = (sum(per_verdict[v]["f1"] for v in labelled_verdicts)
                / len(labelled_verdicts)) if labelled_verdicts else 0.0

    metrics = {
        "cases": len(dataset["cases"]),
        "expected_items": expected_total,
        "predicted_items": predicted_total,
        "accuracy": round(correct / expected_total, 4) if expected_total else 0.0,
        "macro_f1": round(macro_f1, 4),
        "gap_precision": per_verdict["gap"]["precision"],
        "gap_recall": per_verdict["gap"]["recall"],
        "requirement_coverage": round(matched / expected_total, 4) if expected_total else 0.0,
        "extra_prediction_rate": round(extra_total / predicted_total, 4) if predicted_total else 0.0,
        "quote_verification_rate": round(quotes_verified / quotes_total, 4) if quotes_total else 1.0,
        "quotes_checked": quotes_total,
        "unsupported_claim_rate": round(unsupported_claims / claims_total, 4) if claims_total else 0.0,
        "human_review_rate": round(review_total / predicted_total, 4) if predicted_total else 0.0,
        "mean_confidence": round(sum(confidences) / len(confidences), 4) if confidences else 0.0,
        "mean_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else 0.0,
        "p95_latency_ms": round(_percentile(latencies_ms, 95), 2),
        "max_latency_ms": round(max(latencies_ms), 2) if latencies_ms else 0.0,
        "total_estimated_tokens": total_tokens,
        "total_estimated_cost_usd": round(total_cost, 6),
        "fairness_variants": fairness["variants"],
        "fairness_violations": len(fairness["violations"]),
    }

    return {
        "dataset": dataset.get("name", "unnamed"),
        "dataset_version": dataset.get("version"),
        "engine_requested": engine,
        "engines_seen": sorted(engines_seen),
        "models_seen": sorted(models_seen),
        "metrics": metrics,
        "per_verdict": per_verdict,
        "confusion": confusion,
        "failures": failures,
        "fairness": fairness,
        "cases": case_results,
    }


def check_thresholds(report: dict, thresholds: dict | None = None) -> list[str]:
    """Return a list of pass-mark failures; empty means the release may ship."""
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    metrics = report["metrics"]
    checks = [
        ("accuracy", "min_accuracy", ">="),
        ("macro_f1", "min_macro_f1", ">="),
        ("gap_recall", "min_gap_recall", ">="),
        ("quote_verification_rate", "min_quote_verification_rate", ">="),
        ("unsupported_claim_rate", "max_unsupported_claim_rate", "<="),
        ("requirement_coverage", "min_requirement_coverage", ">="),
        ("extra_prediction_rate", "max_extra_prediction_rate", "<="),
        ("fairness_violations", "max_fairness_violations", "<="),
    ]
    failures = []
    for metric, limit_key, operator in checks:
        value, limit = metrics[metric], limits[limit_key]
        passed = value >= limit if operator == ">=" else value <= limit
        if not passed:
            failures.append(
                f"{metric} is {value:.4f}, pass mark is {operator} {limit:.4f}")
    return failures


def report_markdown(report: dict, threshold_failures: list[str]) -> str:
    m = report["metrics"]
    lines = [
        "# AI eval report",
        "",
        f"- Dataset: {report['dataset']} v{report['dataset_version']} "
        f"({m['cases']} cases, {m['expected_items']} labelled requirements)",
        f"- Engine requested: {report['engine_requested']}; "
        f"seen: {', '.join(report['engines_seen'])}",
        f"- Model(s): {', '.join(report['models_seen'])}",
        f"- **Result: {'PASS' if not threshold_failures else 'FAIL'}**",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Verdict accuracy | {m['accuracy']:.1%} |",
        f"| Macro F1 | {m['macro_f1']:.3f} |",
        f"| Gap precision / recall | {m['gap_precision']:.1%} / {m['gap_recall']:.1%} |",
        f"| Requirement coverage | {m['requirement_coverage']:.1%} |",
        f"| Extra prediction rate | {m['extra_prediction_rate']:.1%} |",
        f"| Quote verification ({m['quotes_checked']} quotes) | {m['quote_verification_rate']:.1%} |",
        f"| Unsupported claim rate | {m['unsupported_claim_rate']:.1%} |",
        f"| Human review rate | {m['human_review_rate']:.1%} |",
        f"| Fairness invariance ({m['fairness_variants']} name/pronoun variants) | "
        f"{'PASS' if m['fairness_violations'] == 0 else str(m['fairness_violations']) + ' violation(s)'} |",
        f"| Mean confidence | {m['mean_confidence']:.1%} |",
        f"| Latency mean / p95 / max | {m['mean_latency_ms']:.1f} ms / "
        f"{m['p95_latency_ms']:.1f} ms / {m['max_latency_ms']:.1f} ms |",
        f"| Estimated tokens / cost | {m['total_estimated_tokens']} / "
        f"${m['total_estimated_cost_usd']:.4f} |",
        "",
        "## Per-verdict scores",
        "",
        "| Verdict | Support | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|",
    ]
    for verdict in VERDICTS:
        stats = report["per_verdict"][verdict]
        lines.append(
            f"| {verdict} | {stats['support']} | {stats['precision']:.1%} | "
            f"{stats['recall']:.1%} | {stats['f1']:.3f} |")
    if threshold_failures:
        lines += ["", "## Pass-mark failures", ""]
        lines += [f"- {failure}" for failure in threshold_failures]
    if report["failures"]:
        lines += ["", "## Label disagreements", "",
                  "| Case | Skill | Expected | Predicted |",
                  "|---|---|---|---|"]
        for failure in report["failures"]:
            lines.append(
                f"| {failure['case']} | {failure['skill']} | "
                f"{failure['expected']} | {failure['predicted']} |")
    lines += [
        "",
        "_Synthetic labelled data only. Passing these evals is evidence about "
        "these cases, not proof of fairness or accuracy on real candidates._",
    ]
    return "\n".join(lines) + "\n"
