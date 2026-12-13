#!/usr/bin/env python3
"""sync_topic_head.py: write a topic's search title and description to its page.

frontend/topics_data.py holds a hand-written ``seo_title`` and
``seo_description`` for the topics tuned for search. This script copies them
onto docs/topics/<slug>/index.html and touches nothing else on the page:

  <title>                         seo_title + " | Christian Curator"
  <meta name="description">       seo_description
  Article JSON-LD                 "headline" (the full title) and "description"
  og:title, og:description,       through scripts/build_topic_og.py's head
  twitter:title, twitter:description  block (the title without the site suffix)

It is the narrow alternative to scripts/apply_aeo_upgrades.py, which sets the
same title and description but also rebuilds the TL;DR, the FAQ schema and the
page dates. The daily run never rewrites a topic page's head, so what this
writes stays until the topic data changes.

Limits, checked on every run and by tests/test_search_titles.py: the full
title is at most 60 characters and the description at most 155.

    python scripts/sync_topic_head.py                  # dry run: list stale pages
    python scripts/sync_topic_head.py --apply
    python scripts/sync_topic_head.py --apply --slug prayer
    python scripts/sync_topic_head.py --check          # exit 1 when a page is stale

A run with no --slug covers every topic that has a seo_title. Idempotent.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

TOPICS_DIR = REPO_ROOT / "docs" / "topics"
SUFFIX = " | Christian Curator"
MAX_TITLE = 60
MAX_DESCRIPTION = 155

TITLE_RE = re.compile(r"(<title>)(.*?)(</title>)", re.S)
DESC_TAG_RE = re.compile(r'<meta\b(?=[^>]*\bname="description")[^>]*>')
CONTENT_RE = re.compile(r'(\bcontent=")([^"]*)(")')
ARTICLE_RE = re.compile(
    r'(<script[^>]*type="application/ld\+json"[^>]*>)(\s*\{(?:(?!</script>).)*?"@type": "Article".*?)(</script>)',
    re.S)
HEADLINE_RE = re.compile(r'("headline": )"(?:[^"\\]|\\.)*"')
DESCRIPTION_RE = re.compile(r'("description": )"(?:[^"\\]|\\.)*"')


def full_title(seo_title: str) -> str:
    return seo_title + SUFFIX


def length_problems(slug: str, seo_title: str, seo_description: str) -> list[str]:
    out = []
    if len(full_title(seo_title)) > MAX_TITLE:
        out.append(f"{slug}: title is {len(full_title(seo_title))} characters (limit {MAX_TITLE})")
    if len(seo_description) > MAX_DESCRIPTION:
        out.append(f"{slug}: description is {len(seo_description)} characters (limit {MAX_DESCRIPTION})")
    return out


def _attr(value: str) -> str:
    return html.escape(value, quote=False).replace('"', "&quot;")


def set_head(page: str, seo_title: str, seo_description: str) -> str:
    """The page with its title, description and Article JSON-LD set."""
    title = full_title(seo_title)
    out = TITLE_RE.sub(lambda m: m.group(1) + html.escape(title, quote=False) + m.group(3), page, count=1)

    def desc_tag(m: re.Match) -> str:
        return CONTENT_RE.sub(lambda c: c.group(1) + _attr(seo_description) + c.group(3), m.group(0), count=1)

    out = DESC_TAG_RE.sub(desc_tag, out, count=1)

    def article(m: re.Match) -> str:
        body = HEADLINE_RE.sub(
            lambda h: h.group(1) + json.dumps(title, ensure_ascii=False), m.group(2), count=1)
        body = DESCRIPTION_RE.sub(
            lambda d: d.group(1) + json.dumps(seo_description, ensure_ascii=False), body, count=1)
        return m.group(1) + body + m.group(3)

    return ARTICLE_RE.sub(article, out, count=1)


def set_preview_tags(slug: str, page: str) -> str:
    """og and twitter title and description, the way build_topic_og.py writes
    them. A page with no preview card entry is returned unchanged."""
    import build_topic_og

    card = build_topic_og.load_cards().get(slug)
    if not card or build_topic_og.validate(slug, card, page):
        return page
    return build_topic_og.build_page(slug, page, card, build_topic_og.topic_category(slug))[0]


def sync_page(slug: str, page: str, seo_title: str, seo_description: str) -> str:
    return set_preview_tags(slug, set_head(page, seo_title, seo_description))


def main(argv: list[str] | None = None) -> int:
    from frontend.topics_data import TOPICS

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="write the pages (default: dry run)")
    ap.add_argument("--check", action="store_true", help="exit 1 when a page is stale or a limit is broken")
    ap.add_argument("--slug", action="append", help="limit to this topic slug (repeatable)")
    args = ap.parse_args(argv)

    problems: list[str] = []
    stale: list[str] = []
    for topic in TOPICS:
        slug = topic["slug"]
        if args.slug and slug not in args.slug:
            continue
        if not topic.get("seo_title") or not topic.get("seo_description"):
            continue
        path = TOPICS_DIR / slug / "index.html"
        if not path.exists():
            continue
        if args.slug:
            # Limits bind the titles written from now on; older ones are
            # listed by tests/test_search_titles.py.
            problems += length_problems(slug, topic["seo_title"], topic["seo_description"])
        page = path.read_text(encoding="utf-8")
        out = sync_page(slug, page, topic["seo_title"], topic["seo_description"])
        if out != page:
            stale.append(slug)
            if args.apply and not args.check:
                path.write_text(out, encoding="utf-8")
    for p in problems:
        print(f"  problem: {p}")
    verb = "updated" if (args.apply and not args.check) else "stale"
    for slug in stale:
        print(f"  {verb}: {slug}")
    print(f"topic heads: {len(stale)} {verb}, {len(problems)} problems")
    if problems:
        return 1
    return 1 if (args.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
