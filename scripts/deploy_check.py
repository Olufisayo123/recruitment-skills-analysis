#!/usr/bin/env python3
"""Pre-deployment safety check. Run on the server before going live.

    APP_PASSWORD=... HOST=127.0.0.1 python3 scripts/deploy_check.py

Exits non-zero when a check fails, so it can gate a deploy script.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recruitment import __version__, db  # noqa: E402
from recruitment.analysis import llm_configured  # noqa: E402


def main() -> int:
    checks: list[tuple[str, bool, str]] = []

    host = os.environ.get("HOST", "0.0.0.0")
    checks.append((
        "Bind address",
        host == "127.0.0.1",
        f"HOST={host} — use 127.0.0.1 behind an HTTPS reverse proxy, "
        "or a private network/VPN only"))

    password = os.environ.get("APP_PASSWORD", "")
    checks.append((
        "App authentication",
        len(password) >= 12,
        "APP_PASSWORD set (>=12 chars)" if len(password) >= 12
        else "set APP_PASSWORD (>=12 chars) or authenticate at the proxy"))

    try:
        conn = db.connect()
        conn.execute("SELECT 1")
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        db_ok = {"roles", "candidates", "analyses", "trace_spans",
                 "alerts", "feedback"} <= tables
        checks.append(("Database", db_ok, f"schema present at {db.DB_PATH}"))
    except Exception as exc:  # noqa: BLE001 - report, don't crash the check
        checks.append(("Database", False, f"cannot open {db.DB_PATH}: {exc}"))

    checks.append((
        "LLM engine",
        True,
        "configured (fallback + alerts active)" if llm_configured()
        else "not configured — local taxonomy engine will run"))

    checks.append((
        "Alert webhook",
        True,
        "configured" if os.environ.get("ALERT_WEBHOOK_URL")
        else "not configured — alerts visible in AI Monitor only"))

    print(f"Recruitment Skills Analysis v{__version__} deploy check")
    failed = 0
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}")
        failed += 0 if ok else 1
    if failed:
        print(f"{failed} check(s) failed — do not expose this deployment yet.")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
