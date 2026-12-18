"""/digest/ is today's edition (Dec 18 2026).

The Daily Digest page carries the homepage's Lead, Daily Pulse, signup band
and board under its own address, title and canonical link, says what it is in
one line, links today's edition, the archive and the front page, and reports
signups with source "digest". These tests cover the template, the generator
(frontend.render_digest_page), the published page and the offline re-render
helper.
"""
from __future__ import annotations

import hashlib
import re
import sys
from datetime import date
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import frontend  # noqa: E402
from curator.original_titles import byline_title  # noqa: E402
from frontend import site_skin as skin  # noqa: E402
from frontend.bylines import register_filters  # noqa: E402
import rerender_digest_offline as offline  # noqa: E402

TEMPLATE = ROOT / "frontend" / "digest_template.html"
HOME_TEMPLATE = ROOT / "frontend" / "template.html"
PAGE = ROOT / "docs" / "digest" / "index.html"
DASH_RE = re.compile("[\\u2013\\u2014]|&mdash;|&ndash;|&#821[12];")
INTRO = ("<strong>The Daily Digest</strong> is today&rsquo;s edition of Christian Curator: "
         "the lead story, the Daily Pulse and the day&rsquo;s headlines.")
SUCCESS = "You're subscribed to the Daily Digest."
VOICES = {"jane doe": "jane-doe"}


def art(n, **kw):
    a = {"url": f"https://example.org/{n}", "title": f"Publisher headline {n}",
         "rewritten_title": f"Front Page Headline {n}", "source_name": f"Outlet {n}",
         "author": "Jane Doe", "summary": f"Summary of piece {n}."}
    a.update(kw)
    return a


def make_layout():
    return {
        "lead": art(1), "subleads": [art(2), art(3), art(4)],
        "board": [{"key": "church", "label": "Church & Theology", "articles": [art(10), art(11)]},
                  {"key": "commentary", "label": "Commentary & Debate", "articles": [art(20)]},
                  {"key": "news", "label": "News", "articles": [art(30)]}],
        "worth_your_time": [art(40)],
        "debate": [{"topic": "A question", "label_a": "For", "label_b": "Against", "a": art(50), "b": art(51)}],
        "watch_listen": [art(60, media_format="podcast", duration_display="15 min"),
                         art(61, media_format="video")],
        "pinned_video": None,
        "research": [{"url": "https://example.org/r", "title": "A survey", "source_name": "Pew Research"}],
        "siblings": {"https://example.org/1": [{"url": "https://example.org/s", "source_name": "RNS",
                                                "title": "Same story"}]},
    }


PULSE = {"subject": "What the gospel is for", "slug": "2026-12-18",
         "paragraphs_html": ["First paragraph of the Pulse.", "Second paragraph."]}
TOPICS = [{"slug": "prayer", "name": "Prayer & Fasting", "category": "Spiritual Formation",
           "hook": "A hook?", "summary": "A plain summary.", "articles": [art(70), art(71)]}]


def env():
    e = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    e.tests["contains"] = lambda value, item: item in (value or [])
    e.filters["strip_html"] = lambda v: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(v or ""))).strip()
    e.filters["article_anchor"] = lambda u: "a" + hashlib.md5((u or "").encode()).hexdigest()[:8]
    e.filters["format_author_links"] = frontend.format_author_links
    e.filters["pub_title"] = byline_title
    register_filters(e)
    return e


def shared(**kw):
    ctx = {"layout": make_layout(), "daily_summary": PULSE,
           "article_topic_map": {"https://example.org/1": {"slug": "prayer", "name": "Prayer"}},
           "per_section": 5, "updated_label": "Updated 5:07 AM ET", "date": "December 18, 2026",
           "weekday": "Friday", "voices_by_name": VOICES}
    ctx.update(kw)
    return ctx


def render_digest(**kw):
    ctx = shared(iso_date="2026-12-18", featured_topics=TOPICS, yesterday_articles=[art(80), art(81)],
                 yesterday_iso="2026-12-17")
    ctx.update(kw)
    return env().get_template("digest_template.html").render(**ctx)


def render_home(**kw):
    return env().get_template("template.html").render(**shared(today_iso="2026-12-18", **kw))


@pytest.fixture(scope="module")
def digest():
    return render_digest()


# ── the template ────────────────────────────────────────────────────────────

