"""One page per day (Dec 3 2026): the Daily Pulse sits at the top of the day's
edition page, /archive/YYYY-MM-DD/, and /daily/YYYY-MM-DD/ only redirects there."""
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
from curator import daily_summary as ds  # noqa: E402
from curator import email_sender as es  # noqa: E402
from curator.original_titles import byline_title  # noqa: E402
import importlib  # noqa: E402
sec = importlib.import_module("frontend.archive_sections")  # frontend also exports a function of that name
from frontend import pulse_block as pb  # noqa: E402
from frontend import site_skin as skin  # noqa: E402

DOCS = ROOT / "docs"
DASH_RE = re.compile("[" + chr(0x2014) + chr(0x2013) + "]")
SECTION_IDS = ("top-stories", "church-theology", "commentary-debate", "news", "worth-your-time", "yesterday")
PARAS = ['First paragraph with <a href="https://example.com/a" target="_blank" rel="noopener">a link</a>.',
         "Second paragraph."]


def _art(i, **kw):
    a = {"title": f"Story {i}", "url": f"https://example.com/{i}", "source_name": f"Outlet {i}",
         "author": f"Writer {i}", "final_score": 9 - i * 0.1}
    a.update(kw)
    return a


LAYOUT = {
    "board": [{"key": "church", "label": "Church & Theology", "articles": [_art(1), _art(2)]},
              {"key": "commentary", "label": "Commentary & Debate", "articles": [_art(3)]},
              {"key": "news", "label": "News", "articles": [_art(4)]}],
    "worth_your_time": [_art(5)], "watch_listen": [],
}


def _env():
    env = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    env.filters["pub_title"] = byline_title
    env.filters["format_author_links"] = lambda author, voices, cls="": author
    return env


def _render(pulse_html=""):
    return _env().get_template("archive_template.html").render(
        articles=[_art(i) for i in range(3)], yesterday_articles=[_art(9)],
        date_iso="2026-12-02", date_display="December 2, 2026", prev_date_display="December 1, 2026",
        pulse_html=pulse_html,
        sections_html=sec.render_sections(sec.archive_sections(LAYOUT), pulse=bool(pulse_html)),
        day_nav_html=frontend.archive_day_nav("2026-12-02", "2026-12-01", None))


# ── the Pulse block ────────────────────────────────────────────────────────

def test_pulse_block_has_the_anchor_the_tape_label_and_every_paragraph():
    block = pb.render_pulse_block(PARAS, "2026-12-02")
    assert block.startswith(pb.PULSE_START) and block.endswith(pb.PULSE_END)
    assert 'id="daily-pulse"' in block
    assert '<h2 id="h-daily-pulse" class="cc-tape">The Daily Pulse</h2>' in block
    for p in PARAS:
        assert f"<p>{p}</p>" in block
    assert "December 2, 2026" in block
    assert not DASH_RE.search(block)


def test_no_pulse_means_no_block():
    assert pb.render_pulse_block([], "2026-12-02") == ""
    assert pb.render_pulse_block(None) == ""
    assert pb.render_pulse_block(["", "  "]) == ""


def test_a_string_is_one_paragraph_never_letters():
    block = pb.render_pulse_block("One whole paragraph.", "2026-12-02")
    assert block.count("<p>") == 1 and "<p>One whole paragraph.</p>" in block


def test_pulse_block_drops_dashes_but_never_touches_a_link_address():
    para = '<a href="https://example.com/a\u2014b">One</a> \u2014 which ran 3\u20134 days'
    block = pb.render_pulse_block([para], "2026-12-03")
    assert '<p><a href="https://example.com/a\u2014b">One</a>, which ran 3-4 days</p>' in block
    assert pb.pulse_without_dashes("No dash here.") == "No dash here."


def test_no_published_pulse_block_has_a_dash():
    for page in sorted((DOCS / "archive").glob("*/index.html")):
        html = page.read_text(encoding="utf-8")
        if pb.PULSE_START not in html:
            continue
        block = html[html.index(pb.PULSE_START):html.index(pb.PULSE_END)]
        text = re.sub(r"<[^>]+>", "", block)
        assert "\u2014" not in text and "\u2013" not in text, page.parent.name


