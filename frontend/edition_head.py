"""<title>, meta description and social tags for a day's edition page.

One function reads the finished page and writes its head, so the daily run
(``render_archive_page``) and the backfill (``scripts/fix_edition_pages.py``)
always agree and a second pass changes nothing.

- A day with a Pulse: ``Daily Pulse, <Month D, YYYY>: <short topic> | Christian
  Curator`` (``pulse_block.pulse_topic``); the description is the Pulse's first
  complete sentence.
- A board only day: ``<Month D, YYYY>: <lead headline> | Christian Curator``;
  the description names the lead story and the next one or two. A link roundup
  or a deals post that happened to sit first is passed over for the day's
  first real headline.
- og:title, og:description, twitter:title and twitter:description repeat them
  (the three twitter tags are added after the og block where a page has none).

Only those tags change. "Daily Digest" is the email and the digest page, never
an edition page.
"""
from __future__ import annotations

import html
import re
from datetime import date

from curator.headline_voice import hard_reject
from frontend import pulse_block as pb

SITE_SUFFIX = " | Christian Curator"
TITLE_LIMIT = 70          # characters of title text before the site suffix
DESCRIPTION_LIMIT = 155

_TITLE_RE = re.compile(r"<title>.*?</title>", re.S)
_META_RE = {
    "description": re.compile(r'<meta name="description" content="[^"]*"\s*/?>'),
    "og:title": re.compile(r'<meta property="og:title" content="[^"]*"\s*/?>'),
    "og:description": re.compile(r'<meta property="og:description" content="[^"]*"\s*/?>'),
    "og:image": re.compile(r'<meta property="og:image" content="[^"]*"\s*/?>'),
    "twitter:card": re.compile(r'<meta name="twitter:card" content="[^"]*"\s*/?>'),
    "twitter:title": re.compile(r'<meta name="twitter:title" content="[^"]*"\s*/?>'),
    "twitter:description": re.compile(r'<meta name="twitter:description" content="[^"]*"\s*/?>'),
}
_HEADLINE_RE = re.compile(r'class="cc-(?:lead|article)-title"[^>]*>\s*(.*?)\s*</a>', re.S)
_YESTERDAY_RE = re.compile(r'id="yesterday"|class="cc-yesterday-heading"')
_TRAILING = frozenset("""a an the and or but nor of to in on for with at by from as than that which who is are
    was were be its their his her our your this these those not no so into over about how why what when
    against before after between through under without if while because until toward towards upon per via""".split())
# Link roundups, deals posts and numbered episodes: never the headline a day is known by.
_ROUNDUP_RE = re.compile(
    r"^(?:weekend )?a la carte\b|^works (?:&|and) wonders\b|^episode \d+|\bnew and notable\b|\bdeals\b"
    r"|^spurgeon saturday|\band more$|^free \w+ for\b", re.I)


def is_roundup(headline: str) -> bool:
    return bool(_ROUNDUP_RE.search(headline) or hard_reject(headline)) or not headline[:1].isalnum() \
        and headline[:1] not in "“\"'‘"


def story_headlines(headlines: list[str]) -> list[str]:
    """The day's headlines with roundups dropped (all of them when nothing else ran)."""
    kept = [h for h in headlines if not is_roundup(h)]
    return kept or headlines


def _display(day_iso: str) -> str:
    try:
        return date.fromisoformat(day_iso).strftime("%B %-d, %Y")
    except ValueError:
        return day_iso


def _clean(text: str) -> str:
    """Plain text with no dashes: tags out, entities decoded, spaces folded."""
    text = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    text = re.sub(r"\s*[\u2014\u2013]\s*", ", ", text)
    return re.sub(r"\s+", " ", text).strip()


def day_headlines(page_html: str) -> list[str]:
    """The day's own headlines, lead first (never The Day Before list)."""
    cut = _YESTERDAY_RE.search(page_html)
    body = page_html[:cut.start()] if cut else page_html
    out = []
    for raw in _HEADLINE_RE.findall(body):
        text = _clean(raw)
        if text and text not in out:
            out.append(text)
    return out


def short_headline(headline: str, limit: int) -> str:
    """A headline within ``limit`` characters, never cut mid-word.

    A long headline stops at its own "?" or ":" when the first part stands
    alone; otherwise it is cut at a word boundary and closes with "...".
    """
    headline = headline.strip().rstrip(".")
    if len(headline) <= limit:
        return headline
    for mark in ("? ", ": "):
        head = headline[:limit + 1].rsplit(mark, 1)[0] if mark in headline[:limit + 1] else ""
        if len(head.split()) >= 3:
            return head + ("?" if mark == "? " else "")
    words = headline[:limit - 2].rsplit(" ", 1)[0].split()
    while len(words) > 3 and words[-1].lower().strip(",;:'\"(") in _TRAILING:
        words.pop()
    return " ".join(words).rstrip(",;:-( ") + "..."


