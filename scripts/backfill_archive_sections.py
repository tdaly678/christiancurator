"""
backfill_archive_sections.py: add the section anchors to an archive page that
was published before the daily run wrote them (Dec 2026 site refresh), and
repair the previous / next day links on every archive page.

New archive pages get their sections from the homepage layout at render time
(frontend/archive_sections.py). This script covers what is already published.

1. Sections for the day the live homepage shows (docs/index.html).
   Nothing is invented. The day's rows in docs/article_history.json are saved
   in page order (lead, subleads, each board column, The Debate, Worth Your
   Time, Watch and Listen, Research & Data), and the homepage marks where each
   section starts, so each section is the run of rows from its first homepage
   headline to the next section's. The script stops if any homepage headline
   falls outside its run. Bylines come from that day's archive meta.json.
   Only the CC-ARCHIVE-SECTIONS block and two heading ids are written; the
   article lists already on the page are not touched.

2. --day-nav: rewrite the previous / all archives / next block on every
   archive page (frontend.refresh_archive_day_nav). Until Dec 2026 no page
   ever received its "next day" link.

    python scripts/backfill_archive_sections.py                 # dry run
    python scripts/backfill_archive_sections.py --apply
    python scripts/backfill_archive_sections.py --day-nav --apply
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = REPO_ROOT / "docs"
sys.path.insert(0, str(REPO_ROOT))

import frontend  # noqa: E402
from frontend.archive_sections import (BOARD_ANCHORS, SECTIONS_RE, SECTIONS_START, TOP_ANCHOR,  # noqa: E402
                                       WATCH_LISTEN_ANCHOR, WORTH_YOUR_TIME_ANCHOR,
                                       YESTERDAY_ANCHOR, render_sections)
from frontend.layout import BOARD_COLUMNS  # noqa: E402

# Homepage data-pos values in page order -> (anchor id, label); None = not a section here.
POSITIONS = [(f"board_{key}", (BOARD_ANCHORS[key], label)) for key, label in BOARD_COLUMNS] + [
    ("debate", None),
    ("worth_your_time", (WORTH_YOUR_TIME_ANCHOR, "Worth Your Time")),
    ("watch_listen", (WATCH_LISTEN_ANCHOR, "Watch and Listen")),
    ("research", None),
]
_HOME_LINK_RE = re.compile(r'<a href="([^"]+)" class="[^"]*" target="_blank" rel="noopener" data-pos="([^"]+)"')


def homepage_day(home: str) -> str:
    m = re.search(r'class="cc-more" href="/archive/(\d{4}-\d{2}-\d{2})/', home)
    return m.group(1) if m else ""


def sections_for_day(day: str, home: str, history: list[dict], meta: dict) -> list[dict]:
    """Rebuild the day's sections from history rows. Raises ValueError if unsure."""
    rows = [r for r in history if r.get("date_shown") == day]
    index = {r["url"]: i for i, r in enumerate(rows)}
    by_pos: dict[str, list[int]] = {}
    for url, pos in _HOME_LINK_RE.findall(home):
        if url in index:
            by_pos.setdefault(pos, []).append(index[url])
    starts = [(pos, min(by_pos[pos])) for pos, _ in POSITIONS if by_pos.get(pos)]
    if [i for _, i in starts] != sorted(i for _, i in starts):
        raise ValueError("history rows are not in homepage section order")
    authors = {a["url"]: a.get("author", "") for a in meta.get("articles", [])}
    labels = dict(POSITIONS)
    out = []
    for n, (pos, start) in enumerate(starts):
        end = starts[n + 1][1] if n + 1 < len(starts) else len(rows)
        if any(not start <= i < end for i in by_pos[pos]):
            raise ValueError(f"a homepage {pos} headline falls outside its run of history rows")
        if not labels[pos]:
            continue
        anchor, label = labels[pos]
        out.append({"id": anchor, "label": label, "articles": [
            {"url": r["url"], "title": r.get("title", ""), "original_title": r.get("original_title", ""),
             "source_name": r.get("source_name", ""), "author": authors.get(r["url"], "")}
            for r in rows[start:end]]})
    return out


def inject(page: str, block: str) -> str:
    """Put the block on the page (replace in place, else before the day-before list)."""
    if SECTIONS_START in page:
        page = SECTIONS_RE.sub(lambda m: block, page, count=1)
    else:
        for marker in ("<!-- Yesterday's digest -->", '<div class="cc-yesterday-heading"',
                       '<div class="cc-digest-nav">'):
            if marker in page:
                page = page.replace(marker, block + "\n\n    " + marker, 1)
                break
        else:
            raise ValueError("no place found for the sections block")
    page = page.replace('<div class="cc-day-heading">', f'<div class="cc-day-heading" id="{TOP_ANCHOR}">', 1)
    page = page.replace('<div class="cc-yesterday-heading">',
                        f'<div class="cc-yesterday-heading" id="{YESTERDAY_ANCHOR}">', 1)
    return page


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the changes")
    ap.add_argument("--day-nav", action="store_true", help="repair the day nav on every archive page instead")
    args = ap.parse_args(argv)

    if args.day_nav:
        days = frontend.archive_day_isos()
        changed = [d for d in days if frontend.refresh_archive_day_nav(d, days, write=args.apply)]
        print(f"{'Updated' if args.apply else 'Would update'} the day nav on {len(changed)} of {len(days)} archive pages")
        return 0

    home = (DOCS / "index.html").read_text(encoding="utf-8")
    day = homepage_day(home)
    page_path = DOCS / "archive" / day / "index.html"
    if not day or not page_path.exists():
        print("The homepage does not name an archive day that is published; nothing to do.")
        return 1
    history = json.loads((DOCS / "article_history.json").read_text(encoding="utf-8"))
    meta_path = page_path.parent / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    try:
        sections = sections_for_day(day, home, history, meta)
    except ValueError as e:
        print(f"Stopped, nothing written: {e}")
        return 1
    for s in sections:
        print(f"  #{s['id']}: {len(s['articles'])} headlines")
    page = page_path.read_text(encoding="utf-8")
    new = inject(page, render_sections(sections, frontend.load_voices_by_name()))
    if new == page:
        print(f"{page_path.relative_to(REPO_ROOT)} is already current")
    elif args.apply:
        page_path.write_text(new, encoding="utf-8")
        print(f"Wrote sections to {page_path.relative_to(REPO_ROOT)}")
    else:
        print(f"Dry run: would write sections to {page_path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