def test_links_to_an_earlier_pulse_go_to_that_days_edition():
    block = pb.render_pulse_block(
        ['See <a href="https://www.christiancurator.com/daily/2026-11-13/">that day</a>.'], "2026-12-02",
        related_days=[{"slug": "2026-11-13", "date": "November 13, 2026", "shared_themes": ["church and state"]}],
        matched_topics=[{"slug": "prayer", "label": "Prayer"}])
    assert "/daily/" not in block
    assert 'href="https://www.christiancurator.com/archive/2026-11-13/#daily-pulse"' in block
    assert '<a href="/archive/2026-11-13/#daily-pulse">November 13, 2026</a>: church and state' in block
    assert '<a href="/topics/prayer/">Prayer</a>' in block


# ── the edition page template ──────────────────────────────────────────────

def test_pulse_sits_above_the_board_on_a_merged_day():
    html = _render(pb.render_pulse_block(PARAS, "2026-12-02"))
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert ids.count("daily-pulse") == 1
    for anchor in SECTION_IDS:
        assert anchor in ids, anchor
        assert html.index('id="daily-pulse"') < html.index(f'id="{anchor}"'), anchor
    assert html.index("Second paragraph.") < html.index('id="top-stories"')
    assert html.index("<div data-pagefind-body>") < html.index('id="daily-pulse"')  # searchable
    assert '<a href="#daily-pulse">Daily Pulse</a>' in html  # jump line
    assert "/daily/" not in html


def test_a_day_without_a_pulse_has_no_pulse_section():
    html = _render("")
    assert "daily-pulse" not in html and "cc-edition-pulse" not in html and "The Daily Pulse" not in html
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for anchor in SECTION_IDS:
        assert anchor in ids, anchor


