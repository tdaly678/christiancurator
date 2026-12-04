"""The Daily Pulse on the day's edition page, and the /daily/ redirect stub.

Since Dec 3 2026 there is one page per day: /archive/YYYY-MM-DD/ carries the
full Daily Pulse (when the day has one) above the board. /daily/YYYY-MM-DD/,
where the Pulse used to live, is a short redirect stub pointing at it.

- ``render_pulse_block()`` builds the block between the CC-DAILY-PULSE markers
  (anchor ``#daily-pulse``, a "The Daily Pulse" tape label, every paragraph,
  then the related days and topic guides the old Pulse page showed). It carries
  its own small style block, so already published pages need no other change.
- ``insert_pulse_block()`` puts it at the top of a published edition page, or
  replaces it in place. Nothing else on the page is touched.
- ``extract_pulse()`` reads the Pulse back out of an edition page, or out of an
  old standalone /daily/ page (used by the one-time backfill).
- ``daily_redirect_stub()`` is the page written at /daily/YYYY-MM-DD/.
"""
from __future__ import annotations

import html
import re
from datetime import date

from curator.headline_voice import strip_dashes

SITE = "https://www.christiancurator.com"
PULSE_ANCHOR = "daily-pulse"
PULSE_LABEL = "The Daily Pulse"
PULSE_START = "<!-- CC-DAILY-PULSE:START -->"
PULSE_END = "<!-- CC-DAILY-PULSE:END -->"
PULSE_RE = re.compile(re.escape(PULSE_START) + r".*?" + re.escape(PULSE_END), re.S)

# Where the block goes on a published edition page: first thing in the body.
_BODY_OPEN = "<div data-pagefind-body>"

# A link to another day's Pulse, written before the merge.
_OLD_PULSE_HREF_RE = re.compile(
    r'href="(?:https?://(?:www\.)?christiancurator\.com)?/daily/(\d{4}-\d{2}-\d{2})/?"')

_STYLE = (
    "<style>"
    ".cc-edition-pulse{margin:1.75rem 0 2.5rem;padding-bottom:1.5rem;border-bottom:1px solid #e3d6b8;}"
    ".cc-edition-pulse-head{display:flex;align-items:center;justify-content:space-between;gap:12px;"
    "margin-bottom:0.5rem;}"
    ".cc-edition-pulse-date{font-size:14px;color:#5c574d;}"
    ".cc-edition-pulse-body p{font-family:'Lora',Georgia,serif;font-size:18px;line-height:1.7;"
    "color:#141414;margin:0 0 1.1rem;}"
    ".cc-edition-pulse-body a,.cc-edition-pulse-more a{color:#2C4A2E;text-decoration:underline;"
    "text-decoration-thickness:1px;text-underline-offset:3px;}"
    ".cc-edition-pulse-more{font-size:14.5px;line-height:1.6;color:#5c574d;margin-top:0.75rem;}"
    ".cc-edition-pulse-more strong{color:#141414;font-weight:600;}"
    ".cc-edition-pulse-more ul{list-style:none;margin:0.25rem 0 0;padding:0;}"
    ".cc-edition-pulse-more li{margin:0 0 0.35rem;}"
    "</style>"
)


def edition_href(day_iso: str, absolute: bool = False) -> str:
    """The day's edition page, at its Daily Pulse."""
    return f"{SITE if absolute else ''}/archive/{day_iso}/#{PULSE_ANCHOR}"


def retarget_pulse_links(fragment: str) -> str:
    """Point links at another day's old /daily/ page to that day's edition."""
    return _OLD_PULSE_HREF_RE.sub(lambda m: f'href="{edition_href(m.group(1), absolute=True)}"', fragment)


def _display(day_iso: str) -> str:
    try:
        return date.fromisoformat(day_iso).strftime("%B %-d, %Y")
    except ValueError:
        return day_iso


_TAG_RE = re.compile(r"<[^>]+>")


def pulse_without_dashes(paragraph_html: str) -> str:
    """House rule: Pulse copy carries no em or en dashes (older Pulses did).

    Tags are set aside first, so a link's address is never touched.
    """
    if "\u2014" not in paragraph_html and "\u2013" not in paragraph_html:
        return paragraph_html
    tags: list[str] = []

    def hide(m):
        tags.append(m.group(0))
        return f"\ue000{len(tags) - 1}\ue001"

    text = strip_dashes(_TAG_RE.sub(hide, paragraph_html))
    return re.sub("\ue000(\\d+)\ue001", lambda m: tags[int(m.group(1))], text)


