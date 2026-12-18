"""
add_related_topics.py: insert a "Related topics" cross-link block into every
topic page, positioned between the closing </section> of the synthesis and
the opening of the "Curated" article list.

For each live topic (retired redirect stubs are skipped):
  1. Take its 6 related hubs from frontend/hub_links.related_map(): the
     page's closest neighbours in data/topic_related.json, then the relevant
     hubs that most need links (data/topic_link_priority.json lists the hubs
     Google has not indexed). The result is deterministic.
     Hand-picked pairs ("pinned" in data/topic_related.json) always take a
     place right after the three closest neighbours.
  2. Write a <nav class="cc-related-topics"> block headed "Keep reading:
     related debates". Each link shows the hub's name and, under it, the
     question topics_data.py already holds for that hub (its ``hook``), so
     the reader sees what the next page argues about. The block's own styles
     travel inside it (BLOCK_CSS). The
     hubs listed under "voices_line" in that file end the block with one
     line linking the /voices/ index.
  3. Add .cc-related-topics CSS (once, idempotent by marker).

Content-additive: does not touch editorial, debate cards, synthesis copy, or
article annotations. Hand-curated body content is preserved exactly.

Idempotent: wrapped in AEO-RELATED-TOPICS marker comments; re-run replaces
the block in place (so the mapping can be recomputed after topics_data
changes).

Run (it prints the link totals and the inbound count per unindexed hub):
    python scripts/add_related_topics.py             # write
    python scripts/add_related_topics.py --dry-run   # write nothing
    python scripts/add_related_topics.py --check     # exit 1 if a page is stale
"""

from __future__ import annotations

import argparse
import html as html_mod
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
TOPICS_DIR = DOCS_DIR / "topics"

MARKER_START = "<!-- AEO-RELATED-TOPICS:START -->"
MARKER_END = "<!-- AEO-RELATED-TOPICS:END -->"

SECTION_CSS = """
    /* Related topics */
    .cc-related-topics { margin: 2.25rem 0; padding: 1.1rem 1.25rem 1.25rem; background: #f7f5f2; border-radius: 5px; border: 1px solid #e0ddd8; }
    .cc-related-topics-label { font-size: 10px; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase; color: #2C4A2E; margin-bottom: 0.8rem; }
    .cc-related-topics-list { display: flex; flex-wrap: wrap; gap: 0.45rem 0.7rem; }
    .cc-related-topic-link { display: inline-block; font-size: 13px; color: #2C4A2E; text-decoration: none; padding: 5px 11px; background: #fff; border: 1px solid #d0d9d0; border-radius: 3px; font-weight: 600; letter-spacing: 0.02em; }
    .cc-related-topic-link:hover { background: #2C4A2E; color: #fff; border-color: #2C4A2E; }
"""
CSS_MARKER = ".cc-related-topics {"

LABEL = "Keep reading: related debates"
# Styles for the name-plus-question links. They sit inside the block, after
# the page's own .cc-related-topics rules (SECTION_CSS, written once into each
# page's head), so they win without touching any page's stylesheet.
BLOCK_CSS = (
    ".cc-related-topics .cc-related-topics-list{display:grid;"
    "grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:0.6rem 0.8rem;}"
    ".cc-related-topics .cc-related-topic-link{display:block;padding:9px 12px 10px;letter-spacing:0;}"
    ".cc-related-topics .cc-related-topic-name{display:block;font-family:'Lora',Georgia,serif;"
    "font-size:16px;font-weight:600;line-height:1.3;}"
    ".cc-related-topics .cc-related-topic-q{display:block;font-size:13.5px;font-weight:400;"
    "line-height:1.45;color:#555;margin-top:3px;}"
    ".cc-related-topics .cc-related-topic-link:hover .cc-related-topic-q{color:#fff;}"
)

VOICES_LINE = (
    '<p class="cc-related-voices" style="font-size:13px;color:#555;margin:0.9rem 0 0;">Browse the writers: '
    '<a href="/voices/" style="color:#2C4A2E;font-weight:600;">Evangelical voices, with bios and recent articles</a></p>'
)


sys.path.insert(0, str(REPO_ROOT))

from frontend import hub_links  # noqa: E402
from frontend.topics_data import TOPICS  # noqa: E402
from frontend.topics_hub import live_slugs, topic_name  # noqa: E402

_HOOKS = {t["slug"]: t.get("hook", "") for t in TOPICS}


def compute_related() -> dict[str, list[str]]:
    """{slug: [related slug, ...]} for every live topic (frontend/hub_links.py)."""
    return hub_links.related_map(live_slugs(TOPICS_DIR))


def display_name(slug: str) -> str:
    name = topic_name(slug)
    if name.lower().startswith("on "):
        name = name[3:]
    return name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def question(slug: str) -> str:
    """The hub's question as topics_data.py words it (``hook``), escaped; ""
    when the topic has none."""
    return html_mod.escape(_HOOKS.get(slug, ""), quote=False)


def link_html(slug: str) -> str:
    q = question(slug)
    q_html = f'<span class="cc-related-topic-q">{q}</span>' if q else ""
    return (f'<a class="cc-related-topic-link" href="/topics/{slug}/">'
            f'<span class="cc-related-topic-name">{display_name(slug)}</span>{q_html}</a>')


