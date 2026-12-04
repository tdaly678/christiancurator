#!/usr/bin/env python3
"""One page per day: move each Daily Pulse onto its edition page (Dec 3 2026).

Until now a day had two pages: /daily/YYYY-MM-DD/ (the Pulse) and
/archive/YYYY-MM-DD/ (the board). This script merges the published days:

1. Reads the Pulse from each standalone docs/daily/YYYY-MM-DD/index.html.
2. Inserts the full Pulse at the top of docs/archive/YYYY-MM-DD/index.html,
   between the CC-DAILY-PULSE markers (anchor #daily-pulse). Nothing else on
   the page is rewritten: the board, its section anchors and every article
   stay as published. A day with a jump line gets a Daily Pulse link in it.
3. A Pulse with no edition page (2026-03-21) gets one, holding the Pulse only.
4. Checks that every paragraph arrived, and only then replaces the /daily/
   page with a redirect stub (meta refresh, canonical, visible link).
5. Refreshes the previous / next line on every edition page (the old Daily
   Pulse link is dropped, and the first day links to the new 2026-03-21 page),
   re-renders the Past editions index and regenerates the sitemaps.

Dry run by default; ``--apply`` writes. Idempotent: a second run finds only
stubs under docs/daily/ and changes nothing.

    .venv/bin/python scripts/merge_pulse_into_editions.py            # report
    .venv/bin/python scripts/merge_pulse_into_editions.py --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jinja2 import Environment, FileSystemLoader  # noqa: E402

import frontend  # noqa: E402
from frontend.bylines import register_filters as register_byline_filters
from curator.original_titles import byline_title  # noqa: E402
from frontend import pulse_block as pb  # noqa: E402
from frontend.archive_sections import PULSE_JUMP  # noqa: E402
from frontend.edition_head import apply_edition_head  # noqa: E402
from frontend.site_skin import apply_chrome  # noqa: E402

JUMP_LABEL = '<span class="cc-arch-jump-label">On this page</span>'


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    env.filters["pub_title"] = byline_title
    env.filters["format_author_links"] = lambda author, voices, cls="": author
    register_byline_filters(env)
    return env


def daily_days() -> list[str]:
    root = frontend.DAILY_DIR
    return sorted(p.name for p in root.iterdir()
                  if p.is_dir() and len(p.name) == 10 and (p / "index.html").exists())


def pulse_only_page(day: str, block: str) -> str:
    """An edition page for a day that has a Pulse and no board."""
    html = _env().get_template("archive_template.html").render(
        articles=[], yesterday_articles=[], pairings=[],
        date_iso=day, date_display=frontend._slug_to_display(day),
        prev_date_iso=None, prev_date_display=None,
        pulse_html=block, voices_by_name={}, sections_html="",
        day_nav_html=frontend.archive_day_nav(day, None, None))
    return apply_edition_head(apply_chrome(html), day)


def add_jump_link(page: str) -> str:
    if PULSE_JUMP in page or JUMP_LABEL not in page:
        return page
    return page.replace(JUMP_LABEL, JUMP_LABEL + "\n" + PULSE_JUMP, 1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    args = ap.parse_args(argv)

    merged, created, already, lost, problems = [], [], [], [], []
    for day in daily_days():
        daily_path = frontend.DAILY_DIR / day / "index.html"
        daily_html = daily_path.read_text(encoding="utf-8")
        if pb.is_daily_stub(daily_html):
            already.append(day)
            continue
        pulse = pb.extract_pulse(daily_html)
        if not pulse:
            # 2026-11-29 was published one letter per paragraph with the repeats
            # removed, so its text cannot be read back. The day stays board only
            # and the old address still redirects to the edition page.
            if (frontend.ARCHIVE_DIR / day / "index.html").exists():
                lost.append(day)
                if args.apply:
                    daily_path.write_text(pb.daily_redirect_stub(day, pulse=False), encoding="utf-8")
            else:
                problems.append(f"{day}: no Pulse text and no edition page; left as it is")
            continue
        block = pb.render_pulse_block(pulse["paragraphs_html"], day,
                                      related_days=pulse["related_days"],
                                      matched_topics=pulse["matched_topics"])
        edition_path = frontend.ARCHIVE_DIR / day / "index.html"
        if edition_path.exists():
            before = edition_path.read_text(encoding="utf-8")
            after = apply_edition_head(add_jump_link(pb.insert_pulse_block(before, block)), day)
            is_new = False
        else:
            before = ""
            after = pulse_only_page(day, block)
            is_new = True

        # Every paragraph must be on the edition page before the old page goes.
        landed = pb.extract_pulse(after)
        want = [pb.pulse_without_dashes(pb.retarget_pulse_links(p)) for p in pulse["paragraphs_html"]]
        if not landed or landed["paragraphs_html"] != want:
            problems.append(f"{day}: the Pulse did not land on the edition page; nothing written")
            continue
        # Taking the block (and the jump link) back out must give the published page.
        if not is_new and pb.PULSE_START not in before:
            undone = after.replace(f"\n\n    {block}\n", "", 1).replace(JUMP_LABEL + "\n" + PULSE_JUMP, JUMP_LABEL, 1)
            # The title and description follow the Pulse; the body must be as published.
            if undone.split("</head>", 1)[-1] != before.split("</head>", 1)[-1]:
                problems.append(f"{day}: the edition page changed outside the Pulse block; nothing written")
                continue

        (created if is_new else merged).append(day)
        if args.apply:
            edition_path.parent.mkdir(parents=True, exist_ok=True)
            edition_path.write_text(after, encoding="utf-8")
            daily_path.write_text(pb.daily_redirect_stub(day), encoding="utf-8")

    nav_changed = []
    if args.apply:
        days = frontend.archive_day_isos()
        nav_changed = [d for d in days if frontend.refresh_archive_day_nav(d, days)]
        frontend.render_archive_index(_env())
        frontend.regenerate_sitemap()

    editions = frontend.archive_day_isos()
    with_pulse = [d for d in editions if frontend.edition_has_pulse(d)]
    verb = "Merged" if args.apply else "Would merge"
    print(f"{verb} the Pulse into {len(merged)} existing edition page(s); "
          f"{'created' if args.apply else 'would create'} {len(created)} Pulse-only page(s): {', '.join(created) or 'none'}")
    print(f"Already redirect stubs: {len(already)}")
    print(f"Pulse text unreadable, redirected with no Pulse: {', '.join(lost) or 'none'}")
    if args.apply:
        print(f"Day nav refreshed on {len(nav_changed)} edition page(s)")
        print(f"Edition pages: {len(editions)}   with a Pulse: {len(with_pulse)}   "
              f"board only: {len(editions) - len(with_pulse)}")
    for line in problems:
        print("PROBLEM " + line)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
