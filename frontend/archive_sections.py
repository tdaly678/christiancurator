"""Section blocks on the daily archive page (Dec 2026 site refresh).

The homepage shows five headlines per section and a "More" link. Each More
link lands on the matching section of that day's archive page:

    More Church & Theology   -> /archive/YYYY-MM-DD/#church-theology
    More Commentary & Debate -> /archive/YYYY-MM-DD/#commentary-debate
    More News                -> /archive/YYYY-MM-DD/#news
    More Worth Your Time     -> /archive/YYYY-MM-DD/#worth-your-time

``archive_sections(layout)`` turns the homepage layout into the section list
(the full board columns, not just the five shown on the homepage), and
``render_sections()`` writes the HTML between ``CC-ARCHIVE-SECTIONS`` markers.
frontend/archive_template.html prints that block; so does
scripts/backfill_archive_sections.py for a page that is already published.

Headlines here sit under a byline, so they are the publisher's own
(``byline_title``), never the front-page rewrite. Styles for the ``cc-arch-*``
classes live in docs/assets/site.css.
"""
from __future__ import annotations

import html
import re

from curator.original_titles import byline_title

SECTIONS_START = "<!-- CC-ARCHIVE-SECTIONS:START -->"
SECTIONS_END = "<!-- CC-ARCHIVE-SECTIONS:END -->"
SECTIONS_RE = re.compile(re.escape(SECTIONS_START) + r".*?" + re.escape(SECTIONS_END), re.S)

# Board column key (frontend/layout.py BOARD_COLUMNS) -> stable anchor id.
BOARD_ANCHORS = {
    "church": "church-theology",
    "commentary": "commentary-debate",
    "news": "news",
}
WORTH_YOUR_TIME_ANCHOR = "worth-your-time"
WATCH_LISTEN_ANCHOR = "watch-listen"
TOP_ANCHOR = "top-stories"
YESTERDAY_ANCHOR = "yesterday"


def archive_href(date_iso: str, anchor: str = "") -> str:
    """Link to a day's archive page, optionally at one section."""
    base = f"/archive/{date_iso}/" if date_iso else "/archive/"
    return f"{base}#{anchor}" if anchor and date_iso else base


def more_hrefs(date_iso: str) -> dict:
    """Homepage "More" targets: board column key (plus the lanes) -> href."""
    out = {key: archive_href(date_iso, anchor) for key, anchor in BOARD_ANCHORS.items()}
    out["worth_your_time"] = archive_href(date_iso, WORTH_YOUR_TIME_ANCHOR)
    out["day"] = archive_href(date_iso)
    return out


def archive_sections(layout: dict | None) -> list[dict]:
    """[{id, label, articles}] for every homepage section that has articles."""
    if not layout:
        return []
    out = []
    for col in layout.get("board") or []:
        anchor = BOARD_ANCHORS.get(col.get("key"))
        if anchor and col.get("articles"):
            out.append({"id": anchor, "label": col["label"], "articles": list(col["articles"])})
    if layout.get("worth_your_time"):
        out.append({"id": WORTH_YOUR_TIME_ANCHOR, "label": "Worth Your Time",
                    "articles": list(layout["worth_your_time"])})
    if layout.get("watch_listen"):
        out.append({"id": WATCH_LISTEN_ANCHOR, "label": "Watch and Listen",
                    "articles": list(layout["watch_listen"])})
    return out


# "R. Albert Mohler, Jr" and "Jemar Tisby, PhD" are one writer each.
_NAME_SUFFIX_RE = re.compile(r"^(?:jr|sr|ii|iii|iv|ph\.?d|d\.?min|th\.?d|m\.?d|m\.?div|esq)\.?$", re.I)


def split_authors(author: str) -> list[str]:
    """Split a byline into writers, keeping a suffix with its name."""
    names: list[str] = []
    for part in re.split(r",|;|\s+and\s+", author or "", flags=re.I):
        part = part.strip(" \t\n\r.")
        if not part:
            continue
        if names and _NAME_SUFFIX_RE.match(part):
            names[-1] = f"{names[-1]}, {part}"
        else:
            names.append(part)
    return names


def _author_links(author: str, voices: dict) -> str:
    out = []
    for name in split_authors(author):
        slug = (voices or {}).get(name.lower(), "") or (voices or {}).get(name.split(",")[0].lower(), "")
        safe = html.escape(name)
        if slug:
            out.append(f'<a href="/voices/{slug}/" class="cc-author-link cc-article-author">'
                       f'<strong>{safe}</strong></a>')
        else:
            out.append(f'<span class="cc-author-link cc-article-author"><strong>{safe}</strong></span>')
    return ", ".join(out)


def _byline(a: dict, voices: dict) -> str:
    author = (a.get("author") or "").strip()
    source = (a.get("source_name") or a.get("source") or "").strip()
    bits = []
    if author and author.lower() != source.lower():
        bits.append(_author_links(author, voices))
    if source:
        bits.append(f"<span>{html.escape(source)}</span>")
    pub = (a.get("published_display") or "").strip()
    if pub:
        bits.append(f'<span class="cc-date-chip">{html.escape(pub)}</span>')
    return ' <span class="cc-meta-dot">·</span> '.join(bits)


def render_sections(sections: list[dict], voices: dict | None = None) -> str:
    """The marker block: a jump line, then one anchored list per section."""
    if not sections:
        return SECTIONS_START + SECTIONS_END
    lines = [SECTIONS_START,
             '<nav class="cc-arch-jump" aria-label="Sections on this page">',
             '<span class="cc-arch-jump-label">On this page</span>']
    lines += [f'<a href="#{s["id"]}">{html.escape(s["label"])}</a>' for s in sections]
    lines.append("</nav>")
    for i, s in enumerate(sections):
        sid = s["id"]
        alt = " alt" if i % 2 else ""
        lines.append(f'<section class="cc-arch-sec" id="{sid}" aria-labelledby="h-{sid}">')
        lines.append(f'<h2 id="h-{sid}" class="cc-tape{alt}">{html.escape(s["label"])}</h2>')
        lines.append('<div class="cc-article-list">')
        for n, a in enumerate(s["articles"], 1):
            url = a.get("url") or ""
            if not url:
                continue
            title = html.escape(byline_title(a) or a.get("title") or "")
            src = html.escape((a.get("source_name") or a.get("source") or "").strip(), quote=True)
            lines.append(
                '<article class="cc-article">'
                f'<div class="cc-article-num">{n}</div>'
                '<div class="cc-article-content">'
                f'<a href="{html.escape(url, quote=True)}" class="cc-article-title" target="_blank" '
                f'rel="noopener" data-pos="archive-{sid}" data-src="{src}">{title}</a>'
                f'<div class="cc-article-meta">{_byline(a, voices or {})}</div>'
                '</div></article>')
        lines.append("</div>")
        lines.append("</section>")
    # Same GA4 event as the homepage listener (link_url feeds fetch_click_counts.py).
    lines.append(
        "<script>document.addEventListener('click',function(e){"
        "var a=e.target.closest&&e.target.closest('.cc-arch-sec a[data-pos]');"
        "if(!a||typeof gtag!=='function')return;"
        "gtag('event','article_click',{article_title:a.textContent.trim().slice(0,100),"
        "article_source:a.getAttribute('data-src')||'',position:a.getAttribute('data-pos'),"
        "link_url:a.href,transport_type:'beacon'});});</script>")
    lines.append(SECTIONS_END)
    return "\n".join(lines)
