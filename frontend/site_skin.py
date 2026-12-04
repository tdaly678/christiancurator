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
   plain Voices and About links (``flatten_nav()``; Archive is in the footer).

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
    html = _BACK_HOME_RE.sub(lambda m: m.group(1) + "← Today" + m.group(2), html)
    # An archive page is read on later days, so its lists are not "today's".
    for old, new in _ARCHIVE_LABELS:
        html = html.replace(old, new)
    return html