def render_pulse_block(paragraphs_html: list[str] | None, day_iso: str = "",
                       related_days: list[dict] | None = None,
                       matched_topics: list[dict] | None = None) -> str:
    """The full Pulse for the top of an edition page. "" when there is no Pulse."""
    if isinstance(paragraphs_html, str):  # never loop over a string: that prints letters
        paragraphs_html = [paragraphs_html]
    paragraphs = [p.strip() for p in (paragraphs_html or []) if p and p.strip()]
    if not paragraphs:
        return ""
    lines = [
        PULSE_START,
        f'<section class="cc-edition-pulse" id="{PULSE_ANCHOR}" aria-labelledby="h-{PULSE_ANCHOR}">',
        _STYLE,
        '<div class="cc-edition-pulse-head">',
        f'<h2 id="h-{PULSE_ANCHOR}" class="cc-tape">{PULSE_LABEL}</h2>',
    ]
    if day_iso:
        lines.append(f'<div class="cc-edition-pulse-date">{_display(day_iso)}</div>')
    lines.append("</div>")
    lines.append('<div class="cc-edition-pulse-body">')
    lines += [f"<p>{pulse_without_dashes(retarget_pulse_links(p))}</p>" for p in paragraphs]
    lines.append("</div>")

    related = [d for d in (related_days or []) if d.get("slug")]
    if related:
        lines.append('<div class="cc-edition-pulse-more cc-edition-pulse-related">')
        lines.append("<strong>Continue the conversation</strong>")
        lines.append("<ul>")
        for d in related:
            themes = ", ".join(t for t in (d.get("shared_themes") or []) if t)
            label = html.escape(d.get("date") or _display(d["slug"]))
            tail = f": {html.escape(themes)}" if themes else ""
            lines.append(f'<li><a href="{edition_href(d["slug"])}">{label}</a>{tail}</li>')
        lines.append("</ul>")
        lines.append("</div>")

    topics = [t for t in (matched_topics or []) if t.get("slug")]
    if topics:
        links = " &middot; ".join(
            f'<a href="/topics/{html.escape(t["slug"], quote=True)}/">'
            f'{html.escape(html.unescape(t.get("label") or t["slug"]))}</a>'
            for t in topics)
        lines.append(f'<p class="cc-edition-pulse-more cc-edition-pulse-topics">'
                     f"<strong>Go deeper</strong> {links}</p>")

    lines.append("</section>")
    lines.append(PULSE_END)
    return "\n".join(lines)


def page_has_pulse(page_html: str) -> bool:
    return PULSE_START in page_html


def insert_pulse_block(page_html: str, block: str) -> str:
    """Put ``block`` at the top of an edition page, or refresh it in place.

    Returns the page unchanged when it has nowhere to put the block.
    """
    if not block:
        return page_html
    if PULSE_START in page_html:
        return PULSE_RE.sub(lambda m: block, page_html, count=1)
    if _BODY_OPEN not in page_html:
        return page_html
    return page_html.replace(_BODY_OPEN, f"{_BODY_OPEN}\n\n    {block}\n", 1)


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\)]+)\)")


def _paragraphs(body: str) -> list[str]:
    return [p.strip() for p in re.findall(r"<p>(.*?)</p>", body, re.S) if p.strip()]


