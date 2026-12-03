"""
backfill_nav.py: inject the canonical <nav class="cc-nav"> into pages whose
nav is missing an item.

The canonical nav (frontend/archive_template.html) is four plain links: Today
(/), Topics (/topics/; the Topics dropdown was removed on Nov 20 2026), Voices
and About (the Resources dropdown was removed on Dec 3 2026; Archive is in the
footer). needs_backfill() uses check_nav_consistency.check_nav(), so a page
that passes the check is never rewritten.

Targets:
  1. docs/archive/YYYY-MM-DD/index.html   (no active item)
  2. docs/archive/index.html              (no active item)
  3. docs/voices/<slug>/index.html        (active = Voices)

Two scenarios per file:
  A. Existing <nav class="cc-nav">…</nav> block: replace in place.
  B. No nav block at all: insert before </header>.

Usage:
    python scripts/backfill_nav.py
    python scripts/backfill_nav.py --dry-run
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_nav_consistency import check_nav  # noqa: E402

DOCS = REPO_ROOT / "docs"
TEMPLATE = REPO_ROOT / "frontend" / "archive_template.html"

NAV_RE = re.compile(
    r'<nav\s+class="cc-nav"[^>]*>.*?</nav>',
    re.IGNORECASE | re.DOTALL,
)
HEADER_END_RE = re.compile(r'</header>', re.IGNORECASE)


def extract_canonical_nav() -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    m = NAV_RE.search(src)
    if not m:
        sys.exit("ERROR: could not find <nav class='cc-nav'> in archive_template.html")
    return m.group(0)


def adjust_active(nav: str, page_kind: str) -> str:
    nav = re.sub(
        r'(<a\s+href="/(about|voices|archive)/")\s+class="active"',
        r'\1',
        nav,
    )
    if page_kind == "voices":
        nav = nav.replace(
            '<a href="/voices/">',
            '<a href="/voices/" class="active">',
            1,
        )
    return nav


def discover_targets():
    targets = []
    for p in sorted((DOCS / "archive").glob("*/index.html")):
        if p.parent.name == "archive":
            continue
        targets.append((p, "archive"))

    archive_index = DOCS / "archive" / "index.html"
    if archive_index.exists():
        targets.append((archive_index, "archive_index"))

    voices_dir = DOCS / "voices"
    if voices_dir.exists():
        for p in sorted(voices_dir.glob("*/index.html")):
            targets.append((p, "voices"))

    return targets


def needs_backfill(html: str) -> bool:
    m = NAV_RE.search(html)
    if not m:
        return True
    # Same rules as the guardrail: Today, Topics, Voices, About; no Resources dropdown.
    return bool(check_nav(m.group(0)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    canonical = extract_canonical_nav()
    targets = discover_targets()

    rewritten = []
    inserted = []
    skipped = []
    failed = []

    for path, kind in targets:
        html = path.read_text(encoding="utf-8")
        new_nav = adjust_active(canonical, kind)

        # Redirect stubs (merged or retired voices) have no site header at all.
        if not HEADER_END_RE.search(html):
            skipped.append(path)
            continue

        if not needs_backfill(html):
            skipped.append(path)
            continue

        if NAV_RE.search(html):
            new_html, n = NAV_RE.subn(new_nav, html, count=1)
            if n != 1:
                failed.append(path)
                continue
            rewritten.append(path)
        else:
            # No nav at all: inject before </header>
            insertion = "    " + new_nav + "\n  "
            new_html, n = HEADER_END_RE.subn(
                insertion + "</header>", html, count=1
            )
            if n != 1:
                failed.append(path)
                continue
            inserted.append(path)

        if not args.dry_run:
            path.write_text(new_html, encoding="utf-8")

    print(f"Rewritten (replaced existing nav): {len(rewritten)}")
    print(f"Inserted  (no nav was present):    {len(inserted)}")
    print(f"Skipped   (canonical, or a stub):  {len(skipped)}")
    print(f"Failed:                            {len(failed)}")

    if failed:
        print("\nFailed files:")
        for p in failed:
            print(f"  {p.relative_to(REPO_ROOT)}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
