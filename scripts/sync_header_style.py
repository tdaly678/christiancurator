#!/usr/bin/env python3
"""Keep the header style block identical on the homepage and in the site skin.

The header design lives between ``/* CC-HEADER-STYLE:START */`` and
``/* CC-HEADER-STYLE:END */`` in ``docs/assets/site.css``. The homepage does
not load site.css (its design is inline), so the same block is copied into
``frontend/template.html`` and the committed ``docs/index.html``, right before
the ``CC-A11Y`` block in the page's ``<style>``.

    python scripts/sync_header_style.py            # dry run, lists stale files
    python scripts/sync_header_style.py --apply    # write them
    python scripts/sync_header_style.py --check    # exit 1 when any is stale

Idempotent. Only the block changes. After editing site.css also run
``scripts/apply_site_skin.py --apply`` so the ?v= hash on inner pages moves.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE = REPO_ROOT / "docs" / "assets" / "site.css"
TARGETS = (REPO_ROOT / "frontend" / "template.html", REPO_ROOT / "docs" / "index.html")

START = "/* CC-HEADER-STYLE:START */"
END = "/* CC-HEADER-STYLE:END */"
_BLOCK_RE = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
_A11Y_LINE_RE = re.compile(r"^[ \t]*/\* CC-A11Y:START \*/", re.M)


def header_block(text: str) -> str:
    """The block, markers included, or "" when the text has none."""
    m = _BLOCK_RE.search(text)
    return m.group(0) if m else ""


def source_block() -> str:
    block = header_block(SOURCE.read_text(encoding="utf-8"))
    if not block:
        raise SystemExit(f"{SOURCE} has no CC-HEADER-STYLE block")
    return block


def with_block(html: str, block: str) -> str:
    """Return ``html`` carrying ``block``: replaced in place, else put before CC-A11Y."""
    if _BLOCK_RE.search(html):
        return _BLOCK_RE.sub(lambda m: block, html, count=1)
    m = _A11Y_LINE_RE.search(html)
    if not m:
        raise SystemExit("no CC-HEADER-STYLE or CC-A11Y block to anchor on")
    return html[:m.start()] + block + "\n" + html[m.start():]


def stale_targets() -> list[Path]:
    block = source_block()
    return [p for p in TARGETS if with_block(p.read_text(encoding="utf-8"), block) != p.read_text(encoding="utf-8")]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write the block into the homepage files")
    ap.add_argument("--check", action="store_true", help="exit 1 when a homepage file is stale")
    args = ap.parse_args(argv)
    block = source_block()
    stale = stale_targets()
    for path in stale:
        rel = path.relative_to(REPO_ROOT)
        if args.apply:
            path.write_text(with_block(path.read_text(encoding="utf-8"), block), encoding="utf-8")
            print(f"updated {rel}")
        else:
            print(f"stale   {rel}")
    if not stale:
        print("header style block is current in every homepage file")
    return 1 if (args.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