def extract_pulse(page_html: str) -> dict | None:
    """Read the Pulse from an edition page or an old standalone /daily/ page.

    Returns ``{"paragraphs_html", "related_days", "matched_topics"}`` or None.
    """
    m = PULSE_RE.search(page_html)
    if m:
        body = re.search(r'<div class="cc-edition-pulse-body">(.*?)</div>', m.group(0), re.S)
        paragraphs = _paragraphs(body.group(1)) if body else []
        return {"paragraphs_html": paragraphs, "related_days": [], "matched_topics": []} if paragraphs else None

    body = re.search(r'<div class="cc-daily-body">(.*?)</div>', page_html, re.S)
    if not body:
        return None
    paragraphs = _paragraphs(body.group(1))
    raw = re.findall(r"<p>(.*?)</p>", body.group(1), re.S)
    if len(raw) > 20 and all(len(r) <= 1 for r in raw):
        # Three days were published one letter per paragraph (the Pulse came
        # back as a string). Two can be put back together; on the third only
        # one copy of each letter survived, so there is no Pulse to read.
        text = "".join(raw).strip()
        if " " not in text:
            return None
        paragraphs = [_MD_LINK_RE.sub(r'<a href="\2" target="_blank" rel="noopener">\1</a>', p.strip())
                      for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return None

    related = []
    for item in re.findall(r'<article class="cc-related-item">(.*?)</article>', page_html, re.S):
        slug = re.search(r"/daily/(\d{4}-\d{2}-\d{2})/", item)
        when = re.search(r'<div class="cc-related-date">(.*?)</div>', item, re.S)
        themes = re.search(r'<div class="cc-related-themes">(.*?)</div>', item, re.S)
        if not slug:
            continue
        related.append({
            "slug": slug.group(1),
            "date": html.unescape(when.group(1).strip()) if when else "",
            "shared_themes": [html.unescape(t.strip()) for t in themes.group(1).split("·") if t.strip()]
            if themes else [],
        })

    topics = []
    deeper = page_html.split(">Go Deeper</div>", 1)
    if len(deeper) == 2:
        for slug, label in re.findall(r'<a href="/topics/([a-z0-9-]+)/"[^>]*>\s*(.*?)\s*<span', deeper[1], re.S):
            topics.append({"slug": slug, "label": html.unescape(label.strip())})

    return {"paragraphs_html": paragraphs, "related_days": related, "matched_topics": topics}


STUB_MARK = 'data-cc-daily-redirect'


def daily_redirect_stub(day_iso: str, pulse: bool = True) -> str:
    """The page at /daily/YYYY-MM-DD/: it sends the reader to the day's edition.

    ``pulse=False`` is for a day whose edition page is board only (2026-11-29):
    the stub then lands on the top of the page, not on a missing anchor.
    """
    target = f"/archive/{day_iso}/"
    landing = f"{target}#{PULSE_ANCHOR}" if pulse else target
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" {STUB_MARK}>\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        f"  <title>Daily Pulse, {_display(day_iso)} | Christian Curator</title>\n"
        '  <meta name="robots" content="noindex, follow" />\n'
        f'  <link rel="canonical" href="{SITE}{target}" />\n'
        f'  <meta http-equiv="refresh" content="0; url={landing}" />\n'
        "</head>\n"
        '<body style="font-family:Georgia,serif;background:#FAF2DF;color:#141414;'
        'max-width:560px;margin:4rem auto;padding:0 20px;line-height:1.6;">\n'
        + (f"  <p>This edition has moved. The Daily Pulse for {_display(day_iso)} is now part of that day&rsquo;s "
           f'edition: <a href="{landing}" style="color:#2C4A2E;">read it here</a>.</p>\n' if pulse else
           f"  <p>This page has moved. The edition for {_display(day_iso)} is here: "
           f'<a href="{landing}" style="color:#2C4A2E;">read it here</a>.</p>\n')
        +
        "</body>\n"
        "</html>\n"
    )


def daily_index_stub() -> str:
    """The page at /daily/: the old Pulse section now lives under Past editions."""
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" {STUB_MARK}>\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        "  <title>Past editions | Christian Curator</title>\n"
        '  <meta name="robots" content="noindex, follow" />\n'
        f'  <link rel="canonical" href="{SITE}/archive/" />\n'
        '  <meta http-equiv="refresh" content="0; url=/archive/" />\n'
        "</head>\n"
        '<body style="font-family:Georgia,serif;background:#FAF2DF;color:#141414;'
        'max-width:560px;margin:4rem auto;padding:0 20px;line-height:1.6;">\n'
        "  <p>The Daily Pulse has moved. Each day&rsquo;s Pulse is now part of that day&rsquo;s edition: "
        '<a href="/archive/" style="color:#2C4A2E;">see Past editions</a>.</p>\n'
        "</body>\n"
        "</html>\n"
    )


def is_daily_stub(page_html: str) -> bool:
    return STUB_MARK in page_html
