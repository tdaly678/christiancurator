#!/usr/bin/env python3
"""build_topic_updated.py: keep each topic hub's "Latest addition" line current.

The rule is in frontend/topic_updated.py: a hub's date is the later of its
Article dateModified and the newest piece in its Recent Articles block. The
visible line in the hero and dateModified in the JSON-LD are set to it.

The daily run does this inside scripts/build_recent_articles.py. Run this by
hand after editing a topic page, or to check the committed pages:

    python scripts/build_topic_updated.py              # write
    python scripts/build_topic_updated.py --dry-run    # list, write nothing
    python scripts/build_topic_updated.py --check      # exit 1 when a page is stale
    python scripts/build_topic_updated.py --slug eschatology

Idempotent. Tests: tests/test_topic_updated.py
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from frontend.topic_updated import update_topic_dates  # noqa: E402

TOPICS_DIR = REPO_ROOT / "docs" / "topics"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 when a page is stale; write nothing")
    ap.add_argument("--dry-run", action="store_true", help="list the pages that would change")
    ap.add_argument("--slug", action="append", help="limit to this topic slug (repeatable)")
    ap.add_argument("--date", help="today's date, YYYY-MM-DD (default: today)")
    args = ap.parse_args(argv)

    today = date.fromisoformat(args.date) if args.date else date.today()
    write = not (args.check or args.dry_run)
    changed = update_topic_dates(TOPICS_DIR, today=today, write=write, slugs=args.slug)
    verb = "updated" if write else "stale"
    for slug in changed:
        print(f"  {verb}: {slug}")
    print(f"topic Latest addition lines: {len(changed)} {verb}")
    return 1 if (args.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