def test_identity_title_and_canonical(digest):
    assert "<title>Daily Digest, December 18, 2026 | Christian Curator</title>" in digest
    assert '<link rel="canonical" href="https://www.christiancurator.com/digest/" />' in digest
    assert '<meta property="og:url" content="https://www.christiancurator.com/digest/" />' in digest
    assert '<body class="cc-digest">' in digest and 'class="cc-home"' not in digest
    desc = re.search(r'<meta name="description" content="([^"]*)"', digest).group(1)
    assert desc.startswith("The Daily Digest is today's edition of Christian Curator") and len(desc) <= 155


def test_intro_line_says_what_the_page_is(digest):
    assert digest.count(INTRO) == 1
    intro = digest[digest.index('<section class="cc-digest-intro"'):digest.index("<!-- LEAD + DAILY PULSE -->")]
    assert digest.index(INTRO) < digest.index('class="cc-lead"')
    assert "#" not in re.sub(r"<[^>]+>", "", intro)  # no hashtags
    assert not DASH_RE.search(intro)


def test_links_to_todays_edition_archive_and_homepage(digest):
    links = digest[digest.index('class="cc-digest-links"'):digest.index("<!-- LEAD + DAILY PULSE -->")]
    assert '<a href="/archive/2026-12-18/"' in links and "Today&rsquo;s full edition, December 18, 2026" in links
    assert re.search(r'<a href="/archive/"[^>]*>Past editions</a>', links)
    assert re.search(r'<a href="/"[^>]*>Front page</a>', links)
    assert '<a class="cc-more" href="/archive/2026-12-17/" data-pos="digest-archive">Yesterday&rsquo;s edition</a>' in digest


def test_lead_pulse_signup_band_and_board_in_homepage_order(digest):
    marks = ['class="cc-digest-intro"', '<section class="cc-front"', '<article class="cc-lead"',
             'class="cc-subleads"', '<aside class="cc-pulse"', '<section class="cc-signup-top"',
             'class="cc-sec cc-sec-church"', 'class="cc-sec cc-sec-commentary"', 'class="cc-sec cc-sec-news"',
             'class="cc-sec cc-wyt"', 'class="cc-sec cc-sec-wide cc-debate"', 'id="watch-listen"',
             'class="cc-sec cc-research"', '<section id="cc-email-box"', '<section class="cc-featured"',
             'class="cc-sec cc-yesterday"', "</main>"]
    positions = [digest.index(m) for m in marks]
    assert positions == sorted(positions)
    assert "Front Page Headline 1</a>" in digest  # the Lead shows the front page's headline
    assert "<p>First paragraph of the Pulse.</p>" in digest and "Second paragraph." not in digest
    assert 'href="/archive/2026-12-18/#daily-pulse">Read the full Pulse</a>' in digest
    assert 'href="/archive/2026-12-18/#church-theology">More Church &amp; Theology</a>' in digest


def test_edition_sections_are_the_homepages_own(digest):
    """Same layout in, same Lead, Pulse and board out: the digest can not
    drift from the front page."""
    assert offline.edition_region(digest) == offline.edition_region(render_home())
    assert '<article class="cc-lead"' in offline.edition_region(digest)


def test_signup_forms_report_source_digest_and_new_success_copy(digest):
    forms = re.findall(r"<form\b[^>]*>", digest)
    assert len(forms) == 2 and all('data-source="digest"' in f for f in forms)
    assert 'id="cc-signup-form-top"' in forms[0] and 'id="cc-signup-form"' in forms[1]
    assert "source: form.getAttribute('data-source') || 'digest'" in digest
    assert "gtag('event', 'signup'" in digest
    assert digest.count(SUCCESS) == 2
    assert "confirmation email" not in digest and "Check your inbox" not in digest
    for box in ("cc-signup-success-top", "cc-signup-success"):
        block = re.search(r'<div id="%s"[^>]*>(.*?)</div>' % box, digest, re.S).group(1)
        assert block.strip() == "✓ " + SUCCESS
    # Both forms are wired, and reCAPTCHA still loads lazily.
    assert "wire(document.getElementById('cc-signup-form')," in digest
    assert "wire(document.getElementById('cc-signup-form-top')," in digest
    assert "form.addEventListener('focusin', loadCaptcha);" in digest


