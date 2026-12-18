"""Shared chrome for every page that is not the homepage (Dec 2026).

The homepage (frontend/template.html) carries the approved design inline.
Every other page type keeps its own inline styles and loads
``docs/assets/site.css`` last in ``<head>``, which restyles the header,
masthead tagline, nav, section labels (black tape) and footer to match.

``apply_chrome(html)`` is the one function generators and the sweep script
(scripts/apply_site_skin.py) call before writing a page. It is idempotent and
touches chrome only:

1. the stylesheet link between ``CC-SITE-SKIN`` markers, right before
   ``</head>``, with a ``?v=`` hash of the file's content;
2. the masthead tagline (``TAGLINE``);
3. the footer (``footer_html()``: name, links, topic guides, supporting line);
4. the dead ``/#subscribe`` anchor (the signup box is ``/#cc-email-box``);
5. the top-bar back link label ("Today", matching the nav) and the archive
   list labels ("Top Stories", "The Day Before");
6. the header nav: moved out of the top bar where an old backfill nested it
   (14 archive pages from spring 2026), and added where a page had none
   (14 early Daily Pulse pages), and the old Resources dropdown replaced by
   plain Voices and About links (``flatten_nav()``; Archive is in the footer);
7. the inline Daily Digest signup at the end of ``<main>`` on edition, voice
   and topic pages and on the /topics/ index (``inline_signup_html()``,
   between ``CC-INLINE-SIGNUP`` markers; wired by ``docs/assets/signup.js``). On a topic page the heading
   leads with the Daily Digest and names the topic as one thing it covers
   (``signup_copy()``);
8. a compact signup box on every topic page and near the top of the Voices
   index (after the intro line), between ``CC-TOP-SIGNUP`` markers
   (``top_signup_html()``). A topic page with the richer top block keeps the
   box right after that block; every other topic page carries it after the
   debate overview (the framing paragraphs and the key questions), right
   before the debate (``_after_overview()``).

It never touches the homepage (``<body class="cc-home">``), pages with no
``cc-header`` (redirect stubs, the email draft) or anything in the body copy.
Breadcrumbs keep "Home".
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKIN_PATH = REPO_ROOT / "docs" / "assets" / "site.css"

TAGLINE = "Christian debates from every side"
SUPPORTING_LINE = "The range of views, fairly told. Curated every day."
SIGNUP_HREF = "/#cc-email-box"

SKIN_START = "<!-- CC-SITE-SKIN:START -->"
SKIN_END = "<!-- CC-SITE-SKIN:END -->"

_SKIN_RE = re.compile(r"[ \t]*" + re.escape(SKIN_START) + r".*?" + re.escape(SKIN_END) + r"\n?", re.S)
_TAGLINE_RE = re.compile(r"""(<(p|div)\s+class=(['"])cc-tagline\3\s*>)[^<]*(</\2>)""")
_FOOTER_RE = re.compile(r"""<footer\s+class=(['"])cc-footer\1[^>]*>.*?</footer>""", re.S)
_BACK_HOME_RE = re.compile(r"""(<div class="cc-top-bar">\s*<a href=['"]/['"][^>]*>)\s*(?:←|&larr;)\s*"""
                           r"""(?:Home|Christian Curator|Today's Digest)\s*(</a>)""")
_ARCHIVE_LABELS = (
    ('<div class="cc-day-label">Today&rsquo;s Best</div>', '<div class="cc-day-label">Top Stories</div>'),
    ('<div class="cc-yesterday-label">Yesterday&rsquo;s Best</div>',
     '<div class="cc-yesterday-label">The Day Before</div>'),
)


def skin_version() -> str:
    """Short content hash of site.css, used as the cache-busting ?v= value."""
    return hashlib.sha1(SKIN_PATH.read_bytes()).hexdigest()[:10]


def skin_link() -> str:
    return (f'{SKIN_START}<link rel="stylesheet" href="/assets/site.css?v={skin_version()}" />'
            f'{SKIN_END}')


def footer_topics() -> list[dict]:
    """The same topic guides the homepage footer links, in the same order."""
    from frontend.layout import FOOTER_TOPIC_SLUGS, homepage_topics
    return homepage_topics(FOOTER_TOPIC_SLUGS)


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def footer_html() -> str:
    """The shared footer: same links, order and supporting line as the homepage."""
    topics = "".join(f'<a href="/topics/{t["slug"]}/">{_esc(t["name"])}</a>\n' for t in footer_topics())
    return (
        '<footer class="cc-footer">\n'
        '<div class="cc-footer-name">Christian Curator</div>\n'
        '<nav class="cc-footer-nav" aria-label="Footer">\n'
        '<a href="/about/">About</a>\n'
        '<a href="/digest/">Daily Digest</a>\n'
        '<a href="/voices/">Voices</a>\n'
        '<a href="/archive/">Past editions</a>\n'
        f'<a href="{SIGNUP_HREF}">Subscribe</a>\n'
        '</nav>\n'
        '<nav class="cc-footer-topics" aria-label="Topic guides">\n'
        f'{topics}<a href="/topics/">All topics</a>\n'
        '</nav>\n'
        f'<div class="cc-footer-tagline">{SUPPORTING_LINE}</div>\n'
        '</footer>'
    )


CANONICAL_NAV = (
    '<nav class="cc-nav">\n'
    '<a href="/">Today</a>\n'
    '<!-- CC-TOPICS-DROPDOWN:START -->\n'
    '<a class="cc-nav-topics" href="/topics/">Topics</a>\n'
    '<!-- CC-TOPICS-DROPDOWN:END -->\n'
    '<a href="/voices/">Voices</a>\n'
    '<a href="/about/">About</a>\n'
    '</nav>'
)
# Until Dec 3 2026 Voices, About and Archive sat in a "Resources" dropdown.
# Voices and About are now plain top-level links; Archive lives in the footer.
_NAV_RE = re.compile(r'<nav\s+class=["\']cc-nav["\'][^>]*>.*?</nav>', re.S | re.I)
_RESOURCES_RE = re.compile(
    r'(?P<indent>[ \t]*)<div\s+class=["\']cc-nav-dropdown["\'][^>]*>\s*'
    r'<button[^>]*>\s*Resources\s*</button>\s*'
    r'(?:<div\s+class=["\']cc-nav-dropdown-menu["\'][^>]*>(?P<menu>.*?)</div>\s*)?</div>', re.S | re.I)


def _plain_links(m: re.Match) -> str:
    menu = m.group("menu") or ""

    def link(href: str, label: str) -> str:
        tag = re.search(r'<a\b[^>]*href=["\']%s["\'][^>]*>' % re.escape(href), menu)
        active = ' class="active"' if tag and "active" in tag.group(0) else ""
        return f'{m.group("indent")}<a href="{href}"{active}>{label}</a>'

    return link("/voices/", "Voices") + "\n" + link("/about/", "About")


def flatten_nav(html: str) -> str:
    """Replace the Resources dropdown in the top nav with Voices and About links.

    Works on any page or template (the homepage too), touches only the
    ``<nav class="cc-nav">`` block, keeps the active link, and is idempotent.
    """
    return _NAV_RE.sub(lambda n: _RESOURCES_RE.sub(_plain_links, n.group(0)), html, count=1)
_HEADER_RE = re.compile(r'(<header class="cc-header">)(.*?)(</header>)', re.S)
# Spring 2026 archive pages: an old backfill left the nav inside the top bar.
_NESTED_NAV_RE = re.compile(
    r'(<div class="cc-top-bar">(?:(?!</div>).)*?)(<nav class="cc-nav">.*?</nav>)\s*(</div>\s*'
    r'<div class="cc-masthead">.*?</div>)', re.S)


def _fix_header(m: re.Match) -> str:
    """Nav sits after the masthead; a header with no nav gets the canonical one."""
    inner = _NESTED_NAV_RE.sub(lambda n: n.group(1) + n.group(3) + "\n" + n.group(2), m.group(2))
    if '<nav class="cc-nav"' not in inner:
        inner = inner.rstrip() + "\n" + CANONICAL_NAV + "\n"
    return m.group(1) + inner + m.group(3)


# ── Inline Daily Digest signup (Dec 12 2026) ────────────────────────────────
# Edition pages (/archive/YYYY-MM-DD/), voice pages (/voices/<slug>/, hubs
# included) and topic pages (/topics/<slug>/) end their main content with one
# signup block. It posts to the same Worker as the homepage form, through
# docs/assets/signup.js. The /topics/ index ends with the same block (hidden
# source "topics-index", Dec 18 2026). The other index pages, About, the
# digest page and the 404 page get none (About and the digest page carry
# their own form; the Voices index has the compact box near its top).
SIGNUP_JS_PATH = REPO_ROOT / "docs" / "assets" / "signup.js"
SIGNUP_START = "<!-- CC-INLINE-SIGNUP:START -->"
SIGNUP_END = "<!-- CC-INLINE-SIGNUP:END -->"
SIGNUP_HEADING = "Get the Daily Digest"
SIGNUP_LINE = ("The day&rsquo;s lead stories, the Daily Pulse and the headlines in news, "
               "commentary and theology, by email each morning. Free.")

_SIGNUP_RE = re.compile(r"[ \t]*" + re.escape(SIGNUP_START) + r".*?" + re.escape(SIGNUP_END) + r"\n?", re.S)
_CANONICAL_TAG_RE = re.compile(r"<link\b[^>]*\brel=[\"']canonical[\"'][^>]*>", re.I)
_CANONICAL_PATH_RE = re.compile(r"""href=["']https?://[^/"']+(/[^"']*)["']""", re.I)
_SIGNUP_PAGE_RE = re.compile(r"^/(?:(archive)/(\d{4}-\d{2}-\d{2})|(voices|topics)/([a-z0-9][a-z0-9-]*))/$")
_SIGNUP_KIND = {"archive": "edition", "voices": "voice", "topics": "topic"}
TOPICS_INDEX_SOURCE = "topics-index"
_MAIN_END_RE = re.compile(r"[ \t]*</main>(?=\s*(?:<!--[^>]*-->\s*)*<footer\s+class=[\"']cc-footer[\"'])")


def signup_version() -> str:
    """Short content hash of signup.js, used as the cache-busting ?v= value."""
    return hashlib.sha1(SIGNUP_JS_PATH.read_bytes()).hexdigest()[:10]


def signup_source(html: str) -> str:
    """``edition:<day>``, ``voice:<slug>``, ``topic:<slug>`` or
    ``topics-index`` (the /topics/ index) from the page's canonical link; ""
    for any page that gets no inline signup."""
    tag = _CANONICAL_TAG_RE.search(html)
    path = _CANONICAL_PATH_RE.search(tag.group(0)) if tag else None
    if path and path.group(1) == "/topics/":
        return TOPICS_INDEX_SOURCE
    m = _SIGNUP_PAGE_RE.match(path.group(1)) if path else None
    if not m:
        return ""
    return f"{_SIGNUP_KIND[m.group(1) or m.group(3)]}:{m.group(2) or m.group(4)}"


# ── Signup copy by page (Dec 13 2026) ───────────────────────────────────────
# The daily email is one email for every reader, so no heading promises a
# topic-only or writer-only email. A topic page's box leads with the Daily
# Digest and names the topic as one thing it covers: "Get the Daily Digest.
# The best Christian writing, including on the end times." Voices pages do
# the same with "including from these voices". The phrase is the topic's
# display name from topics_data.py in lower case, with proper nouns kept; it
# follows "including on", so a phrase may open with "the". TOPIC_PHRASES
# holds the slugs whose display name does not read well inside the sentence.
# SIGNUP_LINE_SAME sits under those two-sentence headings and says the email
# is the same for everyone; SIGNUP_LINE_FREE sits under a writer's page.
SIGNUP_LINE_FREE = ("The Daily Digest is a free email each morning with the day&rsquo;s best "
                    "Christian writing in news, commentary and theology.")
SIGNUP_LINE_SAME = ("A free email each morning with news, commentary and theology. "
                    "Every reader gets the same edition.")
TOPIC_HEADING = "Get the Daily Digest. The best Christian writing, including on {phrase}."
VOICES_HEADING = "Get the Daily Digest. The best Christian writing, including from these voices."
VOICE_PAGE_HEADING = "Get the best Christian writing in your inbox"
VOICE_HUB_SLUGS = frozenset({"pastors", "theologians-scholars", "apologists", "bible-teachers",
                             "journalists", "ministry-leaders", "writers", "speakers-creators"})
PROPER_WORDS = frozenset({"AI", "Bible", "Christ", "Christian", "Christianity", "Christology", "God",
                          "Holy", "Israel", "Jesus", "Lord's", "Spirit", "Supper", "Trinity"})
TOPIC_PHRASES = {
    "artificial-intelligence": "Christianity and AI",
    "biblical-justice": "biblical justice",
    "christian-friendship": "Christian friendship",
    "complementarianism-egalitarianism": "men, women and the church",
    "eschatology": "the end times",
    "evangelicalism": "evangelicalism",
    "faith-deconstruction": "faith deconstruction",
    "mental-health": "mental health and the church",
    "pornography": "sexual purity",
    "spiritual-abuse": "spiritual abuse",
    "spiritual-disciplines": "the spiritual disciplines",
}
_TOPIC_NAMES: dict[str, str] | None = None


def _topic_names() -> dict[str, str]:
    global _TOPIC_NAMES
    if _TOPIC_NAMES is None:
        from frontend.topics_data import TOPICS
        _TOPIC_NAMES = {t["slug"]: t["name"] for t in TOPICS}
    return _TOPIC_NAMES


def topic_phrase(slug: str) -> str:
    """The topic as it reads mid-sentence ("the Lord's Supper", "Israel and
    prophecy"); "" for a slug topics_data.py does not know."""
    if slug in TOPIC_PHRASES:
        return TOPIC_PHRASES[slug]
    name = _topic_names().get(slug, "")
    words = [w if w in PROPER_WORDS else w.lower() for w in name.replace("&", "and").split()]
    return " ".join(words)


def signup_copy(source: str) -> tuple[str, str]:
    """(heading, one-line value statement) for a page's signup box. Both are
    plain text; ``&rsquo;`` is the only entity used."""
    kind, _, slug = source.partition(":")
    kind = kind.replace("-top", "")
    if kind == "topic":
        phrase = topic_phrase(slug)
        if phrase:
            phrase = _esc(phrase).replace("&#x27;", "&rsquo;").replace("'", "&rsquo;")
            return TOPIC_HEADING.format(phrase=phrase), SIGNUP_LINE_SAME
    if kind == "voices" or (kind == "voice" and slug in VOICE_HUB_SLUGS):
        return VOICES_HEADING, SIGNUP_LINE_SAME
    if kind == "voice":
        return VOICE_PAGE_HEADING, SIGNUP_LINE_FREE
    return SIGNUP_HEADING, SIGNUP_LINE


def _signup_form(source: str, email_id: str) -> str:
    return (
        '<form class="cc-inline-signup-form" action="/#cc-email-box" method="post" novalidate>\n'
        '<div class="cc-inline-signup-row">\n'
        f'<label class="cc-inline-signup-label" for="{email_id}">Your email address</label>\n'
        f'<input type="email" name="email" id="{email_id}" placeholder="Your email address"'
        ' required autocomplete="email" />\n'
        '<button type="submit">Subscribe</button>\n'
        '</div>\n'
        f'<input type="hidden" name="source" value="{_esc(source)}" />\n'
        '<input type="text" name="honeypot" value="" tabindex="-1" autocomplete="off" aria-hidden="true"'
        ' class="cc-inline-signup-hp" />\n'
        '</form>\n'
        '<div class="cc-inline-signup-msg" role="status"></div>\n'
        '<p class="cc-inline-signup-fine">No spam. Unsubscribe anytime. Protected by reCAPTCHA. Google '
        '<a href="https://policies.google.com/privacy" target="_blank" rel="noopener">Privacy</a> &amp; '
        '<a href="https://policies.google.com/terms" target="_blank" rel="noopener">Terms</a>.</p>\n'
    )


def _signup_script() -> str:
    return f'<script defer src="/assets/signup.js?v={signup_version()}"></script>\n'


def inline_signup_html(source: str) -> str:
    """The signup block: same Worker, reCAPTCHA and honeypot as the homepage form."""
    heading, line = signup_copy(source)
    return (
        f'{SIGNUP_START}\n'
        '<aside class="cc-inline-signup" aria-label="Daily Digest signup" data-pagefind-ignore>\n'
        f'<p class="cc-inline-signup-heading">{heading}</p>\n'
        f'<p class="cc-inline-signup-sub">{line}</p>\n'
        + _signup_form(source, "cc-inline-signup-email") + _signup_script() +
        '</aside>\n'
        f'{SIGNUP_END}\n'
    )


# ── Compact signup near the top (Dec 13 2026) ───────────────────────────────
# The Voices index gets it right after its intro line. A topic page with the
# richer top block (positions, Start here, a key number: a page with a
# data/topic_top/<slug>.json file) gets it right after that block. Every
# other topic page has only the jump links up there, so since Dec 18 2026 the
# box sits lower, after the debate overview (the cc-editorial framing
# paragraphs and the key questions) and right before the debate; a page
# without those sections keeps the box after the top block. It is the same form as
# the end-of-page block, wired by the same signup.js (a page that also has
# the end block loads the script there, once). Its styles travel inside the
# block, so site.css and its ?v= hash on every page do not move. The hidden
# source is "topic-top:<slug>" or "voices-top", so GA4 can tell the two boxes
# on a topic page apart; it stayed "topic-top:<slug>" when the box moved down,
# so the GA4 series is unbroken. The Worker reads only email, token and honeypot.
TOP_SIGNUP_START = "<!-- CC-TOP-SIGNUP:START -->"
TOP_SIGNUP_END = "<!-- CC-TOP-SIGNUP:END -->"
TOPIC_TOP_START = "<!-- CC-TOPIC-TOP:START -->"
TOPIC_TOP_END = "<!-- CC-TOPIC-TOP:END -->"
# Parts scripts/build_topic_top.py writes only from a data/topic_top file.
_RICH_TOP_RE = re.compile(r'class="cc-tt-(?:changed|glance|related|start|num)\b')
_SECTION_TAG_RE = re.compile(r"<section\b[^>]*>|</section\s*>", re.I)
_EDITORIAL_RE = re.compile(r"""<section\b[^>]*\bclass=(['"])cc-editorial\1[^>]*>""")
_KEY_QUESTIONS_RE = re.compile(r"""\s*<section\b[^>]*\bclass=(['"])cc-key-questions\1[^>]*>""")
_DEBATE_RE = re.compile(r"""<[a-z][a-z0-9]*\b[^>]*\bid=(['"])debate\1""")
_TOP_SIGNUP_RE = re.compile(r"[ \t]*" + re.escape(TOP_SIGNUP_START) + r".*?" + re.escape(TOP_SIGNUP_END) + r"\n?",
                            re.S)
_VOICES_INTRO_RE = re.compile(r"""<p\s+class=(['"])cc-page-desc\1[^>]*>.*?</p>[ \t]*\n?""", re.S)
_VOICES_INDEX_RE = re.compile(r"^/voices/$")
TOP_SIGNUP_CSS = (
    ".cc-top-signup{clear:both;background:#f1ebdc;border:1px solid #d9d0ba;border-left:5px solid #2C4A2E;"
    "padding:16px 20px 14px;margin:0 0 1.75rem;font-family:'Source Sans 3',sans-serif;text-align:left;"
    "position:relative;}"
    ".cc-top-signup .cc-inline-signup-heading{font-family:'Lora',Georgia,serif;font-weight:600;font-size:20px;"
    "line-height:1.25;color:#1a1a1a;margin:0;}"
    ".cc-top-signup .cc-inline-signup-sub{font-size:15px;line-height:1.5;color:#444;margin:5px 0 0;max-width:40em;}"
    ".cc-top-signup .cc-inline-signup-row{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px;max-width:520px;}"
    ".cc-top-signup .cc-inline-signup-label{position:absolute;width:1px;height:1px;margin:-1px;padding:0;"
    "overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0;}"
    ".cc-top-signup input[type=email]{flex:1 1 220px;min-width:0;font-family:inherit;font-size:16px;"
    "line-height:1.3;padding:8px 11px;border:1px solid #8a8271;background:#fff;color:#1a1a1a;border-radius:2px;}"
    ".cc-top-signup input[type=email]:focus{outline:2px solid #2C4A2E;outline-offset:1px;}"
    ".cc-top-signup button{font-family:inherit;font-weight:700;font-size:15px;line-height:1.3;padding:8px 18px;"
    "border:1px solid #2C4A2E;background:#2C4A2E;color:#fff;border-radius:2px;cursor:pointer;}"
    ".cc-top-signup button:hover{background:#3a5f3c;}"
    ".cc-top-signup button:disabled{opacity:0.7;cursor:default;}"
    ".cc-top-signup .cc-inline-signup-hp{position:absolute;left:-5000px;}"
    ".cc-top-signup .cc-inline-signup-msg{font-size:15px;margin:8px 0 0;}"
    ".cc-top-signup .cc-inline-signup-msg:empty{display:none;}"
    ".cc-top-signup .cc-inline-signup-msg.is-ok{color:#2C4A2E;font-weight:600;}"
    ".cc-top-signup .cc-inline-signup-msg.is-err{color:#b42318;}"
    ".cc-top-signup .cc-inline-signup-fine{font-size:12px;line-height:1.5;color:#6b6b6b;margin:8px 0 0;}"
    ".cc-top-signup .cc-inline-signup-fine a{color:inherit;text-decoration:underline;}"
    "@media print{.cc-top-signup{display:none;}}"
)


def top_signup_source(html: str) -> str:
    """``topic-top:<slug>`` on a topic page, ``voices-top`` on the Voices
    index; "" for any page that gets no box near the top."""
    tag = _CANONICAL_TAG_RE.search(html)
    path = _CANONICAL_PATH_RE.search(tag.group(0)) if tag else None
    if not path:
        return ""
    if _VOICES_INDEX_RE.match(path.group(1)):
        return "voices-top"
    m = _SIGNUP_PAGE_RE.match(path.group(1))
    return f"topic-top:{m.group(4)}" if m and m.group(3) == "topics" else ""


def top_signup_html(source: str, *, script: bool = False) -> str:
    """The compact box. ``script`` adds the signup.js tag, for a page with no
    end-of-page block to carry it."""
    heading, line = signup_copy(source)
    return (
        f'{TOP_SIGNUP_START}\n'
        '<aside class="cc-top-signup" aria-label="Daily Digest signup" data-pagefind-ignore>\n'
        f'<style>{TOP_SIGNUP_CSS}</style>\n'
        f'<p class="cc-inline-signup-heading">{heading}</p>\n'
        f'<p class="cc-inline-signup-sub">{line}</p>\n'
        + _signup_form(source, "cc-top-signup-email") + (_signup_script() if script else "") +
        '</aside>\n'
        f'{TOP_SIGNUP_END}\n'
    )


def _section_end(html: str, start: int) -> int:
    """Index just past the ``</section>`` that closes the ``<section>`` opening
    at ``start`` (nested sections are counted); -1 when it is never closed."""
    depth = 0
    for m in _SECTION_TAG_RE.finditer(html, start):
        depth += -1 if m.group(0).startswith("</") else 1
        if depth == 0:
            return m.end()
    return -1


def has_rich_top(html: str) -> bool:
    """True when the page's top block carries more than the jump links."""
    start, end = html.find(TOPIC_TOP_START), html.find(TOPIC_TOP_END)
    return start != -1 and end > start and bool(_RICH_TOP_RE.search(html, start, end))


def _after_overview(html: str) -> int:
    """Where the compact box goes on a topic page with a plain top block:
    just past the debate overview, meaning the cc-editorial section and the
    key questions (nested in it on most pages, the next section on the rest).
    -1 when the page has no single editorial section after the top block, a
    section is not closed, or the debate does not come after the overview."""
    top_end = html.find(TOPIC_TOP_END)
    opens = list(_EDITORIAL_RE.finditer(html))
    if top_end == -1 or len(opens) != 1 or opens[0].start() < top_end:
        return -1
    at = _section_end(html, opens[0].start())
    if at == -1:
        return -1
    key = _KEY_QUESTIONS_RE.match(html, at)
    if key:
        at = _section_end(html, key.end() - len(key.group(0).lstrip()))
        if at == -1:
            return -1
    debate = _DEBATE_RE.search(html, top_end)
    if debate and debate.start() < at:
        return -1
    return at


def _apply_top_signup(html: str, *, script: bool) -> str:
    """Put the compact box on a topic page (after the richer top block, else
    after the debate overview, else after the plain top block) or after the
    Voices intro line. A page with no anchor (or more than one) gets no box."""
    source = top_signup_source(html)
    if not source:
        return html
    block = top_signup_html(source, script=script)
    if source == "voices-top":
        if len(_VOICES_INTRO_RE.findall(html)) != 1:
            return html
        return _VOICES_INTRO_RE.sub(lambda m: m.group(0).rstrip("\n") + "\n" + block, html, count=1)
    if html.count(TOPIC_TOP_END) != 1:
        return html
    at = -1 if has_rich_top(html) else _after_overview(html)
    if at != -1:
        return html[:at] + "\n" + block.rstrip("\n") + html[at:]
    return html.replace(TOPIC_TOP_END, TOPIC_TOP_END + "\n" + block.rstrip("\n"), 1)


def _apply_inline_signup(html: str) -> str:
    """Put the signup block at the end of ``<main>``, right above the footer,
    and the compact box on topic pages and the Voices index."""
    html = _SIGNUP_RE.sub("", html)
    html = _TOP_SIGNUP_RE.sub("", html)
    source = signup_source(html)
    if not source:
        return _apply_top_signup(html, script=True)
    block = inline_signup_html(source)
    if len(_MAIN_END_RE.findall(html)) == 1:
        html = _MAIN_END_RE.sub(lambda m: block + m.group(0), html, count=1)
    # Two topic pages (religious-liberty, spiritual-abuse) carry the footer
    # inside <main>, above their last sections: the block still ends <main>.
    elif html.count("</main>") == 1:
        html = html.replace("</main>", block + "</main>", 1)
    return _apply_top_signup(html, script=SIGNUP_START not in html)


def wants_chrome(html: str) -> bool:
    """True for a full site page other than the homepage."""
    if 'class="cc-home"' in html or "</head>" not in html:
        return False
    return 'class="cc-header"' in html


def apply_chrome(html: str) -> str:
    """Return ``html`` with the shared skin link, tagline and footer. Idempotent."""
    if not wants_chrome(html):
        return html
    html = _SKIN_RE.sub("", html)
    html = html.replace("</head>", skin_link() + "\n</head>", 1)
    html = _HEADER_RE.sub(_fix_header, html, count=1)
    html = flatten_nav(html)
    html = _TAGLINE_RE.sub(lambda m: m.group(1) + TAGLINE + m.group(4), html)
    if len(_FOOTER_RE.findall(html)) == 1:
        footer = footer_html()
        html = _FOOTER_RE.sub(lambda m: footer, html)
    html = html.replace('href="/#subscribe"', f'href="{SIGNUP_HREF}"')
    html = _apply_inline_signup(html)
    html = _BACK_HOME_RE.sub(lambda m: m.group(1) + "← Today" + m.group(2), html)
    # An archive page is read on later days, so its lists are not "today's".
    for old, new in _ARCHIVE_LABELS:
        html = html.replace(old, new)
    return html
