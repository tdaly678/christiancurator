"""
apply_site_skin.py: give every published page that is not the homepage the
homepage's chrome (Dec 2026 site refresh).

Surgical and idempotent. For each docs/**/*.html that has a site header it
runs frontend.site_skin.apply_chrome(), which only:

  - adds or refreshes the /assets/site.css link (CC-SITE-SKIN markers),
  - sets the masthead tagline,
  - replaces the footer with the shared footer,
  - repoints the dead /#subscribe anchor to /#cc-email-box,
  - relabels the top-bar back link "Today",
  - adds or refreshes the inline Daily Digest signup at the end of <main> on
    edition, voice and topic pages (CC-INLINE-SIGNUP markers).

Article lists, bios, topic copy, breadcrumbs and schema are never touched.
The homepage, redirect stubs and docs/email_draft.html are skipped.

Run it after editing docs/assets/site.css or docs/assets/signup.js (the ?v=
hash moves), after changing the footer or the signup block in
frontend/site_skin.py, or after adding a hand-written page.

    python scripts/apply_site_skin.py            # dry run: counts only
    python scripts/apply_site_skin.py --apply    # write
    python scripts/apply_site_skin.py --check    # exit 1 if any page is stale
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = REPO_ROOT / "docs"
sys.path.insert(0, str(REPO_ROOT))

from frontend.site_skin import apply_chrome, wants_chrome  # noqa: E402

SKIP_DIRS = {"_pagefind"}


def pages() -> list[Path]:
    return [p for p in sorted(DOCS.rglob("*.html"))
            if not (set(p.relative_to(DOCS).parts) & SKIP_DIRS)]


def stale_pages() -> list[Path]:
    """Pages whose chrome differs from what apply_chrome() would write."""
    out = []
    for p in pages():
        html = p.read_text(encoding="utf-8")
        if wants_chrome(html) and apply_chrome(html) != html:
            out.append(p)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the changes")
    ap.add_argument("--check", action="store_true", help="exit 1 if any page is stale")
    args = ap.parse_args(argv)

    changed = skipped = current = 0
    for p in pages():
        html = p.read_text(encoding="utf-8")
        if not wants_chrome(html):
            skipped += 1
            continue
        new = apply_chrome(html)
        if new == html:
            current += 1
            continue
        changed += 1
        if args.apply:
            p.write_text(new, encoding="utf-8")
    verb = "Updated" if args.apply else "Would update"
    print(f"{verb}: {changed}   already current: {current}   skipped (homepage, stubs, fragments): {skipped}")
    if args.check and changed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