def test_header_button_lands_on_a_signup_form(digest):
    assert '<a class="cc-subscribe-btn" href="#cc-email-box"' in digest
    assert digest.count('id="cc-email-box"') == 1
    box = digest[digest.index('<section id="cc-email-box"'):]
    assert box.index('<form id="cc-signup-form"') < box.index("</section>")


def test_featured_topic_titles_link_to_their_guides(digest):
    card = digest[digest.index('<article class="cc-featured-card">'):digest.index("<!-- YESTERDAY")]
    assert ('<h3 class="cc-featured-name"><a href="/topics/prayer/" data-pos="digest-topic">'
            'Prayer &amp; Fasting</a></h3>') in card
    assert '<a class="cc-more" href="/topics/prayer/" data-pos="digest-topic">Explore this topic</a>' in card
    assert "A plain summary." in card and "A hook?" not in card
    # Under a byline the headline is the publisher's, never the rewrite.
    assert "Publisher headline 70</a>" in card and "Front Page Headline 70" not in card
    yesterday = digest[digest.index("<!-- YESTERDAY"):]
    assert "Publisher headline 80</a>" in yesterday and "Front Page Headline 80" not in yesterday


def test_clicks_are_tracked_without_inline_handlers(digest):
    assert "a[data-pos]" in digest and "gtag('event', 'article_click'" in digest
    assert "onclick=\"gtag(" not in digest
    for pos in ("lead", "sublead", "board_church", "digest-featured", "digest-yesterday", "digest-edition"):
        assert f'data-pos="{pos}"' in digest, pos


def test_degrades_like_the_homepage():
    no_pulse = render_digest(daily_summary=None)
    assert '<section class="cc-front no-pulse"' in no_pulse and 'class="cc-pulse"' not in no_pulse
    assert offline.edition_region(no_pulse) == offline.edition_region(render_home(daily_summary=None))

    layout = make_layout()
    layout["lead"], layout["subleads"] = None, []
    no_lead = render_digest(layout=layout)
    assert 'class="cc-lead"' not in no_lead and '<aside class="cc-pulse"' in no_lead
    assert offline.edition_region(no_lead) == offline.edition_region(render_home(layout=layout))

    neither = render_digest(layout=layout, daily_summary=None)
    assert '<section class="cc-front' not in neither
    assert '<section class="cc-signup-top"' in neither and 'class="cc-sec cc-sec-church"' in neither


def test_renders_with_nothing_but_a_date():
    """An old caller (scripts/verify_aeo.py) passes no layout: the page still
    renders, with the intro, both signup forms and no edition sections."""
    bare = env().get_template("digest_template.html").render(
        date="April 17, 2026", iso_date="2026-04-17", featured_topics=[], yesterday_articles=[])
    assert INTRO in bare and bare.count('data-source="digest"') == 2
    assert "Updated daily" in bare
    for gone in ('class="cc-front', 'class="cc-featured"', 'class="cc-sec cc-yesterday"', 'class="cc-sec cc-sec-'):
        assert gone not in bare, gone
    assert len(re.findall(r"<main>", bare)) == 1 and '"@type": "Article"' in bare


def test_template_has_no_dashes_or_stale_copy():
    src = TEMPLATE.read_text(encoding="utf-8")
    assert not DASH_RE.search(src)
    assert "confirmation email" not in src
    assert "The conversations shaping evangelical Christianity" not in src  # the old welcome block
    assert "cc-world-news" not in src


def test_shared_styles_match_the_homepage_template():
    """The digest copies the homepage's rules for the sections it shares. A
    rule edited in template.html must be edited here too."""
    home = HOME_TEMPLATE.read_text(encoding="utf-8")
    digest_src = TEMPLATE.read_text(encoding="utf-8")
    shared_css = home[home.index("    :root {"):home.index("    /* Compact topic row */")]
    rules = [line.strip() for line in shared_css.split("\n") if line.strip()]
    assert len(rules) > 150
    missing = [r for r in rules if r not in digest_src]
    assert not missing, missing[:5]
    phone = home[home.index("    /* Tablet */"):home.index("/* CC-HEADER-STYLE:START */")]
    missing = [line.strip() for line in phone.split("\n")
               if line.strip() and "body.cc-home" not in line and line.strip() not in digest_src]
    assert not missing, missing[:5]


# ── the generator ───────────────────────────────────────────────────────────

