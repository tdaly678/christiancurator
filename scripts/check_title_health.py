#!/usr/bin/env python3
"""Fail the run when title rewriting stalled; warn when the top of the page looks raw.

Runs after the commit (like check_ai_health.py), so the site still publishes,
but a non-zero exit marks the run failed and GitHub emails the repo owner.
Added Dec 10 2026, after the third report that rewriting "broke" reached Tom
before it reached the run log. Rules and thresholds: curator/title_health.py.

With CC_REWRITE_TITLES=1 it exits 1 when docs/title_rewrite_health.json is
missing or not from this run, when no title was sent, when the accepted share
of sent titles is under FAIL_ACCEPTED_RATE, or when calls failed and none was
accepted. It prints a ::warning (exit 0) when the Lead shows a raw publisher
title, or when under WARN_VISIBLE_OK_SHARE of the visible headlines show a
rewrite or a title kept by design. Without the flag it checks nothing.

    python3 scripts/check_title_health.py [--path FILE] [--force]
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator.title_health import evaluate, visible_summary_line  # noqa: E402

REPORT = ROOT / "docs" / "title_rewrite_health.json"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=REPORT)
    parser.add_argument("--force", action="store_true",
                        help="check even when CC_REWRITE_TITLES is not 1")
    args = parser.parse_args(argv)

    if not args.force and os.environ.get("CC_REWRITE_TITLES", "").strip() != "1":
        print("Title rewriting is off (CC_REWRITE_TITLES is not 1); nothing to check.")
        return 0

    report = None
    if args.path.exists():
        try:
            report = json.loads(args.path.read_text(encoding="utf-8"))
        except ValueError:
            print(f"::error title=Title rewrites::{args.path.name} is not valid JSON.")
            return 1
        print(json.dumps({k: v for k, v in report.items() if k != "visible"}, indent=2))
        if report.get("visible"):
            print(visible_summary_line(report["visible"]))
            for row in report["visible"].get("not_rewritten") or []:
                print("    {slot}: {status}{reason}: {title}".format(
                    slot=row.get("slot"), status=row.get("status"), title=row.get("title"),
                    reason=f" ({row['reason']})" if row.get("reason") else ""))

    failures, warnings = evaluate(report)
    for line in warnings:
        print(f"::warning title=Visible headlines::{line}")
    for line in failures:
        print(f"::error title=Title rewrites::{line}")
    if failures:
        print("Title rewriting stalled. The site published with publisher titles.")
        return 1
    print("Title health OK." if not warnings else "Title rewriting ran; see the warnings above.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
