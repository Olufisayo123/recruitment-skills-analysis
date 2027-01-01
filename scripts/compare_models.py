#!/usr/bin/env python3
"""Compare engines/models on the labelled eval set before switching.

    # Local engine vs the configured LLM
    LLM_API_KEY=... python3 scripts/compare_models.py

    # Two LLM models (same provider/key, different LLM_MODEL values)
    LLM_API_KEY=... LLM_MODEL=gpt-4o-mini LLM_MODEL_B=gpt-4o \
        python3 scripts/compare_models.py

Writes a Markdown comparison and exits non-zero if the candidate engine
misses a pass mark or regresses accuracy/gap-recall versus the baseline.
Without an API key it compares the local engine against itself as a smoke
test and says so — that is not a model comparison.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recruitment.analysis import analyse_locally, analyse_with_llm, llm_configured  # noqa: E402
from recruitment.evals import check_thresholds, evaluate, load_dataset  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
METRICS = ["accuracy", "macro_f1", "gap_precision", "gap_recall",
           "quote_verification_rate", "unsupported_claim_rate",
           "human_review_rate", "fairness_violations",
           "mean_latency_ms", "total_estimated_cost_usd"]


def run_with_model(dataset, model: str | None):
    """Evaluate the LLM engine under a specific LLM_MODEL value."""
    if model is None:
        return evaluate(dataset, engine="local")
    previous = os.environ.get("LLM_MODEL")
    os.environ["LLM_MODEL"] = model
    try:
        # evaluate() resolves the engine by name; call the LLM path directly
        # by temporarily treating it as the configured engine.
        from recruitment import evals as evals_module
        original = evals_module.analyse_with_llm
        evals_module.analyse_with_llm = analyse_with_llm
        try:
            return evaluate(dataset, engine="llm")
        finally:
            evals_module.analyse_with_llm = original
    finally:
        if previous is None:
            os.environ.pop("LLM_MODEL", None)
        else:
            os.environ["LLM_MODEL"] = previous


def main() -> int:
    dataset = load_dataset(ROOT / "evals" / "dataset.json")
    model_a = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    model_b = os.environ.get("LLM_MODEL_B", "")

    if llm_configured() and model_b:
        baseline_label, candidate_label = f"llm:{model_a}", f"llm:{model_b}"
        baseline = run_with_model(dataset, model_a)
        candidate = run_with_model(dataset, model_b)
    elif llm_configured():
        baseline_label, candidate_label = "local", f"llm:{model_a}"
        baseline = run_with_model(dataset, None)
        candidate = run_with_model(dataset, model_a)
    else:
        print("No LLM_API_KEY configured: comparing local engine against "
              "itself as a smoke test only. Set a key for a real comparison.")
        baseline_label = candidate_label = "local"
        baseline = run_with_model(dataset, None)
        candidate = run_with_model(dataset, None)

    lines = [
        "# Engine/model comparison", "",
        f"| Metric | {baseline_label} (baseline) | {candidate_label} (candidate) |",
        "|---|---:|---:|",
    ]
    for metric in METRICS:
        lines.append(f"| {metric} | {baseline['metrics'][metric]} | "
                     f"{candidate['metrics'][metric]} |")
    failures = check_thresholds(candidate)
    regressions = [
        metric for metric in ("accuracy", "gap_recall")
        if candidate["metrics"][metric] < baseline["metrics"][metric]]
    lines += ["", f"Candidate pass-mark failures: {failures or 'none'}",
              f"Regressions vs baseline: {regressions or 'none'}"]
    report = "\n".join(lines) + "\n"
    print(report)
    (ROOT / "evals" / "model-comparison.md").write_text(report, encoding="utf-8")
    return 1 if failures or regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())
