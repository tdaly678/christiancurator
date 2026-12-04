"""Site refresh to match the homepage (Dec 2026).

Covers: the shared skin (frontend/site_skin.py + docs/assets/site.css), the
masthead tagline on every page type, the Today nav label, the section anchors
on the daily archive page and the homepage More links that land on them, the
day-to-day archive nav, and the nav backfill scripts.
"""
import re
import sys
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import frontend  # noqa: E402
from frontend.bylines import register_filters as register_byline_filters
from curator.original_titles import byline_title  # noqa: E402
import importlib  # noqa: E402

# frontend/__init__.py also imports a function named archive_sections, so name the module.
sec = importlib.import_module("frontend.archive_sections")
from frontend import site_skin as skin  # noqa: E402
from frontend.layout import BOARD_COLUMNS  # noqa: E402
from scripts import apply_site_skin, backfill_archive_sections, backfill_nav, check_nav_consistency  # noqa: E402

DOCS = ROOT / "docs"
OLD_TAGLINE = "The Christian conversation, " + "in one place"  # retired Dec 3 2026; split so a repo search finds none
DASH_RE = re.compile(r"[–—]|&mdash;|&ndash;|&#821[12];")

PAGE = """<!DOCTYPE html><html><head><title>T</title><style>.a{}</style>
</head><body><div class="cc-root">
<header class="cc-header">
<div class="cc-top-bar"><a href="/" style="font-size:12px;">← Home</a>
<a class="cc-subscribe-btn" href="/#subscribe">Subscribe</a></div>
<div class="cc-masthead"><a href="/" class="cc-site-name">Christian Curator</a>
<p class="cc-tagline">OLD-TAGLINE-HERE</p></div>
<nav class="cc-nav"><a href="/">Today</a>
<a class="cc-nav-topics" href="/topics/">Topics</a>
<a href="/voices/">Voices</a><a href="/about/">About</a></nav>
</header>
<main><nav class="cc-breadcrumb"><a href="/">Home</a></nav><p>Body copy stays.</p></main>
<footer class="cc-footer"><p>Curated perspectives, updated daily.</p></footer>
</div></body></html>""".replace("OLD-TAGLINE-HERE", OLD_TAGLINE)


# ── shared skin ────────────────────────────────────────────────────────────

def test_apply_chrome_sets_tagline_footer_link_and_is_idempotent():
    out = skin.apply_chrome(PAGE)
    assert f'<p class="cc-tagline">{skin.TAGLINE}</p>' in out
    assert OLD_TAGLINE not in out
    assert out.count(skin.SKIN_START) == 1 and f"site.css?v={skin.skin_version()}" in out
    assert out.index(skin.SKIN_END) < out.index("</head>")
    assert "Curated perspectives" not in out and skin.SUPPORTING_LINE in out
    assert 'href="/#subscribe"' not in out and 'href="/#cc-email-box"' in out
    assert "← Today</a>" in out
    # Body copy and breadcrumbs are not chrome.
    assert "<p>Body copy stays.</p>" in out
    assert '<nav class="cc-breadcrumb"><a href="/">Home</a></nav>' in out
    assert skin.apply_chrome(out) == out


def test_apply_chrome_leaves_homepage_and_stubs_alone():
    home = PAGE.replace("<body>", '<body class="cc-home">')
    assert skin.apply_chrome(home) == home
    stub = '<html><head><meta http-equiv="refresh" content="0; url=/voices/x/"></head><body></body></html>'
    assert skin.apply_chrome(stub) == stub


def test_apply_chrome_repairs_a_nav_nested_in_the_top_bar_and_adds_a_missing_nav():
    nested = PAGE.replace("</div>\n<div class=\"cc-masthead\">", "\n<NAV>\n</div>\n<div class=\"cc-masthead\">")
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', PAGE, re.S).group(0)
    nested = nested.replace(nav, "", 1).replace("<NAV>", nav)
    out = skin.apply_chrome(nested)
    assert out.index("cc-masthead") < out.index('<nav class="cc-nav">') < out.index("</header>")
    top_bar = re.search(r'<div class="cc-top-bar">.*?</div>', out, re.S).group(0)
    assert "cc-nav" not in top_bar

    no_nav = PAGE.replace(nav, "")
    out = skin.apply_chrome(no_nav)
    block = check_nav_consistency.extract_nav_block(out)
    assert block and all(rx.search(block) for _, rx in check_nav_consistency.REQUIRED)