def build_section_html(related_slugs: list[str], voices: bool = False) -> str:
    """The block. ``voices`` adds the line that links the /voices/ index."""
    links = [link_html(s) for s in related_slugs]
    inner = "\n    ".join(links)
    voices_line = f"\n  {VOICES_LINE}" if voices else ""
    return f"""{MARKER_START}
<nav aria-label="Related debates" class="cc-related-topics">
  <style>{BLOCK_CSS}</style>
  <div class="cc-related-topics-label">{LABEL}</div>
  <div class="cc-related-topics-list">
    {inner}
  </div>{voices_line}
</nav>
{MARKER_END}"""


def inject_css(html: str) -> tuple[str, bool]:
    if CSS_MARKER in html:
        return html, False
    # Insert after .cc-synthesis p rule (it's near the end of the per-page styles)
    m = re.search(r"(\.cc-synthesis\s+p\s*\{[^}]*\})", html)
    if not m:
        # fallback: after .cc-synthesis {} itself
        m = re.search(r"(\.cc-synthesis\s*\{[^}]*\})", html)
    if not m:
        return html, False
    at = m.end()
    return html[:at] + SECTION_CSS + html[at:], True


def insert_or_replace_section(html: str, section_html: str) -> tuple[str, bool]:
    """Place section between </section> closing the synthesis and the next
    opening tag (div/main holding the Curated article list)."""
    # Replace existing marker block if present
    if MARKER_START in html and MARKER_END in html:
        new_html = re.sub(
            re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END),
            section_html,
            html,
            count=1,
            flags=re.DOTALL,
        )
        return new_html, new_html != html

    # Locate the synthesis section's closing tag.
    m_start = re.search(r'<section[^>]*class="cc-synthesis"[^>]*>', html)
    if not m_start:
        return html, False
    # Find matching </section>: the synthesis doesn't contain nested <section>s
    end_m = re.search(r"</section>", html[m_start.end():])
    if not end_m:
        return html, False
    insert_at = m_start.end() + end_m.end()
    return html[:insert_at] + "\n" + section_html + html[insert_at:], True


def current_links(html: str) -> list[str]:
    """Slugs the page's related block links to now, in order."""
    m = re.search(re.escape(MARKER_START) + r"(.*?)" + re.escape(MARKER_END), html, re.DOTALL)
    return re.findall(r'href="/topics/([a-z0-9-]+)/"', m.group(1)) if m else []


def has_voices_line(html: str) -> bool:
    """True when the page's related block ends with the /voices/ line."""
    m = re.search(re.escape(MARKER_START) + r"(.*?)" + re.escape(MARKER_END), html, re.DOTALL)
    return bool(m and 'class="cc-related-voices"' in m.group(1))


def render_page(html: str, related_slugs: list[str], voices: bool | None = None) -> str:
    """The page with its related block (and the block's CSS) up to date.

    ``voices``: whether the block ends with the /voices/ line. None keeps
    what the page has now; main() always passes the data file's answer.
    """
    if voices is None:
        voices = has_voices_line(html)
    new_html, _ = inject_css(html)
    new_html, _ = insert_or_replace_section(new_html, build_section_html(related_slugs, voices))
    return new_html


def summary(related_map: dict[str, list[str]], before: dict[str, list[str]]) -> str:
    """Link totals and the inbound count for each hub that is not indexed."""
    inbound = hub_links.inbound_counts(related_map)
    old_inbound = hub_links.inbound_counts({s: before.get(s, []) for s in related_map})
    total = sum(len(v) for v in related_map.values())
    old_total = sum(len(before.get(s, [])) for s in related_map)
    lines = [
        f"Related links: {total} on {len(related_map)} hubs (was {old_total}; {total - old_total} added).",
        f"Fewest inbound related links on any hub: {min(inbound.values())}.",
        "Inbound related links for hubs not yet indexed (before -> after):",
    ]
    for slug in sorted(hub_links.priority_slugs() & set(related_map)):
        lines.append(f"  {slug}: {old_inbound.get(slug, 0)} -> {inbound[slug]}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the Related topics block on every topic page.")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if any page is stale")
    ap.add_argument("--dry-run", action="store_true", help="write nothing; print what would change")
    args = ap.parse_args(argv)

    related_map = compute_related()
    voices = hub_links.voices_line_slugs()
    before: dict[str, list[str]] = {}
    stale = []
    for slug, related in related_map.items():
        path = TOPICS_DIR / slug / "index.html"
        html = path.read_text(encoding="utf-8")
        before[slug] = current_links(html)
        new_html = render_page(html, related, slug in voices)
        if new_html == html:
            continue
        stale.append(slug)
        if not (args.check or args.dry_run):
            path.write_text(new_html, encoding="utf-8")

    print(summary(related_map, before))
    verb = "Stale" if args.check else "Would update" if args.dry_run else "Updated"
    print(f"{verb}: {len(stale)} of {len(related_map)} topic pages.")
    if (args.check or args.dry_run) and stale:
        print("  " + ", ".join(stale))
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
