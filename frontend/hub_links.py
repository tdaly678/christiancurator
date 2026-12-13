"""Internal links between topic hubs (Dec 13 2026).

Google had indexed only about half of the topic hubs. Two blocks give every
hub more plain, crawlable links from other pages:

1. The homepage "All topics" list: every live hub, grouped by the six /topics/
   categories. ``all_topics_html()`` renders it between ``CC-ALL-TOPICS``
   markers with its own small style block. frontend/template.html prints it
   (``render_html()`` passes ``all_topics_block``), so the daily run keeps it;
   ``apply_all_topics(html)`` refreshes it in a published homepage
   (scripts/apply_home_topics.py).

2. The "Related topics" block on each hub (``AEO-RELATED-TOPICS`` markers,
   written by scripts/add_related_topics.py). ``related_map()`` picks
   ``RELATED_COUNT`` hubs per page from its relevant hubs (``candidates()``:
   the editorial neighbour map in data/topic_related.json, read both ways):
     * the page's ``CORE_COUNT`` closest neighbours;
     * then the relevant hubs that most need links: hubs listed in
       data/topic_link_priority.json (not yet indexed) first, then the hub
       with the fewest inbound related links so far.
   A hub's ``pinned`` links (same data file: hand-picked pairs that share a
   real subject, each with a reason) always take a place right after the
   core neighbours. ``voices_line`` in that file names the hubs whose block
   ends with one line linking the /voices/ index.
   No randomness: the result depends only on the two data files and the list
   of live topics, so a rerun writes the same links.

Retired slugs (redirect stubs) are never listed or linked.
Tests: tests/test_hub_links.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from frontend import topics_hub
from frontend.topics_data import TOPICS_BY_SLUG

REPO_ROOT = Path(__file__).resolve().parent.parent
PRIORITY_PATH = REPO_ROOT / "data" / "topic_link_priority.json"
RELATED_PATH = REPO_ROOT / "data" / "topic_related.json"

RELATED_COUNT = 6   # links per hub (the brief: 4 to 6)
CORE_COUNT = 3      # the page's own closest neighbours, always shown

# ── Relevance ───────────────────────────────────────────────────────────────


def load_neighbours(path: Path = RELATED_PATH) -> dict[str, list[str]]:
    """The editorial map: {slug: [neighbouring slug, ...]}, closest first."""
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("related", {})
    except (OSError, ValueError):
        return {}


def _related_data(path: Path = RELATED_PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_pinned(path: Path = RELATED_PATH) -> dict[str, list[str]]:
    """{slug: [hub that must be in this page's block, ...]}: the hand-picked
    pairs under ``pinned`` in data/topic_related.json."""
    return {slug: list(entry.get("topics") or [])
            for slug, entry in (_related_data(path).get("pinned") or {}).items()}


def voices_line_slugs(path: Path = RELATED_PATH) -> set[str]:
    """Hubs whose related block ends with the line linking /voices/."""
    return set(_related_data(path).get("voices_line") or [])


def _terms(slug: str) -> set[str]:
    t = TOPICS_BY_SLUG.get(slug) or {}
    return {k.lower() for k in list(t.get("keywords", [])) + topics_hub.SYNONYMS.get(slug, [])}


def relevance(a: str, b: str) -> int:
    """Fallback score for a hub the editorial map does not cover yet: shared
    /topics/ category 4, shared series category 2, each shared keyword or
    search synonym 2."""
    score = 0
    cat_a, cat_b = topics_hub.HUB_TOPICS.get(a), topics_hub.HUB_TOPICS.get(b)
    if cat_a and cat_b and cat_a[0] == cat_b[0]:
        score += 4
    ta, tb = TOPICS_BY_SLUG.get(a) or {}, TOPICS_BY_SLUG.get(b) or {}
    if ta.get("category") and ta.get("category") == tb.get("category"):
        score += 2
    return score + 2 * len(_terms(a) & _terms(b))


def candidates(slugs: list[str], neighbours: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """{slug: relevant hubs, closest first}: the page's own neighbours in the
    editorial order, then hubs that name this page as a neighbour, then (only
    when that leaves fewer than RELATED_COUNT) the best computed matches."""
    neighbours = load_neighbours() if neighbours is None else neighbours
    live = set(slugs)
    out: dict[str, list[str]] = {}
    for a in slugs:
        own = [b for b in neighbours.get(a, []) if b in live and b != a]
        mirrored = [b for b in slugs if a in neighbours.get(b, []) and b != a and b not in own]
        ranked = list(dict.fromkeys(own + mirrored))
        if len(ranked) < RELATED_COUNT:
            rest = sorted((b for b in slugs if b != a and b not in ranked), key=lambda b: (-relevance(a, b), b))
            ranked += rest[:RELATED_COUNT - len(ranked)]
        out[a] = ranked
    return out


# ── Hubs that need links ────────────────────────────────────────────────────

def priority_slugs(path: Path = PRIORITY_PATH) -> set[str]:
    """Hubs Search Console reports as not indexed (data/topic_link_priority.json)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data.get("slugs", {}))


def related_map(slugs: list[str] | None = None, priority: set[str] | None = None,
                neighbours: dict[str, list[str]] | None = None,
                pinned: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """{slug: [related slug, ...]} for every live hub, closest first.

    ``pinned`` defaults to the data file's pins when the editorial map is
    read from disk, and to none when a caller passes its own ``neighbours``.
    """
    slugs = sorted(slugs if slugs is not None else topics_hub.live_slugs())
    priority = (priority_slugs() if priority is None else set(priority)) & set(slugs)
    if pinned is None:
        pinned = load_pinned() if neighbours is None else {}
    ranked = candidates(slugs, neighbours)

    picks = {a: ranked[a][:CORE_COUNT] for a in slugs}
    inbound = {s: 0 for s in slugs}
    for a in slugs:
        for b in picks[a]:
            inbound[b] += 1

    # Hand-picked pairs come next, so the fill below can never crowd them out.
    live = set(slugs)
    for a in slugs:
        for b in pinned.get(a, []):
            if b not in live or b == a or b in picks[a] or len(picks[a]) >= RELATED_COUNT:
                continue
            if b not in ranked[a]:
                ranked[a].append(b)
            picks[a].append(b)
            inbound[b] += 1

    for a in slugs:
        while len(picks[a]) < RELATED_COUNT:
            pool = [b for b in ranked[a] if b not in picks[a]]
            if not pool:
                break
            best = min(pool, key=lambda b: (b not in priority, inbound[b], ranked[a].index(b)))
            picks[a].append(best)
            inbound[best] += 1

    return {a: sorted(picks[a], key=ranked[a].index) for a in slugs}


def inbound_counts(mapping: dict[str, list[str]]) -> dict[str, int]:
    """{slug: number of hubs whose related block links to it}."""
    counts = {s: 0 for s in mapping}
    for targets in mapping.values():
        for t in targets:
            counts[t] = counts.get(t, 0) + 1
    return counts


# ── Homepage "All topics" list ──────────────────────────────────────────────

ALL_START = "<!-- CC-ALL-TOPICS:START -->"
ALL_END = "<!-- CC-ALL-TOPICS:END -->"
_ALL_RE = re.compile(r"[ \t]*" + re.escape(ALL_START) + r".*?" + re.escape(ALL_END) + r"\n?", re.S)
_MAIN_END_RE = re.compile(r"[ \t]*</main>")

ALL_TOPICS_CSS = (
    ".cc-all-topics{border-top:1px solid var(--cc-rule,#d9d2c3);padding:22px 0 34px;}"
    ".cc-all-topics-title{font-family:var(--cc-sans,sans-serif);font-size:13px;font-weight:700;"
    "letter-spacing:0.14em;text-transform:uppercase;color:var(--cc-ink,#1a1a1a);margin:0 0 12px;}"
    ".cc-all-topics-title a{color:inherit;}"
    ".cc-all-topics-groups{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px 32px;}"
    ".cc-all-topics-group h3{font-family:var(--cc-sans,sans-serif);font-size:13px;font-weight:700;"
    "color:var(--cc-green,#2C4A2E);margin:0 0 4px;}"
    ".cc-all-topics-group h3 a{color:inherit;}"
    ".cc-all-topics-group ul{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:0 14px;"
    "font-size:14px;line-height:1.5;}"
    ".cc-all-topics-group li a{display:inline-block;padding:3px 0;color:var(--cc-ink,#1a1a1a);}"
    ".cc-all-topics a:hover{color:var(--cc-green,#2C4A2E);text-decoration:underline;}"
    "@media (max-width:900px){.cc-all-topics-groups{grid-template-columns:repeat(2,minmax(0,1fr));}}"
    "@media (max-width:560px){.cc-all-topics-groups{grid-template-columns:1fr;}"
    ".cc-all-topics-group li a{padding:6px 0;}}"
)


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def all_topics_html() -> str:
    """Every live hub as a plain link, grouped by /topics/ category."""
    groups = []
    for sec in topics_hub.hub_sections():
        links = "".join(
            f'<li><a href="/topics/{t["slug"]}/" data-pos="home-all-topics">'
            f'{_esc(topics_hub.short_name(t["slug"]))}</a></li>\n'
            for t in sec["topics"]
        )
        groups.append(
            '<div class="cc-all-topics-group">\n'
            f'<h3><a href="/topics/#{sec["id"]}" data-pos="home-all-topics">{_esc(sec["name"])}</a></h3>\n'
            f'<ul>\n{links}</ul>\n'
            '</div>\n'
        )
    return (
        f'{ALL_START}\n'
        f'<style>{ALL_TOPICS_CSS}</style>\n'
        '<nav class="cc-all-topics" id="all-topics" aria-labelledby="s-all-topics">\n'
        '<h2 id="s-all-topics" class="cc-all-topics-title">'
        '<a href="/topics/" data-pos="home-all-topics">All topics</a></h2>\n'
        '<div class="cc-all-topics-groups">\n'
        f'{"".join(groups)}'
        '</div>\n'
        '</nav>\n'
        f'{ALL_END}\n'
    )


def apply_all_topics(html: str) -> str:
    """Refresh the block in a rendered homepage (end of ``<main>``). Idempotent."""
    if 'class="cc-home"' not in html:
        return html
    block = all_topics_html()
    if _ALL_RE.search(html):
        return _ALL_RE.sub(lambda m: block, html, count=1)
    if len(_MAIN_END_RE.findall(html)) != 1:
        return html
    return _MAIN_END_RE.sub(lambda m: block + m.group(0), html, count=1)