def test_footer_matches_the_homepage_footer():
    footer = skin.footer_html()
    home = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    home_footer = re.search(r'<footer class="cc-footer">.*?</footer>', home, re.S).group(0)
    labels = re.findall(r'<a href="[^"]+">([^<{]+)</a>', home_footer)
    for label in ("About", "Daily Digest", "Voices", "Past editions", "Subscribe", "All topics"):
        assert label in labels and f">{label}</a>" in footer
    assert skin.SUPPORTING_LINE in home_footer and skin.SUPPORTING_LINE in footer
    for t in skin.footer_topics():
        assert (DOCS / "topics" / t["slug"] / "index.html").exists()
        assert f'href="/topics/{t["slug"]}/"' in footer


def test_skin_stylesheet_has_the_homepage_tape_size_and_palette():
    css = skin.SKIN_PATH.read_text(encoding="utf-8")
    home = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    for token in ("--cc-paper: #FAF2DF", "--cc-ink: #141414", "--cc-card: #FFFBF0"):
        assert token in css and token in home
    tape = re.search(r"\.cc-tape,.*?\{(.*?)\}", css, re.S).group(1)
    assert "font-size: 17px" in tape and "var(--cc-mono)" in tape and "var(--cc-ink)" in tape
    assert "font-size: 17px" in re.search(r"\.cc-tape \{(.*?)\}", home, re.S).group(1)


def test_committed_pages_carry_the_current_skin():
    assert apply_site_skin.stale_pages() == []
    for rel in ("about/index.html", "404.html", "digest/index.html", "archive/index.html",
                "archive/2026-12-03/index.html", "archive/2026-03-21/index.html", "topics/index.html",
                "topics/eschatology/index.html", "voices/index.html", "voices/pastors/index.html",
                "voices/kevin-deyoung/index.html"):
        html = (DOCS / rel).read_text(encoding="utf-8")
        assert f"site.css?v={skin.skin_version()}" in html, rel
        masthead = re.search(r"""class=['"]cc-tagline['"]>([^<]*)<""", html)
        assert masthead and masthead.group(1) == skin.TAGLINE, rel
        assert 'href="/#subscribe"' not in html, rel


# ── tagline and nav in every template and generator ────────────────────────

SOURCES = ["frontend/template.html", "frontend/archive_template.html", "frontend/daily_template.html",
           "frontend/digest_template.html", "curator/voice_generator.py", "scripts/build_voice_hubs.py",
           "scripts/build_topics_index.py", "scripts/unify_site_layout.py"]


@pytest.mark.parametrize("rel", SOURCES)
def test_masthead_tagline_is_the_same_everywhere(rel):
    src = (ROOT / rel).read_text(encoding="utf-8")
    taglines = re.findall(r"""class=['"]cc-tagline['"]>([^<]*)<""", src)
    assert taglines and set(taglines) == {skin.TAGLINE}, rel


def test_archive_index_and_generated_pages_use_the_tagline():
    src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert "<p class='cc-tagline'>{TAGLINE}</p>" in src and OLD_TAGLINE not in src
    assert f'<p class="cc-tagline">{skin.TAGLINE}</p>' in __import__(
        "curator.voice_generator", fromlist=["x"]).HEADER_HTML


def test_today_is_still_the_required_first_nav_item():
    labels = [label for label, _ in check_nav_consistency.REQUIRED]
    assert labels[0] == "Today link"
    today_rx = dict(check_nav_consistency.REQUIRED)["Today link"]
    assert today_rx.search('<a href="/">Today</a>') and not today_rx.search('<a href="/">Home</a>')
    for nav in (skin.CANONICAL_NAV, backfill_nav.extract_canonical_nav()):
        assert all(rx.search(nav) for _, rx in check_nav_consistency.REQUIRED)
        assert not re.search(r">\s*Home\s*</a>", nav)
    assert "CC-TOPICS-DROPDOWN:START" in skin.CANONICAL_NAV


NAV_LABELS = ["Today", "Topics", "Voices", "About"]


def _nav_labels(nav):
    return re.findall(r"<a\b[^>]*>\s*([^<]+?)\s*</a>", nav)