@pytest.fixture()
def generated(tmp_path, monkeypatch):
    archive = tmp_path / "archive"
    for day in ("2026-12-16", "2026-12-17", date.today().isoformat()):
        (archive / day).mkdir(parents=True)
        (archive / day / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setattr(frontend, "DIGEST_DIR", tmp_path / "digest")
    monkeypatch.setattr(frontend, "ARCHIVE_DIR", archive)
    monkeypatch.setattr(frontend, "load_voices_by_name", lambda: VOICES)

    def run(**kw):
        args = {"featured_topics": TOPICS, "layout": make_layout(), "daily_summary": PULSE,
                "yesterday_articles": [art(n, final_score=n) for n in range(80, 95)],
                "updated": "Updated 5:07 AM ET"}
        args.update(kw)
        frontend.render_digest_page([], env(), **args)
        return (tmp_path / "digest" / "index.html").read_text(encoding="utf-8")
    return run


def test_generator_writes_todays_edition(generated):
    page = generated()
    today = date.today()
    assert f"<title>Daily Digest, {today.strftime('%B %-d, %Y')} | Christian Curator</title>" in page
    assert f'<a href="/archive/{today.isoformat()}/" data-pos="digest-edition">' in page
    assert INTRO in page and '<article class="cc-lead"' in page and '<aside class="cc-pulse"' in page
    assert '<section class="cc-signup-top"' in page and page.count('data-source="digest"') == 2
    assert page.count(SUCCESS) == 2 and "confirmation email" not in page
    assert "Updated 5:07 AM ET" in page
    assert not DASH_RE.search(page)
    # Yesterday: the ten highest scores, and a link to the newest earlier edition.
    assert page.count('<li class="cc-yesterday-item">') == 10
    assert "Publisher headline 94</a>" in page and "Publisher headline 84</a>" not in page
    newest_before = max(d for d in ("2026-12-16", "2026-12-17") if d < today.isoformat())
    assert f'href="/archive/{newest_before}/" data-pos="digest-archive">Yesterday&rsquo;s edition</a>' in page


def test_generator_applies_the_site_chrome_and_keeps_the_page_plain(generated):
    page = generated()
    assert f"site.css?v={skin.skin_version()}" in page
    assert skin.apply_chrome(page) == page
    assert skin.SIGNUP_START not in page and skin.TOP_SIGNUP_START not in page
    assert page.count("<footer") == 1 and '<nav class="cc-footer-topics"' in page
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', page, re.S).group(0)
    assert re.findall(r"<a\b[^>]*>\s*([^<]+?)\s*</a>", nav) == ["Today", "Topics", "Voices", "About"]


def test_generator_degrades_without_pulse_lead_or_layout(generated):
    assert 'class="cc-front no-pulse"' in generated(daily_summary=None)
    bare = generated(layout=None, daily_summary=None, featured_topics=None, yesterday_articles=None)
    assert INTRO in bare and 'class="cc-front' not in bare and bare.count('data-source="digest"') == 2


def test_render_html_hands_the_digest_the_homepage_layout():
    src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    call = src[src.index("    render_digest_page(articles, env,"):src.index("    # Render the daily archive snapshot")]
    for arg in ("layout=layout", "daily_summary=daily_summary", "article_topic_map=article_topic_map",
                "updated=shown_updated", "featured_topics=featured_topics", "yesterday_articles=yesterday_articles"):
        assert arg in call, arg
    assert "updated_label=shown_updated," in src  # the homepage prints the same label


def test_featured_deep_dives_step_still_lands_before_main_ends(generated):
    import inject_featured_deep_dives as fdd
    block = fdd.build_block([{"url": "/topics/prayer/", "title": "On Prayer", "desc": "About prayer."}], [])
    page = fdd.inject(generated(), block)
    assert page.count(fdd.BLOCK_START) == 1
    assert page.index('class="cc-sec cc-yesterday"') < page.index(fdd.BLOCK_START) < page.index("</main>")
    again = fdd.inject(page, block)  # a rerun replaces the block (spacing aside)
    assert again.count(fdd.BLOCK_START) == 1 and again.split() == page.split()
    assert skin.apply_chrome(page) == page


# ── the published page ──────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def published():
    return PAGE.read_text(encoding="utf-8")


def test_published_page_is_the_new_digest(published):
    assert re.search(r"<title>Daily Digest, [A-Z][a-z]+ \d{1,2}, \d{4} \| Christian Curator</title>", published)
    assert '<link rel="canonical" href="https://www.christiancurator.com/digest/" />' in published
    assert INTRO in published
    for mark in ('<article class="cc-lead"', '<section class="cc-signup-top"', 'class="cc-sec cc-sec-church"',
                 '<section id="cc-email-box"'):
        assert mark in published, mark
    assert published.count('data-source="digest"') == 2 and published.count(SUCCESS) == 2
    assert "confirmation email" not in published
    assert not DASH_RE.search(published)
    day = re.search(r'<a href="/archive/(\d{4}-\d{2}-\d{2})/" data-pos="digest-edition">', published).group(1)
    assert (ROOT / "docs" / "archive" / day / "index.html").exists()
    assert re.search(r'<a href="/archive/"[^>]*>Past editions</a>', published)
    assert re.search(r'<a href="/"[^>]*>Front page</a>', published)
    for name in re.findall(r'<h3 class="cc-featured-name">(.*?)</h3>', published):
        slug = re.match(r'<a href="/topics/([a-z0-9-]+)/"', name)
        assert slug and (ROOT / "docs" / "topics" / slug.group(1) / "index.html").exists(), name
    assert "<!-- CC-FEATURED-DEEP-DIVES:START -->" in published
    assert skin.apply_chrome(published) == published


def test_published_digest_matches_the_published_homepage(published):
    """While both pages are from the same daily run they carry the same Lead,
    Pulse and board. (The daily run rewrites both, so this holds every day.)"""
    home = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    day_home = re.search(r'href="/archive/(\d{4}-\d{2}-\d{2})/#', home)
    day_digest = re.search(r'<a href="/archive/(\d{4}-\d{2}-\d{2})/" data-pos="digest-edition">', published)
    assert day_home and day_digest and day_home.group(1) == day_digest.group(1)
    assert offline.edition_region(published) == offline.edition_region(home)
    assert re.search(r'<aside class="cc-pulse"', published) or 'class="cc-pulse"' not in home


# ── the offline helper ──────────────────────────────────────────────────────

def test_offline_helper_reads_a_layout_back_out_of_a_rendered_homepage():
    home = render_home()
    parsed = offline.parse_homepage(home)
    layout = parsed["layout"]
    assert layout["lead"]["url"] == "https://example.org/1" and len(layout["subleads"]) == 3
    assert [c["key"] for c in layout["board"]] == ["church", "commentary", "news"]
    assert layout["board"][0]["label"] == "Church & Theology"
    assert len(layout["debate"]) == 1 and len(layout["watch_listen"]) == 2 and len(layout["research"]) == 1
    assert layout["siblings"]["https://example.org/1"][0]["source_name"] == "RNS"
    assert parsed["daily_summary"]["slug"] == "2026-12-18" and parsed["updated"] == "Updated 5:07 AM ET"
    again = env().get_template("template.html").render(**shared(
        today_iso="2026-12-18", layout=layout, daily_summary=parsed["daily_summary"],
        article_topic_map=parsed["article_topic_map"]))
    assert offline.edition_region(again) == offline.edition_region(home)


def test_offline_helper_reads_the_digests_own_sections_back(digest):
    extras = offline.parse_digest_extras(digest)
    assert [t["slug"] for t in extras["featured_topics"]] == ["prayer"]
    topic = extras["featured_topics"][0]
    assert topic["name"] == "Prayer & Fasting" and topic["summary"] == "A plain summary."
    assert [a["url"] for a in topic["articles"]] == ["https://example.org/70", "https://example.org/71"]
    assert [a["original_title"] for a in extras["yesterday"]] == ["Publisher headline 80", "Publisher headline 81"]
    assert extras["yesterday"][0]["author"] == "Jane Doe"
    # Rendering what was read gives the same sections: the helper can rerun.
    again = render_digest(featured_topics=extras["featured_topics"], yesterday_articles=extras["yesterday"])
    cut = lambda page: page[page.index("<!-- IN THE CONVERSATION TODAY -->"):page.index("</main>")]
    assert cut(again) == cut(digest)


def test_offline_helper_uses_no_network_or_api():
    src = (ROOT / "scripts" / "rerender_digest_offline.py").read_text(encoding="utf-8")
    for banned in ("requests", "urllib", "anthropic", "http.client", "subprocess"):
        assert banned not in src, banned
    assert not DASH_RE.search(src)
