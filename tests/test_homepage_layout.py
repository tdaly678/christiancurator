"""Calm two-column homepage (Dec 2026, mockup approved by Tom).

Covers: the tagline, five headlines per section with a More link, no 70-topic
grid, the compact topic row and footer topic links, the signup band after
the Daily Pulse, the Subscribe on YouTube link, the pinned eschatology video
(a youtube.com/watch link, deduped against the feeds), no dashes and no count
lines. The board still selects BOARD_PER_COLUMN articles; only the display is cut.
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator import lanes  # noqa: E402
from frontend import layout as layout_mod  # noqa: E402
from frontend.layout import (FOOTER_TOPIC_SLUGS, HOMEPAGE_PER_SECTION,  # noqa: E402
                             HOMEPAGE_TOPIC_SLUGS, YOUTUBE_SUBSCRIBE_URL, homepage_topics)

PINNED_ID = "L3IzTHCC_mo"
PINNED_URL = f"https://www.youtube.com/watch?v={PINNED_ID}"
DASH_RE = re.compile(r"[–—]|&mdash;|&ndash;|&#821[12];")
NOW = datetime.now(timezone.utc)


WORDS = ["apples", "bridges", "candles", "deserts", "engines", "forests", "gardens", "harbors",
         "islands", "journals", "kettles", "ladders", "meadows", "needles", "orchards", "pillars",
         "quarries", "rivers", "saddles", "towers", "valleys", "wagons", "yards", "zephyrs",
         "anchors", "barns", "cellars", "docks", "fences", "gates", "hills", "inns"]


def art(i, col, **kw):
    tags = {"church": ["theology"], "commentary": ["culture"], "news": ["news"]}[col]
    # Distinct headlines, so story clustering keeps every item separate.
    title = f"{WORDS[i]} {WORDS[(i * 7 + 3) % len(WORDS)]} matters for {col} readers, writer argues"
    return {"url": f"https://{col}.example/{i}", "title": title,
            "source_name": f"{col}-src-{i}", "tags": tags, "final_score": 6, "importance": 6,
            "depth": 4, "perspective": "news" if col == "news" else "", **kw}


def media(i, src, url=None, fmt="podcast"):
    return {"url": url or f"https://m.example/{i}", "title": f"Episode {i}", "source_name": src,
            "media_format": fmt, "role": "media", "published": format_datetime(NOW - timedelta(hours=6))}


def render(layout, **ctx):
    env = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    env.tests["contains"] = lambda value, item: item in (value or [])
    for name in ("strip_html", "article_anchor", "pub_title", "format_author_links"):
        env.filters[name] = lambda v, *a, **k: str(v or "")
    from frontend.bylines import register_filters
    register_filters(env)
    base = {"layout": layout, "stats": {}, "date": "December 2, 2026", "weekday": "Wednesday",
            "today_iso": "2026-12-02", "updated_label": "Updated 5:07 AM ET",
            "per_section": HOMEPAGE_PER_SECTION,
            "home_topics": homepage_topics(HOMEPAGE_TOPIC_SLUGS),
            "footer_topics": homepage_topics(FOOTER_TOPIC_SLUGS),
            "youtube_subscribe_url": YOUTUBE_SUBSCRIBE_URL,
            "daily_summary": {"paragraphs_html": ["The Pulse first paragraph.", "Second paragraph."],
                              "slug": "2026-12-02"}}
    base.update(ctx)
    return env.get_template("template.html").render(**base)


@pytest.fixture(scope="module")
def full_layout():
    articles = [art(i, col) for col in ("church", "commentary", "news") for i in range(30)]
    feed = [media(1, "Truth Unites (Gavin Ortlund)", url=f"https://youtu.be/{PINNED_ID}", fmt="video"),
            media(2, "Mere Fidelity"), media(3, "BibleProject Podcast"), media(4, "Gospelbound"),
            media(5, "The Holy Post"), media(6, "Ask Pastor John")]
    return layout_mod.build_homepage_layout(articles, [], [], media_items=feed)


@pytest.fixture(scope="module")
def html(full_layout):
    return render(full_layout)


# ── selection unchanged, display cut ───────────────────────────────────────

def test_board_still_selects_22_per_column(full_layout):
    assert layout_mod.BOARD_PER_COLUMN == 22
    assert max(len(c["articles"]) for c in full_layout["board"]) > HOMEPAGE_PER_SECTION


def test_at_most_five_items_per_section(html):
    sections = re.findall(r'<section class="cc-sec[^"]*".*?</section>', html, re.S)
    assert len(sections) >= 4
    for sec in sections:
        assert len(re.findall(r"<li\b", sec)) <= HOMEPAGE_PER_SECTION, sec[:120]
    for key in ("church", "commentary", "news"):
        block = re.search(rf'<section class="cc-sec cc-sec-{key}".*?</section>', html, re.S).group(0)
        assert block.count('class="cc-board-item"') == HOMEPAGE_PER_SECTION


def test_more_links_present_and_point_at_real_pages(full_layout):
    lay = {**full_layout,
           "worth_your_time": [art(i, "church", summary="A note.") for i in range(6)],
           "research": [{"url": f"https://r.example/{i}", "title": f"Study {i}", "source_name": "Pew"}
                        for i in range(6)]}
    html = render(lay)
    # Each More link lands on its section of the day's archive page
    # (frontend/archive_sections.py; site refresh, Dec 2026).
    for label, anchor in (("Church &amp; Theology", "church-theology"),
                          ("Commentary &amp; Debate", "commentary-debate"), ("News", "news")):
        assert f'<a class="cc-more" href="/archive/2026-12-02/#{anchor}">More {label}</a>' in html
    assert '<a class="cc-more" href="/archive/2026-12-02/#worth-your-time">More Worth Your Time</a>' in html
    assert ">More Research &amp; Data</a>" in html
    assert html.count('class="cc-wyt-item"') == HOMEPAGE_PER_SECTION
    assert html.count('class="cc-research-item"') == HOMEPAGE_PER_SECTION
    for href in re.findall(r'class="cc-more" href="(/[^"]*)"', html):
        if href.startswith("/topics/"):
            assert (ROOT / "docs" / href.strip("/") / "index.html").exists(), href


# ── header ─────────────────────────────────────────────────────────────────

def test_tagline_under_masthead(html):
    masthead = re.search(r'<div class="cc-masthead">.*?</div>', html, re.S).group(0)
    assert '<p class="cc-tagline">Christian debates from every side</p>' in masthead
    assert "in one place</p>" not in masthead


def test_updated_stamp_and_no_preview_banner(html):
    assert "Updated 5:07 AM ET" in html
    assert "December 2, 2026" in html  # scripts/verify_live.py looks for this
    assert "preview" not in html.lower().replace("lead-preview", "")


def test_nav_markers_intact(html):
    assert "<!-- CC-TOPICS-DROPDOWN:START -->" in html and "<!-- CC-TOPICS-DROPDOWN:END -->" in html


def test_nav_is_four_plain_links_no_resources_dropdown(html):
    """Tom, Dec 3 2026: Today | Topics | Voices | About; Archive is in the footer."""
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', html, re.S).group(0)
    assert re.findall(r"<a\b[^>]*>\s*([^<]+?)\s*</a>", nav) == ["Today", "Topics", "Voices", "About"]
    assert re.findall(r'<a\b[^>]*href="([^"]+)"', nav) == ["/", "/topics/", "/voices/", "/about/"]
    assert "<button" not in nav and "cc-nav-dropdown" not in nav and "Resources" not in nav
    footer = re.search(r"<footer.*?</footer>", html, re.S).group(0)
    assert 'href="/archive/"' in footer


def test_nav_first_item_is_today(html):
    """Tom, Dec 2 2026: the top nav label is Today, not Home; the link stays /."""
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', html, re.S).group(0)
    assert re.search(r'<a href="/" class="active">\s*Today\s*</a>', nav)
    assert not re.search(r">\s*Home\s*</a>", nav)


def test_nav_today_in_every_template():
    for name in ("template.html", "archive_template.html", "daily_template.html",
                 "digest_template.html"):
        src = (ROOT / "frontend" / name).read_text(encoding="utf-8")
        nav = re.search(r'<nav class="cc-nav">.*?</nav>', src, re.S).group(0)
        assert re.search(r'<a href="/"[^>]*>\s*Today\s*</a>', nav), name
        assert not re.search(r">\s*Home\s*</a>", nav), name


# ── topics ─────────────────────────────────────────────────────────────────

def test_no_topic_grid(html):
    assert "cc-topic-index" not in html
    assert "Explore all" not in html
    src = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    assert "topics_by_category" not in src


def test_topic_row_and_footer_link_biblical_literacy(html):
    row = re.search(r'<nav class="cc-topic-row".*?</nav>', html, re.S).group(0)
    footer = re.search(r'<footer class="cc-footer">.*?</footer>', html, re.S).group(0)
    for block in (row, footer):
        assert 'href="/topics/biblical-literacy/"' in block
        assert 'href="/topics/"' in block
    assert 'href="/topics/eschatology/"' in row
    for a in ("/about/", "/archive/", "#cc-email-box"):
        assert f'href="{a}"' in footer


def test_topic_slugs_exist():
    for slug in set(HOMEPAGE_TOPIC_SLUGS) | set(FOOTER_TOPIC_SLUGS):
        assert (ROOT / "docs" / "topics" / slug / "index.html").exists(), slug
    assert len(homepage_topics(HOMEPAGE_TOPIC_SLUGS)) == len(HOMEPAGE_TOPIC_SLUGS)


# ── signup ─────────────────────────────────────────────────────────────────

def test_signup_band_right_after_pulse_on_every_screen_and_shares_the_worker(html):
    pulse_end = html.index("</aside>")
    band = html.index('class="cc-signup-top"')
    assert pulse_end < band < html.index('class="cc-sections"')
    assert 'id="cc-signup-form-top"' in html and 'id="cc-signup-form"' in html
    assert "wire(document.getElementById('cc-signup-form-top')" in html
    assert html.count("orange-bird-0b93.tdaly678.workers.dev") == 1
    # Shown on desktop and phones (it was phone only until Dec 12 2026); ids stay unique.
    assert "cc-signup-mobile" not in html
    assert not re.search(r"\.cc-signup-top\s*\{[^}]*display:\s*none", html)
    for ident in ("cc-email-box", "cc-email-box-top", "cc-signup-form", "cc-signup-form-top",
                  "cc-signup-email", "cc-signup-email-top"):
        assert html.count(f'id="{ident}"') == 1, ident
    band_html = html[band:html.index('class="cc-sections"')]
    assert 'aria-label="Your email address"' in band_html and 'name="honeypot"' in band_html


def test_dark_signup_module_kept(html):
    assert 'id="cc-email-box" class="cc-signup-block"' in html


# ── Watch and Listen ───────────────────────────────────────────────────────

def test_subscribe_on_youtube_link(html):
    wl = re.search(r'<section class="cc-sec cc-sec-wide cc-wl".*?</section>', html, re.S).group(0)
    assert ('<a class="cc-yt-sub" href="https://www.youtube.com/@ChristianCurator?sub_confirmation=1" '
            'target="_blank" rel="noopener">Subscribe on YouTube</a>') in wl


def test_pinned_video_first_and_links_to_watch_page(html, full_layout):
    wl = re.search(r'<section class="cc-sec cc-sec-wide cc-wl".*?</section>', html, re.S).group(0)
    first_link = re.search(r'<a [^>]*href="([^"]+)"[^>]*data-pos="watch_listen', wl).group(1)
    assert first_link == PINNED_URL
    assert "embed" not in wl and "<iframe" not in wl
    data = json.loads((ROOT / "data/topic_video/eschatology.json").read_text())
    assert data["video"]["name"] in wl
    # Pinned plus feed items stay within five on the page.
    assert wl.count('class="cc-wl-item"') + 1 <= HOMEPAGE_PER_SECTION


def test_pinned_video_deduped_against_feeds(full_layout):
    assert full_layout["pinned_video"]["url"] == PINNED_URL
    assert all(PINNED_ID not in a["url"] for a in full_layout["watch_listen"])
    assert all(PINNED_ID not in a["url"] for col in full_layout["board"] for a in col["articles"])
    # Never logged to history as an outbound article.
    assert PINNED_URL not in layout_mod.outbound_urls(full_layout)


def test_pinned_video_missing_file_is_none(tmp_path):
    assert lanes.pinned_video(video_dir=tmp_path) is None


def test_youtube_id_forms():
    for u in (PINNED_URL, f"https://youtu.be/{PINNED_ID}", f"https://www.youtube.com/shorts/{PINNED_ID}",
              f"https://www.youtube.com/watch?feature=x&v={PINNED_ID}"):
        assert lanes.youtube_id(u) == PINNED_ID
    assert lanes.youtube_id("https://example.com/") == ""


def test_watch_listen_follows_church_on_phones(html):
    css = html[html.index("@media (max-width: 700px)"):]
    assert ".cc-sec-church { order: 1; }" in css and ".cc-wl { order: 2;" in css
    assert ".cc-sec-commentary { order: 3; }" in css


# ── writing rules ──────────────────────────────────────────────────────────

def test_no_dashes(html):
    assert not DASH_RE.search(html)
    assert not DASH_RE.search((ROOT / "frontend" / "template.html").read_text(encoding="utf-8"))


def test_no_count_lines(html):
    text = re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    assert not re.search(r"\b\d[\d,]*\s+(sources|articles|feeds|topics|topic guides|writers|"
                         r"daily editions|outlets)\b", text, re.I)
    assert "cc-signup-proof" not in html


def test_featured_deep_dives_block_has_no_count():
    sys.path.insert(0, str(ROOT / "scripts"))
    import inject_featured_deep_dives as fdd
    block = fdd.build_block([{"url": "/topics/prayer/", "title": "On Prayer", "desc": "D."}], [],
                            total_topics=70)
    assert not re.search(r"\b70\b", block)
    assert "Browse every topic guide" in block
    assert fdd.parse_title("<title>On Church History | Christian Curator</title>") == "On Church History"
    assert fdd.inject("<main>x</main>", block).index(fdd.BLOCK_START) < fdd.inject("<main>x</main>", block).index("</main>")
