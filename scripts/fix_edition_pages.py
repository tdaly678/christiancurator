#!/usr/bin/env python3
"""Edition pages: restore Pulse punctuation and set each page's title and description.

Two steps, both limited to what they name. Dry run by default; ``--apply``
writes; ``--check`` exits 1 when a page would change. Idempotent.

1. Pulse punctuation. The Dec 3 2026 merge turned every em dash in an older
   Pulse into a comma. This step goes back to the text as first published
   (``git show <rev>:docs/daily/<day>/index.html``; the last commit that still
   held the standalone Pulse pages is the default) and runs it through
   ``pulse_block.pulse_without_dashes()``: a dash inside quotation marks is put
   back exactly as written, and every other dash becomes parentheses, a period,
   a colon or a comma as the sentence needs. Only the paragraphs inside the
   CC-DAILY-PULSE block change, and only their punctuation and the capital
   after a new period: the script refuses a page whose words differ.
   ``OVERRIDES`` holds hand corrections for sentences the rule reads badly.
2. Title and description (``frontend/edition_head.py``): "Daily Pulse, <date>:
   <topic>" with the Pulse's first sentence on a Pulse day, the lead headline
   on a board only day, and og / twitter tags to match. Only those tags change.

    .venv/bin/python scripts/fix_edition_pages.py            # report
    .venv/bin/python scripts/fix_edition_pages.py --apply
    .venv/bin/python scripts/fix_edition_pages.py --check
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import frontend  # noqa: E402
from frontend import pulse_block as pb  # noqa: E402
from frontend.edition_head import apply_edition_head, edition_head  # noqa: E402

SOURCE_REV = "b8a505457"   # last commit with the standalone /daily/ Pulse pages
BODY_RE = re.compile(r'(<div class="cc-edition-pulse-body">\n)(.*?)(\n</div>)', re.S)
DASH_RE = re.compile("[\u2014\u2013]")

# day -> [(text the rule produced, text to publish)]: sentences read by hand
# where the general rule was not the best choice.
OVERRIDES: dict[str, list[tuple[str, str]]] = {
    # Dec 3 2026 accuracy pass: the Pulse named the ERLC staff member who posted
    # the piece; the article page credits Greg Kame.
    "2026-11-12": [("Amanda Hays", "Greg Kame")],
    # Dec 18 2026: the Pulse writer misspelled The Gospel Coalition's host in a
    # link. The first published text still has the typo, so it is corrected here.
    "2026-06-01": [("thegospelcoalicion.org", "thegospelcoalition.org")],
    "2026-06-12": [("thegospelcoalicion.org", "thegospelcoalition.org")],
    "2026-08-19": [("thegospelcoalicon.org", "thegospelcoalition.org")],
    "2026-11-11": [("thegospelcoalcion.org", "thegospelcoalition.org")],
    "2026-11-23": [("thegospelcoalcion.org", "thegospelcoalition.org")],
    "2026-11-24": [("thegospelcoalion.org", "thegospelcoalition.org")],
    "2026-11-28": [("thegospelcoalcion.org", "thegospelcoalition.org")],
}


def original_paragraphs(day: str, rev: str) -> list[str] | None:
    """The Pulse as first published, or None when that page is not in git."""
    out = subprocess.run(["git", "show", f"{rev}:docs/daily/{day}/index.html"], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0 or pb.is_daily_stub(out.stdout):
        return None
    pulse = pb.extract_pulse(out.stdout)
    return pulse["paragraphs_html"] if pulse else None


def letters(text: str) -> str:
    """Words only: what must be identical before and after."""
    return re.sub(r"[\W_]+", "", pb._TAG_RE.sub("", text)).lower()


def dashes_outside_quotes(paragraph_html: str) -> int:
    """Em and en dashes in our own words (0 is the rule). Quoted words and tags are not counted."""
    text = pb._QUOTE_RE.sub("", pb._TAG_RE.sub("", paragraph_html))
    return len(DASH_RE.findall(text))


def rebuilt_paragraphs(day: str, originals: list[str], counts: Counter) -> list[str]:
    out = []
    for p in originals:
        tally: dict = {}
        new = pb.pulse_without_dashes(pb.retarget_pulse_links(p), tally)
        for was, now in OVERRIDES.get(day, []):
            new = new.replace(was, now)
        counts.update(tally)
        counts["restored inside quotes"] += len(DASH_RE.findall(new))
        out.append(new)
    return out


def fix_pulse(page: str, day: str, rev: str, counts: Counter, problems: list[str]) -> tuple[str, int]:
    """(page, paragraphs changed). The page is returned untouched on any doubt."""
    body = BODY_RE.search(page) if pb.page_has_pulse(page) else None
    if not body:
        return page, 0
    current = pb._paragraphs(body.group(2))
    originals = original_paragraphs(day, rev)
    if originals is None:  # written after the merge: already clean, the rule is a no-op
        wanted = [pb.pulse_without_dashes(p) for p in current]
    else:
        wanted = rebuilt_paragraphs(day, originals, counts)
        if len(wanted) != len(current) or any(letters(a) != letters(b) for a, b in zip(wanted, current)):
            problems.append(f"{day}: the published Pulse does not match the original wording; left alone")
            return page, 0
    if wanted == current:
        return page, 0
    changed = sum(1 for a, b in zip(wanted, current) if a != b)
    new_body = "\n".join(f"<p>{p}</p>" for p in wanted)
    return page[:body.start(2)] + new_body + page[body.end(2):], changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--check", action="store_true", help="exit 1 when any page would change")
    ap.add_argument("--rev", default=SOURCE_REV, help="commit holding the original /daily/ pages")
    ap.add_argument("--samples", type=int, default=0, help="print this many titles and descriptions")
    args = ap.parse_args(argv)

    counts: Counter = Counter()
    problems: list[str] = []
    pulse_pages = pulse_paragraphs = head_pages = 0
    outside = inside = 0
    titles: dict[str, list[str]] = {}
    descriptions: dict[str, list[str]] = {}
    shown = 0
    for day in frontend.archive_day_isos():
        path = frontend.ARCHIVE_DIR / day / "index.html"
        before = path.read_text(encoding="utf-8")
        page, changed = fix_pulse(before, day, args.rev, counts, problems)
        if changed:
            pulse_pages += 1
            pulse_paragraphs += changed
        after = apply_edition_head(page, day)
        if after != page:
            head_pages += 1
        pulse = pb.extract_pulse(after) if pb.page_has_pulse(after) else None
        for p in (pulse or {}).get("paragraphs_html", []):
            n = dashes_outside_quotes(p)
            outside += n
            inside += len(DASH_RE.findall(pb._TAG_RE.sub("", p))) - n
        title, description = edition_head(after, day)
        titles.setdefault(title, []).append(day)
        descriptions.setdefault(description, []).append(day)
        if shown < args.samples:
            shown += 1
            print(f"{day}\n  {title}\n  {description}")
        if args.apply and after != before:
            path.write_text(after, encoding="utf-8")

    verb = "Rewrote" if args.apply else "Would rewrite"
    print(f"{verb} Pulse punctuation on {pulse_pages} page(s), {pulse_paragraphs} paragraph(s)")
    kinds = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
    print(f"Dashes in the original text, by what each became: {kinds}")
    print(f"{verb} the title and description on {head_pages} page(s)")
    print(f"Dashes left in Pulse blocks outside quotation marks: {outside}   inside quotation marks: {inside}")
    for label, seen in (("title", titles), ("description", descriptions)):
        dupes = {k: v for k, v in seen.items() if len(v) > 1}
        print(f"Edition pages sharing a {label}: {len(dupes)}")
        for text, days in dupes.items():
            problems.append(f"shared {label} on {', '.join(days)}: {text}")
    if outside:
        problems.append(f"{outside} dash(es) outside quotation marks in Pulse blocks")
    for line in problems:
        print("PROBLEM " + line)
    if problems:
        return 1
    return 1 if args.check and (pulse_pages or head_pages) else 0


if __name__ == "__main__":
    raise SystemExit(main())
