"""An independent writer's own newsletter credits the writer by name.

Ryan Burge's source in fetcher/sources.py is "Ryan Burge" and the feed's
dc:creator is "Ryan Burge" too. Until Dec 4 2026 every byline dropped an
author equal to the outlet, so his pieces showed an unlinked "Ryan Burge",
his voice page collected no articles and stayed noindex.
"""
import json
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import frontend  # noqa: E402
from frontend.archive_sections import _byline as sections_byline  # noqa: E402
from curator import voice_pilot as vp  # noqa: E402
from curator.original_titles import byline_title  # noqa: E402
from frontend.bylines import byline_parts, register_filters  # noqa: E402
import build_recent_articles as recent  # noqa: E402

VOICES = {"ryan-burge": "ryan-burge", "ryan burge": "ryan-burge", "jane doe": "jane-doe"}
BURGE_LINK = '<a href="/voices/ryan-burge/"'
URL = "https://www.graphsaboutreligion.com/p/a-post"


def burge(**kw):
    a = {"title": "A Post", "url": URL, "source_name": "Ryan Burge", "author": "Ryan Burge",
         "independent": True, "final_score": 9}
    a.update(kw)
    return a


def outlet(**kw):
    a = {"title": "A Report", "url": "https://example.org/report", "source_name": "Religion News Service",
         "author": "Religion News Service", "independent": False, "final_score": 8}
    a.update(kw)
    return a


def _env():
    env = Environment(loader=FileSystemLoader(str(ROOT / "frontend")))
    env.filters["pub_title"] = byline_title
    env.filters["format_author_links"] = frontend.format_author_links
    env.filters["strip_html"] = lambda v: re.sub(r"<[^>]+>", "", v or "")
    env.filters["article_anchor"] = lambda u: "a0"
    register_filters(env)
    return env