def test_canonical_nav_is_four_plain_links():
    """Tom, Dec 3 2026: the Resources dropdown is gone; Voices then About sit in the top nav."""
    assert _nav_labels(skin.CANONICAL_NAV) == NAV_LABELS
    assert "<button" not in skin.CANONICAL_NAV and "cc-nav-dropdown" not in skin.CANONICAL_NAV
    for name in ("template.html", "archive_template.html", "daily_template.html", "digest_template.html"):
        src = (ROOT / "frontend" / name).read_text(encoding="utf-8")
        nav = re.search(r'<nav class="cc-nav">.*?</nav>', src, re.S).group(0)
        assert _nav_labels(nav) == NAV_LABELS, name
        assert "<button" not in nav and "Resources" not in nav, name
    from curator import voice_generator
    for nav in (voice_generator.NAV_HTML, voice_generator._SIMPLE_NAV_HTML):
        assert _nav_labels(nav) == NAV_LABELS
        assert 'href="/voices/" class="active"' in nav


def test_flatten_nav_replaces_the_resources_dropdown_and_keeps_the_active_link():
    old = ('<header class="cc-header"><nav class="cc-nav">\n  <a href="/">Today</a>\n'
           '  <a class="cc-nav-topics" href="/topics/">Topics</a>\n'
           "  <div class='cc-nav-dropdown'>\n    <button class='cc-nav-dropdown-toggle' style='color:#1a1a1a;'>Resources</button>\n"
           "    <div class='cc-nav-dropdown-menu'>\n      <a href='/about/'>About</a>\n"
           '      <a class="active" href="/voices/">Voices</a>\n      <a href="/archive/">Archive</a>\n'
           "    </div>\n  </div>\n</nav></header><main><button>Resources</button></main>")
    new = skin.flatten_nav(old)
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', new, re.S).group(0)
    assert _nav_labels(nav) == NAV_LABELS
    assert '  <a href="/voices/" class="active">Voices</a>\n  <a href="/about/">About</a>' in nav
    assert "<main><button>Resources</button></main>" in new  # body untouched
    assert skin.flatten_nav(new) == new


def test_nav_check_requires_voices_and_about_and_refuses_resources():
    labels = [label for label, _ in check_nav_consistency.REQUIRED]
    assert labels == ["Today link", "Topics link", "Voices link", "About link"]
    assert check_nav_consistency.check_nav(skin.CANONICAL_NAV) == []
    old = skin.CANONICAL_NAV.replace(
        '<a href="/voices/">Voices</a>', '<div class="cc-nav-dropdown"><button class="cc-nav-dropdown-toggle">'
        'Resources</button><div class="cc-nav-dropdown-menu"><a href="/voices/">Voices</a></div></div>')
    assert any("Resources" in p for p in check_nav_consistency.check_nav(old))
    assert "About link" in check_nav_consistency.check_nav(skin.CANONICAL_NAV.replace('<a href="/about/">About</a>\n', ""))


