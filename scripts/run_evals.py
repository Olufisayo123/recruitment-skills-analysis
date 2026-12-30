#!/usr/bin/env python3
"""Run the AI eval suite and enforce the release pass marks.

Examples:
    python3 scripts/run_evals.py                     # local engine, CI-safe
    python3 scripts/run_evals.py --engine llm        # needs LLM_API_KEY
    python3 scripts/run_evals.py --output-json eval-report.json \
        --output-md eval-report.md

Exit code 0 means every pass mark was met; 1 means a pass mark failed and
the release/model change should be blocked; 2 means the evals could not run.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recruitment.evals import (  # noqa: E402
    DEFAULT_THRESHOLDS,
    check_thresholds,
    evaluate,
    load_dataset,
    report_markdown,
)

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(ROOT / "evals" / "dataset.json"))
    parser.add_argument("--engine", choices=("local", "llm", "auto"), default="local",
                        help="local is deterministic and CI-safe; llm evaluates the configured model")
    parser.add_argument("--output-json", help="write the full JSON report here")
    parser.add_argument("--output-md", help="write the Markdown report here")
    for key, default in DEFAULT_THRESHOLDS.items():
        parser.add_argument(f"--{key.replace('_', '-')}", type=float, default=default,
                            help=f"pass mark (default {default})")
    args = parser.parse_args(argv)

    try:
        dataset = load_dataset(args.dataset)
        report = evaluate(dataset, engine=args.engine)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Eval suite could not run: {exc}", file=sys.stderr)
        return 2

    thresholds = {key: getattr(args, key) for key in DEFAULT_THRESHOLDS}
    failures = check_thresholds(report, thresholds)
    report["thresholds"] = thresholds
    report["threshold_failures"] = failures
    report["passed"] = not failures

    markdown = report_markdown(report, failures)
    print(markdown)
    if args.output_json:
        Path(args.output_json).write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.output_md:
        Path(args.output_md).write_text(markdown, encoding="utf-8")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