def _text(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# ── the rule ────────────────────────────────────────────────────────────────

def test_rule_for_independents_and_outlets():
    assert byline_parts(burge()) == ("Ryan Burge", "")
    assert byline_parts(burge(author="")) == ("Ryan Burge", "")
    assert byline_parts(burge(author="ryan burge ")) == ("Ryan Burge", "")
    # a guest on his newsletter keeps the guest's name and the outlet
    assert byline_parts(burge(author="Jane Doe")) == ("Jane Doe", "Ryan Burge")
    # outlets: unchanged
    assert byline_parts(outlet()) == ("", "Religion News Service")
    assert byline_parts(outlet(author="")) == ("", "Religion News Service")
    assert byline_parts(outlet(author="Jane Doe")) == ("Jane Doe", "Religion News Service")


def test_independent_is_read_from_sources_when_the_row_lacks_the_flag():
    # article_history.json and yesterday.json rows do not carry "independent"
    a = burge()
    del a["independent"]
    assert byline_parts(a) == ("Ryan Burge", "")
    assert byline_parts({"source_name": "Christianity Today", "author": "Christianity Today"}) == \
        ("", "Christianity Today")


# ── every place a byline is printed ─────────────────────────────────────────

def test_archive_sections_byline():
    html = sections_byline(burge(), VOICES)
    assert BURGE_LINK in html
    assert _text(html) == "Ryan Burge"
    html = sections_byline(outlet(), VOICES)
    assert "<a " not in html and _text(html) == "Religion News Service"


def _source_line(article):
    """The homepage's source_line macro, rendered on its own."""
    src = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    macro = re.search(r"\{% macro source_line\(.*?\{%- endmacro %\}", src, re.S).group(0)
    return _env().from_string(macro + "{{ source_line(a) }}").render(a=article, voices_by_name=VOICES)


def test_homepage_source_line():
    html = _source_line(burge())
    assert BURGE_LINK in html
    assert _text(html) == "Ryan Burge"
    html = _source_line(outlet())
    assert "<a " not in html and _text(html) == "Religion News Service"
    html = _source_line(outlet(author="Jane Doe"))
    assert '<a href="/voices/jane-doe/"' in html and _text(html) == "Jane Doe , Religion News Service"


def _archive(articles):
    return _env().get_template("archive_template.html").render(
        articles=articles, yesterday_articles=[], date_iso="2026-12-04", date_display="December 4, 2026",
        prev_date_display="December 3, 2026", pulse_html="", sections_html="", voices_by_name=VOICES)


def _block(html, url):
    """The <article> (or lead block) that links ``url``."""
    for b in re.findall(r"<article\b.*?</article>", html, re.S):
        if url in b:
            return b
    raise AssertionError(f"no article block for {url}")


def test_archive_page_lead_and_list():
    for articles in ([burge(), outlet()], [outlet(final_score=10), burge()]):
        html = _archive(articles)
        b = _block(html, URL)
        assert BURGE_LINK in b
        assert _text(b).count("Ryan Burge") == 1, _text(b)
        o = _block(html, "https://example.org/report")
        assert "/voices/" not in o
        assert _text(o).count("Religion News Service") == 1


def _digest(articles):
    from frontend.topics_data import CATEGORIES, TOPICS, TOPICS_BY_CATEGORY
    return _env().get_template("digest_template.html").render(
        articles=articles, yesterday_articles=articles, world_news_articles=[],
        date="December 4, 2026", iso_date="2026-12-04", archive_dates=[], featured_topics=[],
        topics=TOPICS, topics_by_category=TOPICS_BY_CATEGORY, categories=CATEGORIES,
        voices_by_name=VOICES)


def test_digest_page_lead_and_list():
    for articles in ([burge(), outlet()], [outlet(final_score=10), burge()]):
        html = _digest(articles)
        metas = [m for m in re.findall(r'<div class="cc-headline(?:-lead)?-meta">.*?</div>', html, re.S)]
        assert len(metas) == 4  # today and yesterday, lead and list
        burge_metas = [m for m in metas if "Burge" in m]
        outlet_metas = [m for m in metas if "Religion News" in m]
        assert len(burge_metas) == 2 and len(outlet_metas) == 2
        for m in burge_metas:
            assert BURGE_LINK in m and _text(m) == "Ryan Burge", m
        for m in outlet_metas:
            assert "<a " not in m and _text(m) == "Religion News Service", m


def test_archive_meta_keeps_the_author(tmp_path):
    frontend._write_archive_meta(tmp_path, [burge(), outlet(), outlet(url="https://example.org/2", author="Jane Doe")])
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    rows = {a["url"]: a for a in meta["articles"]}
    assert rows[URL]["author"] == "Ryan Burge" and rows[URL]["authors"] == ["Ryan Burge"]
    assert rows["https://example.org/report"]["author"] == ""
    assert rows["https://example.org/2"]["author"] == "Jane Doe"
    assert meta["authors"] == ["Jane Doe", "Ryan Burge"]


# ── older archive pages: credit without a /voices/ link ─────────────────────

OLD_BLOCK = """<article class="cc-article"><div class="cc-article-content">
<a href="{url}" class="cc-article-title" target="_blank"
   onclick="gtag('event','article_click',{{'article_title':'A Post','article_source':'{source}','link_url':'{url}'}});">
  A Post</a>
<div class="cc-article-meta">{byline}</div></div></article>"""


def _old_archive(tmp_path, monkeypatch, blocks):
    day = tmp_path / "2026-11-18"
    day.mkdir()
    (day / "index.html").write_text("\n".join(blocks), encoding="utf-8")
    (day / "meta.json").write_text(json.dumps({"articles": [
        {"url": u, "original_title": t} for u, t in
        ((URL, "A Post"), ("https://example.org/report", "A Report"), (URL + "-guest", "A Guest Post"))]}),
        encoding="utf-8")
    monkeypatch.setattr(recent, "ARCHIVE_DIR", tmp_path)
    monkeypatch.setattr(recent, "load_exclusions", lambda path=None: {})


def test_collect_by_voice_credits_an_unlinked_eponymous_source(tmp_path, monkeypatch):
    _old_archive(tmp_path, monkeypatch, [
        OLD_BLOCK.format(url=URL, source="Ryan Burge", byline="<span>Ryan Burge</span>"),
        # an outlet with no author is nobody's piece
        OLD_BLOCK.format(url="https://example.org/report", source="Religion News Service",
                         byline="<span>Religion News Service</span>"),
        # a guest on his newsletter (printed, no voice page) is not his piece
        OLD_BLOCK.format(url=URL + "-guest", source="Ryan Burge",
                         byline='<span class="cc-author-link cc-article-author"><strong>Jane Roe</strong></span>'
                                ' <span class="cc-meta-dot">·</span> <span>Ryan Burge</span>'),
    ])
    by_voice = recent.collect_by_voice()
    assert set(by_voice) == {"ryan-burge"}
    assert [i["url"] for i in by_voice["ryan-burge"]] == [URL]
    assert by_voice["ryan-burge"][0]["title"] == "A Post"


def test_fallback_needs_a_live_voice_page(tmp_path, monkeypatch):
    _old_archive(tmp_path, monkeypatch, [
        OLD_BLOCK.format(url=URL, source="Ryan Burge", byline="<span>Ryan Burge</span>")])
    monkeypatch.setattr(recent, "eponymous_voice_slugs", lambda: {})
    assert recent.collect_by_voice() == {}
    monkeypatch.undo()
    assert recent.block_voice_slugs("<span>Ryan Burge</span>", "Ryan Burge", {"Ryan Burge": "ryan-burge"}) == {"ryan-burge"}
    assert recent.block_voice_slugs('<a href="/voices/jane-doe/">x</a>', "Ryan Burge",
                                    {"Ryan Burge": "ryan-burge"}) == {"jane-doe"}


# ── the published Burge page ────────────────────────────────────────────────

BIO_SOURCES = [
    "https://rap.wustl.edu/people/ryan-burge/",
    "https://www.graphsaboutreligion.com/about",
    "https://www.fortresspress.com/store/product/9781506488240/The-Nones",
]


def _entry():
    data = json.loads((ROOT / "docs" / "voices_data.json").read_text(encoding="utf-8"))
    return next(v for v in data if v["slug"] == "ryan-burge")


def test_burge_record_is_sourced():
    e = _entry()
    assert e["name"] == "Ryan Burge"
    assert e["bio_sources"] == BIO_SOURCES
    assert vp.has_sourced_bio(e)
    assert not e.get("reviewed")  # indexable on the rule, not on a pilot sign-off
    assert e["role"].startswith("Professor of Practice")
    assert e["affiliation"] == "Graphs about Religion"  # rendered as "Writes for"
    assert e["website"] == "https://www.graphsaboutreligion.com"
    assert not re.search("[\u2013\u2014]", json.dumps(e, ensure_ascii=False))
    assert not re.search(r"\b(five|six) books\b", e["bio"])


def test_burge_page_is_indexable_and_sourced():
    e = _entry()
    page = (ROOT / "docs" / "voices" / "ryan-burge" / "index.html").read_text(encoding="utf-8")
    assert "noindex" not in page
    assert e["bio"] in _text(page).replace("&#x27;", "'")
    assert "Compiled from public sources" in page
    for url in BIO_SOURCES:
        assert f'href="{url}"' in page, url
    writes_for = re.search(r"Writes for</span><span class=\"cc-meta-value\">([^<]*)<", page)
    assert writes_for and writes_for.group(1) == "Graphs about Religion"
    assert recent.V_START in page and "Recent Articles by Ryan Burge" in page
    assert not re.search("[\u2013\u2014]", _text(page))

    noindex = json.loads((ROOT / "frontend" / "voices_noindex.json").read_text(encoding="utf-8"))
    assert "ryan-burge" not in noindex
    sitemap = (ROOT / "docs" / "sitemap-voices.xml").read_text(encoding="utf-8")
    assert "<loc>https://www.christiancurator.com/voices/ryan-burge/</loc>" in sitemap


def test_burge_page_meets_the_indexing_rule():
    credited = {i["url"] for i in recent.collect_by_voice().get("ryan-burge", [])}
    assert len(credited) >= vp.MIN_INDEXABLE_PIECES
    assert not vp.needs_noindex(_entry(), credited)