def test_no_committed_page_or_template_keeps_the_resources_dropdown():
    rx = re.compile(r"<button[^>]*>\s*Resources\s*</button>")
    stale = [str(p.relative_to(ROOT)) for base in (DOCS, ROOT / "frontend")
             for p in base.rglob("*.html") if rx.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert not stale, stale[:5]


def test_footer_still_links_the_archive():
    assert 'href="/archive/"' in skin.footer_html()
    for rel in ("index.html", "about/index.html", "voices/index.html", "topics/eschatology/index.html"):
        html = (DOCS / rel).read_text(encoding="utf-8")
        footer = re.search(r"<footer.*?</footer>", html, re.S).group(0)
        assert 'href="/archive/"' in footer, rel


def test_backfill_nav_accepts_the_canonical_nav_and_flags_the_old_one():
    """It looked for a Topics dropdown button (removed Nov 20 2026), so every page 'needed' a backfill."""
    canonical = backfill_nav.extract_canonical_nav()
    assert backfill_nav.needs_backfill(f"<header>{canonical}</header>") is False
    assert backfill_nav.needs_backfill(canonical.replace(">Today<", ">Home<")) is True
    assert backfill_nav.needs_backfill(re.sub(r'<a class="cc-nav-topics".*?</a>', "", canonical)) is True
    assert backfill_nav.needs_backfill(canonical.replace(
        '<a href="/about/">About</a>', '<button class="cc-nav-dropdown-toggle">Resources</button>')) is True
    for rel in ("voices/kevin-deyoung/index.html", "archive/2026-12-03/index.html", "archive/index.html"):
        assert backfill_nav.needs_backfill((DOCS / rel).read_text(encoding="utf-8")) is False, rel
    voice_nav = (ROOT / "scripts" / "backfill_voice_nav.py").read_text(encoding="utf-8")
    assert "<button[^>]*>\\s*Topics" not in voice_nav


def test_claude_md_nav_section_says_today():
    doc = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    nav = doc[doc.index("## Navigation Structure"):doc.index("## Topic Cards")]
    assert '<a href="/">Today</a>' in nav and '<a href="/">Home</a>' not in nav
    assert "Christian debates from every side" in doc


# ── archive sections and the homepage More links ───────────────────────────

def _art(i, source="Example", **kw):
    return {"url": f"https://example.com/{source}/{i}", "title": f"Publisher headline {i}",
            "rewritten_title": f"Front page rewrite {i}", "source_name": source,
            "author": "Jane Doe", **kw}


LAYOUT = {
    "board": [{"key": key, "label": label, "articles": [_art(i, key) for i in range(7)]}
              for key, label in BOARD_COLUMNS],
    "worth_your_time": [_art(i, "wyt") for i in range(5)],
    "watch_listen": [_art(i, "media") for i in range(3)],
}


def test_every_board_column_has_a_stable_anchor():
    assert sec.BOARD_ANCHORS == {"church": "church-theology", "commentary": "commentary-debate", "news": "news"}
    assert set(sec.BOARD_ANCHORS) == {key for key, _ in BOARD_COLUMNS}
    assert sec.WORTH_YOUR_TIME_ANCHOR == "worth-your-time"


def test_sections_block_has_anchors_full_lists_and_publisher_headlines():
    sections = sec.archive_sections(LAYOUT)
    assert [s["id"] for s in sections] == ["church-theology", "commentary-debate", "news",
                                           "worth-your-time", "watch-listen"]
    html = sec.render_sections(sections, {"jane doe": "jane-doe"})
    assert html.startswith(sec.SECTIONS_START) and html.endswith(sec.SECTIONS_END)
    for s in sections:
        assert f'<section class="cc-arch-sec" id="{s["id"]}"' in html
        assert f'<a href="#{s["id"]}">' in html
    church = re.search(r'id="church-theology".*?</section>', html, re.S).group(0)
    assert church.count('class="cc-article"') == 7  # the whole column, not the homepage's five
    assert "Publisher headline 0" in html and "Front page rewrite" not in html
    assert '<a href="/voices/jane-doe/"' in html
    assert 'class="cc-tape' in html and 'data-pos="archive-news"' in html
    assert sec.render_sections([]) == sec.SECTIONS_START + sec.SECTIONS_END
    assert sec.archive_sections(None) == [] and sec.archive_sections({"board": []}) == []


def test_a_name_suffix_is_not_a_second_author():
    assert sec.split_authors("R. Albert Mohler, Jr") == ["R. Albert Mohler Jr."]
    assert sec.split_authors("Jemar Tisby, PhD") == ["Jemar Tisby, PhD"]
    assert sec.split_authors("Kenneth Berding, Keith R. Krell and Ann Lee") == [
        "Kenneth Berding", "Keith R. Krell", "Ann Lee"]


def _archive_env():
    env = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    env.filters["pub_title"] = byline_title
    env.filters["format_author_links"] = lambda author, voices, cls="": author
    register_byline_filters(env)
    return env


def test_archive_template_prints_the_section_anchors():
    src = (ROOT / "frontend" / "archive_template.html").read_text(encoding="utf-8")
    assert 'id="top-stories"' in src and 'id="yesterday"' in src and "sections_html" in src
    html = _archive_env().get_template("archive_template.html").render(
        articles=[_art(i) for i in range(3)], yesterday_articles=[_art(9)],
        date_iso="2026-12-02", date_display="December 2, 2026", prev_date_display="December 1, 2026",
        sections_html=sec.render_sections(sec.archive_sections(LAYOUT)),
        day_nav_html=frontend.archive_day_nav("2026-12-02", "2026-12-01", None))
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for anchor in ("top-stories", "church-theology", "commentary-debate", "news", "worth-your-time", "yesterday"):
        assert anchor in ids, anchor
    assert html.index('id="top-stories"') < html.index('id="church-theology"') < html.index('id="yesterday"')
    assert f'<p class="cc-tagline">{skin.TAGLINE}</p>' in html
    assert '<a href="/archive/2026-12-01/">&larr; December 1, 2026</a>' in html
    assert "/daily/" not in html  # the Pulse is on this page; nothing links to the old address
    assert "Today&rsquo;s Best" not in html and "Yesterday&rsquo;s Best" not in html


def test_render_archive_page_passes_the_layout_through():
    src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert "layout=layout, daily_summary=daily_summary" in src
    assert "render_sections(archive_sections(layout), voices_by_name, pulse=bool(pulse_html))" in src


def test_homepage_more_links_carry_the_section_hashes():
    from tests.test_homepage_layout import art, render
    lay = {"lead": None, "subleads": [], "debate": [], "watch_listen": [], "pinned_video": None,
           "research": [], "siblings": {},
           "board": [{"key": key, "label": label, "articles": [art(i, key) for i in range(6)]}
                     for key, label in BOARD_COLUMNS],
           "worth_your_time": [art(i, "church", summary="A note.") for i in range(6)]}
    html = render(lay)
    hrefs = sec.more_hrefs("2026-12-02")
    for key, label in BOARD_COLUMNS:
        assert f'<a class="cc-more" href="{hrefs[key]}">More {label.replace("&", "&amp;")}</a>' in html
    assert hrefs["church"] == "/archive/2026-12-02/#church-theology"
    assert f'<a class="cc-more" href="{hrefs["worth_your_time"]}">More Worth Your Time</a>' in html
    # With no archive day to point at, the links fall back to the archive index.
    no_day = render(lay, today_iso="")
    assert '<a class="cc-more" href="/archive/">More News</a>' in no_day
    assert '<a class="cc-more" href="/archive/">More Worth Your Time</a>' in no_day


def test_live_homepage_more_links_land_on_real_sections():
    home = (DOCS / "index.html").read_text(encoding="utf-8")
    targets = re.findall(r'class="cc-more" href="(/archive/\d{4}-\d{2}-\d{2}/)#([a-z-]+)"', home)
    assert {frag for _, frag in targets} >= {"church-theology", "commentary-debate", "news", "worth-your-time"}
    for path, frag in targets:
        page = (DOCS / path.strip("/") / "index.html").read_text(encoding="utf-8")
        assert f'id="{frag}"' in page, (path, frag)


# ── backfill of a published day, and the day nav ───────────────────────────

def _home(urls_by_pos):
    return ('<a class="cc-more" href="/archive/2026-12-03/#news">More News</a>' + "".join(
        f'<a href="{u}" class="cc-hl" target="_blank" rel="noopener" data-pos="{pos}" data-src="x">t</a>'
        for pos, urls in urls_by_pos for u in urls))


def test_backfill_rebuilds_sections_from_history_order_only():
    rows = [{"url": f"https://x/{i}", "title": f"T{i}", "original_title": f"O{i}", "source_name": "S",
             "date_shown": "2026-12-03"} for i in range(20)]
    rows.append({"url": "https://x/other-day", "title": "Z", "date_shown": "2026-12-02"})
    home = _home([("lead", ["https://x/0"]), ("board_church", ["https://x/1", "https://x/2"]),
                  ("board_commentary", ["https://x/8"]), ("board_news", ["https://x/11"]),
                  ("worth_your_time", ["https://x/15"]), ("research", ["https://x/19"])])
    assert backfill_archive_sections.homepage_day(home) == "2026-12-03"
    meta = {"articles": [{"url": "https://x/1", "author": "Jane Doe"}]}
    sections = backfill_archive_sections.sections_for_day("2026-12-03", home, rows, meta)
    got = {s["id"]: [a["url"].rsplit("/", 1)[1] for a in s["articles"]] for s in sections}
    assert got == {"church-theology": [str(i) for i in range(1, 8)],
                   "commentary-debate": ["8", "9", "10"],
                   "news": ["11", "12", "13", "14"],
                   "worth-your-time": ["15", "16", "17", "18"]}
    assert sections[0]["articles"][0]["author"] == "Jane Doe"
    # A homepage headline outside its run means the order cannot be trusted: stop.
    scrambled = _home([("board_church", ["https://x/1", "https://x/9"]), ("board_commentary", ["https://x/8"])])
    with pytest.raises(ValueError):
        backfill_archive_sections.sections_for_day("2026-12-03", scrambled, rows, meta)


def test_backfill_inject_is_idempotent_and_keeps_the_article_lists():
    page = ('<div class="cc-day-heading"><div class="cc-day-label">Top Stories</div></div>'
            '<article class="cc-lead">LEAD</article>\n    <!-- Yesterday\'s digest -->\n'
            '<div class="cc-yesterday-heading"></div><div class="cc-digest-nav"></div>')
    block = sec.render_sections(sec.archive_sections(LAYOUT))
    once = backfill_archive_sections.inject(page, block)
    assert backfill_archive_sections.inject(once, block) == once
    assert once.count(sec.SECTIONS_START) == 1 and '<article class="cc-lead">LEAD</article>' in once
    assert 'class="cc-day-heading" id="top-stories"' in once and 'id="yesterday"' in once
    assert once.index("LEAD") < once.index(sec.SECTIONS_START) < once.index("cc-yesterday-heading")


def test_archive_day_nav_links_both_ways(tmp_path, monkeypatch):
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        d = tmp_path / "archive" / day
        d.mkdir(parents=True)
        d.joinpath("index.html").write_text(
            '<main>KEEP<div class="cc-digest-nav">\n<a href="/archive/x/">old</a>\n<span></span>\n</div></main>',
            encoding="utf-8")
    monkeypatch.setattr(frontend, "ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(frontend, "DAILY_DIR", tmp_path / "daily")
    assert frontend.archive_day_isos() == ["2026-12-01", "2026-12-02", "2026-12-03"]
    # The daily run patches the previous day when a new day is rendered.
    frontend._patch_archive_next_link("2026-12-02", "2026-12-03", "December 3, 2026", None, [], [])
    mid = (tmp_path / "archive" / "2026-12-02" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/archive/2026-12-01/">&larr; December 1, 2026</a>' in mid
    assert '<a href="/archive/2026-12-03/">December 3, 2026 &rarr;</a>' in mid
    assert "/daily/" not in mid and "KEEP" in mid and "old" not in mid
    assert '<a href="/archive/">All past editions</a>' in mid
    assert frontend.refresh_archive_day_nav("2026-12-02") is False  # already current
    frontend.refresh_archive_day_nav("2026-12-03")
    last = (tmp_path / "archive" / "2026-12-03" / "index.html").read_text(encoding="utf-8")
    assert "/archive/2026-12-02/" in last and "&rarr;</a>" not in last


def test_published_archive_days_link_to_the_next_day():
    page = (DOCS / "archive" / "2026-12-02" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/archive/2026-12-03/">December 3, 2026 &rarr;</a>' in page
    assert '<a href="/archive/2026-12-01/">&larr; December 1, 2026</a>' in page


# ── copy rules ─────────────────────────────────────────────────────────────

NEW_FILES = ["docs/assets/site.css", "docs/404.html", "frontend/site_skin.py", "frontend/archive_sections.py",
             "scripts/apply_site_skin.py", "scripts/backfill_archive_sections.py", "scripts/backfill_nav.py",
             "scripts/backfill_voice_nav.py"]


@pytest.mark.parametrize("rel", NEW_FILES)
def test_no_dashes_in_the_files_this_refresh_wrote(rel):
    assert not DASH_RE.search((ROOT / rel).read_text(encoding="utf-8")), rel


def test_no_dashes_or_counts_in_generated_chrome():
    chrome = skin.footer_html() + skin.CANONICAL_NAV + skin.TAGLINE + sec.render_sections(sec.archive_sections(LAYOUT))
    assert not DASH_RE.search(chrome) and "#" not in skin.TAGLINE
    nav = frontend.archive_day_nav("2026-12-02", "2026-12-01", "2026-12-03")
    assert not DASH_RE.search(nav)
    index_src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert "Browse {len(days)}" not in index_src
    about = (DOCS / "about" / "index.html").read_text(encoding="utf-8")
    assert "seventy-six" not in about