def test_render_archive_page_prints_the_days_pulse(tmp_path, monkeypatch):
    monkeypatch.setattr(frontend, "ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(frontend, "load_voices_by_name", lambda: {})
    today = date.today().isoformat()
    arts = [_art(i) for i in range(3)]
    summary = {"paragraphs_html": PARAS, "slug": today, "related_days": []}
    frontend.render_archive_page(arts, [], _env(), layout=LAYOUT, daily_summary=summary,
                                 matched_topics=[{"slug": "prayer", "label": "Prayer"}])
    page = (tmp_path / "archive" / today / "index.html").read_text(encoding="utf-8")
    assert page.index('id="daily-pulse"') < page.index('id="top-stories"') < page.index('id="church-theology"')
    assert "<p>Second paragraph.</p>" in page and '<a href="/topics/prayer/">Prayer</a>' in page
    assert frontend.edition_has_pulse(today)

    # No Pulse, or only the email's one-line fallback: the board alone.
    for no_pulse in (None, {"paragraphs_html": ["Today's lead: x."], "fallback": True}):
        frontend.render_archive_page(arts, [], _env(), layout=LAYOUT, daily_summary=no_pulse)
        page = (tmp_path / "archive" / today / "index.html").read_text(encoding="utf-8")
        assert "daily-pulse" not in page and 'id="top-stories"' in page
        assert not frontend.edition_has_pulse(today)


def test_render_html_hands_the_same_summary_to_the_edition_page():
    src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert "layout=layout, daily_summary=daily_summary, matched_topics=matched_topics)" in src


# ── surgical insert on a published page ────────────────────────────────────

PUBLISHED = ('<html><head></head><body><main>\n  <div data-pagefind-body>\n'
             '    <div class="cc-day-heading" id="top-stories"><h2>Top Stories</h2></div>\n'
             '    <a href="https://example.com/1">Story</a>\n  </div>\n</main></body></html>')


def test_insert_adds_the_block_once_and_changes_nothing_else():
    block = pb.render_pulse_block(PARAS, "2026-06-15")
    out = pb.insert_pulse_block(PUBLISHED, block)
    assert out.index('id="daily-pulse"') < out.index('id="top-stories"')
    assert out.replace(f"\n\n    {block}\n", "", 1) == PUBLISHED
    again = pb.insert_pulse_block(out, block)
    assert again == out and again.count(pb.PULSE_START) == 1
    assert pb.extract_pulse(out)["paragraphs_html"] == PARAS
    assert pb.insert_pulse_block(PUBLISHED, "") == PUBLISHED


def test_extract_reads_an_old_standalone_pulse_page():
    old = ('<main><div class="cc-daily-body">\n<p>One.</p>\n<p>Two.</p>\n</div>'
           '<div class="cc-related"><article class="cc-related-item">'
           '<div class="cc-related-date">March 23, 2026</div>'
           '<div class="cc-related-themes">religious liberty · prayer</div>'
           '<a class="cc-related-link" href="https://www.christiancurator.com/daily/2026-03-23/">x</a>'
           '</article></div></main>'
           '<div><div style="x">Go Deeper</div><a href="/topics/prayer/" style="y">\n Prayer <span>→</span></a></div>')
    got = pb.extract_pulse(old)
    assert got["paragraphs_html"] == ["One.", "Two."]
    assert got["related_days"] == [{"slug": "2026-03-23", "date": "March 23, 2026",
                                    "shared_themes": ["religious liberty", "prayer"]}]
    assert got["matched_topics"] == [{"slug": "prayer", "label": "Prayer"}]


def test_extract_rejoins_a_pulse_published_one_letter_per_paragraph():
    text = "Hello there [Writer](https://example.com/x) said so and it mattered."
    old = '<div class="cc-daily-body">' + "".join(f"<p>{c}</p>" for c in text) + "</div>"
    got = pb.extract_pulse(old)
    assert got["paragraphs_html"] == [
        'Hello there <a href="https://example.com/x" target="_blank" rel="noopener">Writer</a> '
        "said so and it mattered."]
    # With the repeats gone too there is nothing to read back.
    lost = '<div class="cc-daily-body">' + "".join(f"<p>{c}</p>" for c in "Evanglicwrtsphkofudy.mJb,[]()") + "</div>"
    assert pb.extract_pulse(lost) is None


def test_pulse_generator_never_loops_over_a_string():
    assert ds.as_paragraphs("One.\n\nTwo.") == ["One.", "Two."]
    assert ds.as_paragraphs(["One.", "", None, " Two. "]) == ["One.", "Two."]
    assert ds.as_paragraphs(None) == [] and ds.as_paragraphs({"a": 1}) == []


# ── /daily/ is a redirect stub ─────────────────────────────────────────────

def test_daily_stub_points_at_the_edition_page():
    stub = pb.daily_redirect_stub("2026-12-03")
    assert '<link rel="canonical" href="https://www.christiancurator.com/archive/2026-12-03/" />' in stub
    assert '<meta http-equiv="refresh" content="0; url=/archive/2026-12-03/#daily-pulse" />' in stub
    assert 'content="noindex, follow"' in stub
    assert "This edition has moved." in stub and '<a href="/archive/2026-12-03/#daily-pulse"' in stub
    assert pb.is_daily_stub(stub) and not DASH_RE.search(stub)
    assert skin.apply_chrome(stub) == stub  # stubs get no site chrome
    assert "cc-daily-body" not in stub


def test_render_daily_page_writes_the_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(frontend, "DAILY_DIR", tmp_path / "daily")
    frontend.render_daily_page({"slug": "2026-12-04", "paragraphs_html": PARAS, "date": "December 4, 2026"})
    page = (tmp_path / "daily" / "2026-12-04" / "index.html").read_text(encoding="utf-8")
    assert page == pb.daily_redirect_stub("2026-12-04")
    assert "First paragraph" not in page


def test_daily_index_sends_the_reader_to_past_editions(tmp_path, monkeypatch):
    stub = pb.daily_index_stub()
    assert 'href="https://www.christiancurator.com/archive/"' in stub
    assert 'content="0; url=/archive/"' in stub and '<a href="/archive/"' in stub
    assert pb.is_daily_stub(stub)
    assert (DOCS / "daily" / "index.html").read_text(encoding="utf-8") == stub
    monkeypatch.setattr(frontend, "DAILY_DIR", tmp_path)
    frontend.render_daily_page({"slug": "2026-12-04", "paragraphs_html": ["<p>x</p>"]})
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == stub


def test_every_published_daily_page_is_a_stub_to_an_existing_edition():
    pages = sorted((DOCS / "daily").glob("*/index.html"))
    assert len(pages) >= 162
    for page in pages:
        day = page.parent.name
        html = page.read_text(encoding="utf-8")
        assert pb.is_daily_stub(html), day
        assert f'<link rel="canonical" href="https://www.christiancurator.com/archive/{day}/" />' in html, day
        assert (DOCS / "archive" / day / "index.html").exists(), day
        # The stub lands on the Pulse only when the edition page has one.
        has_pulse = frontend.edition_has_pulse(day)
        assert html == pb.daily_redirect_stub(day, pulse=has_pulse), day
        assert ("#daily-pulse" in html) == has_pulse, day


# ── published edition pages ────────────────────────────────────────────────

def test_published_merged_day_keeps_its_anchors_under_the_pulse():
    page = (DOCS / "archive" / "2026-12-03" / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert ids.count("daily-pulse") == 1
    for anchor in ("top-stories", "church-theology", "commentary-debate", "news", "worth-your-time",
                   "watch-listen", "yesterday"):
        assert anchor in ids, anchor
        assert page.index('id="daily-pulse"') < page.index(f'id="{anchor}"'), anchor
    assert "how Christians know what they can trust" in page  # the Pulse text itself, not a teaser
    assert len(pb.extract_pulse(page)["paragraphs_html"]) == 2
    assert '<a href="#daily-pulse">Daily Pulse</a>' in page
    assert "/daily/" not in page


def test_published_day_without_a_pulse_has_no_pulse_box():
    page = (DOCS / "archive" / "2026-10-01" / "index.html").read_text(encoding="utf-8")
    assert not pb.page_has_pulse(page) and "daily-pulse" not in page
    assert not (DOCS / "daily" / "2026-10-01").exists()


def test_pulse_only_day_has_an_edition_page():
    page = (DOCS / "archive" / "2026-03-21" / "index.html").read_text(encoding="utf-8")
    assert pb.page_has_pulse(page) and "Three writers this week" in page
    assert 'id="top-stories"' not in page  # no board was published that day
    assert '<link rel="canonical" href="https://www.christiancurator.com/archive/2026-03-21/" />' in page
    assert '<a href="/archive/">Past editions</a>' in page
    nxt = (DOCS / "archive" / "2026-03-22" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/archive/2026-03-21/">&larr; March 21, 2026</a>' in nxt


def test_no_published_edition_page_links_to_the_old_pulse_address():
    for page in sorted((DOCS / "archive").glob("2*/index.html")):
        html = page.read_text(encoding="utf-8")
        assert 'href="/daily/' not in html and "christiancurator.com/daily/" not in html, page.parent.name
        assert html.count(pb.PULSE_START) <= 1, page.parent.name


# ── links from the homepage and the email ──────────────────────────────────

def test_homepage_pulse_link_goes_to_the_edition_page():
    src = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    assert 'href="/archive/{{ daily_summary.slug }}/#daily-pulse">Read the full Pulse</a>' in src
    assert "/daily/" not in src
    home = (DOCS / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<a class="cc-more" href="([^"]+)">Read the full Pulse</a>', home)
    assert m and re.fullmatch(r"/archive/\d{4}-\d{2}-\d{2}/#daily-pulse", m.group(1))
    assert 'href="/daily/' not in home


def test_email_pulse_link_goes_to_the_edition_page():
    out = es._render_pulse({"paragraphs_html": PARAS, "slug": "2026-12-03"})
    m = re.search(r'href="([^"]+)"[^>]*>\s*Read today&rsquo;s Pulse on the site', out)
    assert m and m.group(1).startswith("https://www.christiancurator.com/archive/2026-12-03/?utm_source=cc_email")
    assert m.group(1).endswith("#daily-pulse")
    assert "/daily/" not in out
    assert "/daily/" not in (ROOT / "curator" / "email_sender.py").read_text(encoding="utf-8")


def test_pulse_prompt_links_earlier_days_at_their_edition_pages():
    src = (ROOT / "curator" / "daily_summary.py").read_text(encoding="utf-8")
    assert "christiancurator.com/daily/" not in src
    assert "christiancurator.com/archive/{h['slug']}/#daily-pulse" in src


# ── index, footer, sitemaps ────────────────────────────────────────────────

def test_footer_says_past_editions():
    footer = skin.footer_html()
    assert '<a href="/archive/">Past editions</a>' in footer and ">Archive</a>" not in footer
    for rel in ("index.html", "about/index.html", "archive/index.html", "archive/2026-12-03/index.html",
                "topics/eschatology/index.html", "voices/index.html"):
        html = (DOCS / rel).read_text(encoding="utf-8")
        assert '<a href="/archive/">Past editions</a>' in html, rel
        assert '<a href="/archive/">Archive</a>' not in html, rel


def test_top_nav_still_has_four_links_and_no_archive():
    labels = re.findall(r">([^<>]+)</a>", skin.CANONICAL_NAV)
    assert labels == ["Today", "Topics", "Voices", "About"]


def test_index_is_past_editions_and_marks_days_with_a_pulse():
    index = (DOCS / "archive" / "index.html").read_text(encoding="utf-8")
    assert "<h1>Past editions</h1>" in index and "<title>Past Editions | Christian Curator</title>" in index
    assert "Each edition includes the Daily Pulse, when there was one, and every story from that day." in index
    rows = dict(re.findall(r'<a href="/archive/(\d{4}-\d{2}-\d{2})/" class="cc-day-link">(.*?)</a>', index))
    assert "cc-day-pulse" in rows["2026-12-03"] and "cc-day-pulse" in rows["2026-03-21"]
    assert "cc-day-pulse" not in rows["2026-10-01"]
    marked = {d for d, row in rows.items() if "cc-day-pulse" in row}
    assert marked == {d for d in rows if frontend.edition_has_pulse(d)}
    intro = re.search(r'<p class="cc-archive-intro">(.*?)</p>', index).group(1)
    assert not DASH_RE.search(intro) and not re.search(r"\d", intro)  # no counts


def test_sitemaps_list_editions_and_never_the_old_pulse_pages():
    assert not (DOCS / "sitemap-daily.xml").exists()
    for name in ("sitemap.xml", "sitemap-core.xml", "sitemap-archive.xml"):
        xml = (DOCS / name).read_text(encoding="utf-8")
        assert "/daily/" not in xml and "sitemap-daily" not in xml, name
    archive = (DOCS / "sitemap-archive.xml").read_text(encoding="utf-8")
    assert "<loc>https://www.christiancurator.com/archive/2026-03-21/</loc>" in archive
    assert "<loc>https://www.christiancurator.com/archive/2026-12-03/</loc>" in archive
    src = (ROOT / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert '("sitemap-daily.xml"' not in src
    workflow = (ROOT / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
    assert "sitemap-daily.xml" not in workflow and "docs/daily/" in workflow


def test_regenerate_sitemap_removes_the_old_daily_sitemap(tmp_path, monkeypatch):
    for name in ("TOPICS_DIR", "DAILY_DIR", "ARCHIVE_DIR", "VOICES_DIR"):
        monkeypatch.setattr(frontend, name, tmp_path / name.lower())
    monkeypatch.setattr(frontend, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(frontend, "SITEMAP_DIR", tmp_path)
    monkeypatch.setattr(frontend, "SITEMAP_PATH", tmp_path / "sitemap.xml")
    monkeypatch.setattr(frontend, "SITEMAP_LASTMOD_PATH", tmp_path / "lastmod.json")
    for sub in ("archive_dir/2026-12-03", "daily_dir/2026-12-03"):
        (tmp_path / sub).mkdir(parents=True)
        (tmp_path / sub / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "sitemap-daily.xml").write_text("<urlset/>", encoding="utf-8")
    frontend.regenerate_sitemap()
    assert not (tmp_path / "sitemap-daily.xml").exists()
    assert "/archive/2026-12-03/" in (tmp_path / "sitemap-archive.xml").read_text(encoding="utf-8")
    for xml in tmp_path.glob("*.xml"):
        assert "/daily/" not in xml.read_text(encoding="utf-8"), xml.name


@pytest.mark.parametrize("rel", ["frontend/pulse_block.py", "scripts/merge_pulse_into_editions.py",
                                 "tests/test_merged_editions.py"])
def test_no_dashes_in_the_files_this_change_wrote(rel):
    assert not DASH_RE.search((ROOT / rel).read_text(encoding="utf-8")), rel
