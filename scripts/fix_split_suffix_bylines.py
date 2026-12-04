#!/usr/bin/env python3
"""Rejoin bylines that were split at a name suffix on published pages.

Until Dec 3 2026 the byline splitter treated "R. Albert Mohler, Jr." as two
writers, so pages show Mohler linked and then a second author called "Jr"
(the same for "J. A. Medders, PhD"). ``curator/author_names.py`` now keeps a
suffix with its name; this script repairs what was already published:

- HTML under docs/: the name element followed by a suffix-only author element
  becomes one element ("R. Albert Mohler Jr."), keeping the voices link.
- docs/archive/*/meta.json: each article's ``authors`` is rebuilt from its
  ``author`` string, and the day's author list follows.

Only bylines are touched. Dry run by default; ``--apply`` writes. Idempotent.
Rerun ``render_archive_index`` afterwards so the archive index picks up the
repaired meta files (``--apply`` does this).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator.author_names import is_suffix, split_authors  # noqa: E402

DOCS = ROOT / "docs"
SKIP_DIRS = {"_pagefind"}

# <a ... class="cc-author-link ..."><strong>Name</strong></a>, <span class="same"><strong>Jr</strong></span>
SPLIT_RE = re.compile(
    r'(?P<open><(?P<tag>a|span)\b[^>]*\bclass="(?P<cls>cc-author-link[^"]*)"[^>]*>)'
    r'(?P<s1><strong>)?(?P<name>[^<]+)(?P<e1></strong>)?</(?P=tag)>'
    r',\s*<span class="(?P=cls)">(?:<strong>)?(?P<suffix>[^<]{1,8})(?:</strong>)?</span>')


def fix_html(text: str) -> tuple[str, list[str]]:
    fixed: list[str] = []

    def repl(m: re.Match) -> str:
        if not is_suffix(m.group("suffix")):
            return m.group(0)
        names = split_authors(f'{m.group("name")}, {m.group("suffix")}')
        if len(names) != 1:
            return m.group(0)
        fixed.append(names[0])
        return (f'{m.group("open")}{m.group("s1") or ""}{names[0]}{m.group("e1") or ""}'
                f'</{m.group("tag")}>')

    return SPLIT_RE.sub(repl, text), fixed


def fix_meta(data: dict) -> list[str]:
    fixed: list[str] = []
    for a in data.get("articles", []):
        authors = a.get("authors") or []
        if not any(is_suffix(n) for n in authors):
            continue
        new = split_authors(a.get("author", ""))
        if new != authors:
            a["authors"] = new
            fixed.extend(n for n in new if n not in authors)
    if fixed:
        data["authors"] = sorted({n for a in data.get("articles", []) for n in a.get("authors", [])})
    return fixed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write the repairs (default: dry run)")
    args = ap.parse_args(argv)

    html_files = html_bylines = meta_files = meta_rows = 0
    by_name: dict[str, int] = {}
    for path in sorted(DOCS.rglob("*.html")):
        if SKIP_DIRS & set(path.relative_to(DOCS).parts):
            continue
        text = path.read_text(encoding="utf-8")
        if "cc-author-link" not in text:
            continue
        new, fixed = fix_html(text)
        if fixed:
            html_files += 1
            html_bylines += len(fixed)
            for n in fixed:
                by_name[n] = by_name.get(n, 0) + 1
            if args.apply:
                path.write_text(new, encoding="utf-8")
    for path in sorted((DOCS / "archive").glob("*/meta.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        fixed = fix_meta(data)
        if fixed:
            meta_files += 1
            meta_rows += len(fixed)
            if args.apply:
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    mode = "Repaired" if args.apply else "Would repair"
    print(f"{mode} {html_bylines} split byline(s) on {html_files} page(s):")
    for name, n in sorted(by_name.items(), key=lambda kv: -kv[1]):
        print(f"  {n:4d}  {name}")
    print(f"{mode} {meta_rows} article author list(s) in {meta_files} meta.json file(s).")
    if args.apply and meta_files:
        import frontend
        from jinja2 import Environment, FileSystemLoader
        frontend.render_archive_index(Environment(loader=FileSystemLoader(str(frontend.TEMPLATE_DIR))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