def edition_head(page_html: str, day_iso: str) -> tuple[str, str]:
    """(title text with the site suffix, description) for the page as rendered."""
    when = _display(day_iso)
    pulse = pb.extract_pulse(page_html) if pb.page_has_pulse(page_html) else None
    if pulse:
        block = pb.PULSE_RE.search(page_html).group(0)
        topics = [{"slug": slug, "label": label}
                  for slug, label in re.findall(r'<a href="/topics/([^"]+)/">(.*?)</a>', block)]
        related = [{"slug": slug, "shared_themes": [html.unescape(themes)]}
                   for slug, themes in re.findall(r'<li><a href="/archive/(\d{4}-\d\d-\d\d)/[^"]*">[^<]*</a>: (.*?)</li>', block)]
        lead = f"Daily Pulse, {when}"
        topic = pb.pulse_topic(pulse["paragraphs_html"], topics, related,
                               max_chars=TITLE_LIMIT - len(lead) - 2)
        title = f"{lead}: {topic}" if topic else lead
        description = pb.pulse_description(pulse["paragraphs_html"], DESCRIPTION_LIMIT)
        return title + SITE_SUFFIX, description

    first = day_headlines(page_html)
    headlines = story_headlines(first)
    if not headlines:
        return (f"Christian Curator, {when}",
                f"The Christian Curator edition for {when}: the day's reading on theology, church life and culture.")
    title = f"{when}: {short_headline(headlines[0], TITLE_LIMIT - len(when) - 2)}"
    return title + SITE_SUFFIX, board_description(headlines, when, led=headlines[0] == first[0])


def board_description(headlines: list[str], when: str, limit: int = DESCRIPTION_LIMIT, led: bool = True) -> str:
    """The lead story and what ran beside it, in whole headlines where they fit.

    ``led`` is False when the page's first item was a roundup: the first real
    headline is then named without calling it the lead.
    """
    lead = headlines[0].rstrip(".")
    if not led or lead.endswith(("?", "!")):
        intro = f"In the edition for {when}: " if not led else f"Leading the edition for {when}: "
        opener = intro + short_headline(lead, limit - len(intro))
        opener = opener if opener.endswith(("?", "!", "...")) else opener + "."
    else:
        tail = f" leads the edition for {when}."
        opener = short_headline(lead, limit - len(tail)) + tail
    if len(opener) > limit:
        return pb.clip_text(opener, limit)
    for count in (2, 1):
        also = [h.rstrip(".") for h in headlines[1:1 + count]]
        if len(also) < count:
            continue
        text = f"{opener} Also that day: {'; '.join(also)}"
        text = text if text.endswith(("?", "!")) else text + "."
        if len(text) <= limit:
            return text
    return opener


def _set_meta(head: str, key: str, tag: str, after: str | None) -> str:
    if _META_RE[key].search(head):
        return _META_RE[key].sub(lambda m: tag, head, count=1)
    anchor = _META_RE[after].search(head) if after else None
    if not anchor:
        return head
    return head[:anchor.end()] + "\n  " + tag + head[anchor.end():]


def apply_edition_head(page_html: str, day_iso: str) -> str:
    """The page with its title, description and social tags set. Nothing else changes."""
    if "</head>" not in page_html or not _TITLE_RE.search(page_html):
        return page_html
    head, rest = page_html.split("</head>", 1)
    title, description = edition_head(page_html, day_iso)
    # Attribute values sit in double quotes, so an apostrophe stays an apostrophe.
    t, d = (html.escape(x, quote=True).replace("&#x27;", "'") for x in (title, description))
    head = _TITLE_RE.sub(lambda m: f"<title>{t}</title>", head, count=1)
    head = _set_meta(head, "description", f'<meta name="description" content="{d}" />', None)
    head = _set_meta(head, "og:title", f'<meta property="og:title" content="{t}" />', None)
    head = _set_meta(head, "og:description", f'<meta property="og:description" content="{d}" />', "og:title")
    # Pages published before Dec 3 2026 had no twitter tags: they go after the og block.
    after_og = "og:image" if _META_RE["og:image"].search(head) else "og:description"
    if not _META_RE["twitter:card"].search(head):
        head = _set_meta(head, "twitter:card", '<meta name="twitter:card" content="summary_large_image" />', after_og)
    head = _set_meta(head, "twitter:title", f'<meta name="twitter:title" content="{t}" />', "twitter:card")
    head = _set_meta(head, "twitter:description", f'<meta name="twitter:description" content="{d}" />',
                     "twitter:title")
    return head + "</head>" + rest
