"""The visible "Latest addition" line on topic hubs follows the hub's content.

Each topic page carries one line at the foot of its hero,
``<p class="cc-last-updated">Latest addition: December 3, 2026</p>``, and the
same date as ``dateModified`` in its Article JSON-LD (which is also the
sitemap's lastmod, see frontend/sitemap_lastmod.py). Hand edits and the topic
builders move both. The daily run did not: a hub whose Recent Articles block
gained a piece yesterday still showed the date of its last hand edit.

Rule: the hub's date is the later of

1. the Article ``dateModified`` already on the page (the last editorial or
   data change), and
2. the newest date in the page's Recent Articles block (the day the daily run
   last added a piece to the hub).

It never moves backward and never passes today. ``apply_updated()`` writes the
date to the visible line and to ``dateModified``, and drops a bare
"Updated April 2026" hero line left from the first build, which contradicted
the dated line under it. Nothing else on the page changes.

scripts/build_recent_articles.py calls ``update_topic_dates()`` after it
refreshes the Recent Articles blocks, so the daily run keeps every hub
current. scripts/build_topic_updated.py is the command line (``--check``).

The label read "Last updated:" until Dec 13 2026. Every reader of the line
(here, curator/data_watch.py, scripts/build_topic_reference.py,
scripts/build_biblical_literacy_viz.py) accepts either label and writes
``DATE_LABEL``. The class name and the JSON-LD ``dateModified`` did not change.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

RECENT_BLOCK_RE = re.compile(
    r"<!-- CC-RECENT-ARTICLES:START -->.*?<!-- CC-RECENT-ARTICLES:END -->", re.S)
RECENT_META_RE = re.compile(r'<div class="cc-recent-meta">([^<]*)</div>')
LONG_DATE_RE = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4})\s*$")
DATE_LABEL = "Latest addition"
LAST_UPDATED_RE = re.compile(
    r'(<p class="cc-last-updated">(?:Last updated|Latest addition): )([^<]*)(</p>)')
ARTICLE_MODIFIED_RE = re.compile(
    r'("@type": "Article".*?"dateModified": ")(\d{4}-\d{2}-\d{2})(")', re.S)
# A hero line that is only a month and a year ("Updated April 2026").
STALE_META_RE = re.compile(
    r'[ \t]*<div class="cc-topic-meta">\s*Updated [A-Z][a-z]+ \d{4}\s*</div>\n?')
HERO_DECK_RE = re.compile(r'<p class="cc-topic-deck">.*?</p>', re.S)


def long_date(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def _parse_long(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def listed_dates(html: str) -> list[date]:
    """Dates of the pieces in the page's Recent Articles block."""
    block = RECENT_BLOCK_RE.search(html)
    if not block:
        return []
    out = []
    for meta in RECENT_META_RE.findall(block.group(0)):
        m = LONG_DATE_RE.search(meta)
        d = _parse_long(m.group(1)) if m else None
        if d:
            out.append(d)
    return out


def date_modified(html: str) -> date | None:
    """The Article JSON-LD dateModified, if the page has one."""
    m = ARTICLE_MODIFIED_RE.search(html)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(2))
    except ValueError:
        return None


def shown_date(html: str) -> date | None:
    """The date the visible line prints today."""
    m = LAST_UPDATED_RE.search(html)
    return _parse_long(m.group(2)) if m else None


def content_date(html: str, today: date | None = None) -> date | None:
    """The date the hub's content last changed (see the module docstring)."""
    today = today or date.today()
    candidates = [d for d in listed_dates(html) if d <= today]
    for d in (date_modified(html), shown_date(html)):
        if d:
            candidates.append(d)
    return max(candidates) if candidates else None


def apply_updated(html: str, today: date | None = None) -> str:
    """The page with its visible line and dateModified set to content_date()."""
    when = content_date(html, today)
    if when is None:
        return html
    out = STALE_META_RE.sub("", html, count=1)
    line = f'<p class="cc-last-updated">{DATE_LABEL}: {long_date(when)}</p>'
    if LAST_UPDATED_RE.search(out):
        out = LAST_UPDATED_RE.sub(lambda _: line, out, count=1)
    else:
        deck = HERO_DECK_RE.search(out)
        if not deck:
            return html
        out = out[:deck.end()] + "\n" + line + out[deck.end():]
    return ARTICLE_MODIFIED_RE.sub(
        lambda m: m.group(1) + when.isoformat() + m.group(3), out, count=1)


# Pages with a block that prints the page date. When the date moves, the
# block's builder (a module in scripts/) redraws it from the page.
DATE_FOLLOWERS = {"biblical-literacy": "build_biblical_literacy_viz"}


def refresh_followers(slug: str, html: str, today: date) -> str | None:
    """The page with any block that quotes the page date redrawn (the survey
    tracker's "Cite this page ... last updated" line on biblical-literacy).
    None when the builder fails, so the caller leaves the page as it was."""
    name = DATE_FOLLOWERS.get(slug)
    if not name:
        return html
    import importlib
    import sys

    scripts = str(Path(__file__).resolve().parent.parent / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    try:
        builder = importlib.import_module(name)
        return builder.build_page(html, builder.load_data(), today)
    except Exception as exc:  # fail closed: a stale date beats a broken page
        print(f"::warning::topic dates: {slug} left unchanged, {name} failed: {exc}")
        return None


def update_topic_dates(topics_dir: Path, today: date | None = None,
                       write: bool = True, slugs: list[str] | None = None) -> list[str]:
    """Apply the rule to every live topic page. Returns the slugs that changed
    (or would change, with ``write=False``)."""
    from frontend.topic_redirects import live_topic_dirs

    today = today or date.today()
    changed = []
    for d in live_topic_dirs(Path(topics_dir)):
        if slugs and d.name not in slugs:
            continue
        page = d / "index.html"
        if not page.exists():
            continue
        html = page.read_text(encoding="utf-8")
        out = apply_updated(html, today)
        if out != html:
            out = refresh_followers(d.name, out, today)
            if out is None:
                continue
            changed.append(d.name)
            if write:
                page.write_text(out, encoding="utf-8")
    return changed
