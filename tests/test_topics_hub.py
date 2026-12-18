"""The /topics/ hub page and its click tracking, the plain Topics nav link and
topic page breadcrumbs (S9, S9b)."""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import add_breadcrumbs  # noqa: E402
import add_topics_nav  # noqa: E402
import build_topics_index  # noqa: E402
from frontend.topics_hub import (  # noqa: E402
    HUB_CATEGORIES,
    HUB_TOPICS,
    has_four_views,
    hub_category,
    hub_sections,
    live_slugs,
    search_terms,
    topic_count,
)

FORBIDDEN_BUCKETS = re.compile(r"\b(debates?|controvers\w*|other|misc\w*)\b", re.I)


def filter_matches(query: str, terms: str) -> bool:
    """Python twin of the hub page's JS filter: every query word must be the
    start of some term word."""
    words = terms.split()
    q = re.findall(r"[a-z0-9]+", query.lower().replace("'", ""))
    return all(any(w.startswith(t) for w in words) for t in q)


def matching_slugs(query: str) -> set[str]:
    return {s for s in live_slugs() if filter_matches(query, search_terms(s))}


# ── Category assignment ─────────────────────────────────────────────────────

def test_every_live_topic_in_exactly_one_category():
    live = set(live_slugs())
    assert live, "no live topic pages found"
    assert live == set(HUB_TOPICS), (
        f"missing: {sorted(live - set(HUB_TOPICS))}, extra: {sorted(set(HUB_TOPICS) - live)}")
    sections = hub_sections()
    placed = [t["slug"] for s in sections for t in s["topics"]]
    assert sorted(placed) == sorted(live)
    assert len(placed) == len(set(placed))


def test_six_named_categories_no_catch_all_bucket():
    assert [c for c, _ in HUB_CATEGORIES] == [
        "scripture-and-interpretation", "doctrine", "church-and-practice",
        "christian-living", "culture-and-ethics", "faith-and-doubt"]
    for cat_id, name in HUB_CATEGORIES:
        assert not FORBIDDEN_BUCKETS.search(name)
    for s in hub_sections():
        assert s["topics"], f"empty category {s['id']}"


def test_contested_topics_sit_under_their_subject():
    assert hub_category("baptism")[0] == "doctrine"
    assert hub_category("eschatology")[0] == "doctrine"
    assert hub_category("complementarianism-egalitarianism")[0] == "church-and-practice"
    for slug in ("apologetics", "faith-deconstruction", "progressive-christianity"):
        assert hub_category(slug)[0] == "faith-and-doubt"


def test_lines_are_6_to_10_words_without_dashes():
    for slug, (_cat, line) in HUB_TOPICS.items():
        n = len(line.split())
        assert 6 <= n <= 10, f"{slug}: {n} words"
        assert "—" not in line and "–" not in line and " - " not in line, slug
        assert "#" not in line


# ── Filter synonyms ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("query,slug", [
    ("rapture", "eschatology"),
    ("millennium", "eschatology"),
    ("deconversion", "faith-deconstruction"),
    ("deconstruct", "faith-deconstruction"),
    ("communion", "lords-supper"),
    ("tongues", "holy-spirit-spiritual-gifts"),
    ("calvinism", "predestination-free-will"),
    ("women pastors", "complementarianism-egalitarianism"),
    ("chatgpt", "artificial-intelligence"),
    ("lord's supper", "lords-supper"),
    ("rapt", "eschatology"),
])
def test_synonyms_find_the_topic(query, slug):
    assert slug in matching_slugs(query)


def test_filter_narrows():
    assert len(matching_slugs("rapture")) < 5
    assert matching_slugs("zzzz") == set()
    assert len(matching_slugs("")) == topic_count()


# ── Four views ──────────────────────────────────────────────────────────────

def test_four_views_tag_follows_the_page():
    assert has_four_views("eschatology")
    assert not has_four_views("baptism")
    tagged = {t["slug"] for s in hub_sections() for t in s["topics"] if t["four_views"]}
    assert "eschatology" in tagged


# ── Hub page ────────────────────────────────────────────────────────────────

def _page() -> str:
    return build_topics_index.render_page(hub_sections())


def test_hub_page_head_and_schema():
    page = _page()
    assert "<title>Topics | Christian Curator</title>" in page
    desc = re.search(r'<meta name="description" content="([^"]+)"', page).group(1)
    assert 50 <= len(desc) <= 160
    assert '<link rel="canonical" href="https://www.christiancurator.com/topics/" />' in page
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    data = json.loads(blocks[0])
    graph = {g["@type"]: g for g in data["@graph"]}
    lst = graph["CollectionPage"]["mainEntity"]
    assert lst["@type"] == "ItemList"
    assert lst["numberOfItems"] == topic_count() == len(lst["itemListElement"])
    urls = {i["url"] for i in lst["itemListElement"]}
    assert urls == {f"https://www.christiancurator.com/topics/{s}/" for s in live_slugs()}
    assert [i["name"] for i in graph["BreadcrumbList"]["itemListElement"]] == ["Home", "Topics"]


def test_hub_page_plain_links_jump_row_and_no_js_fallback():
    page = _page()
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    for slug in live_slugs():
        cat_id, _ = hub_category(slug)
        # A plain, crawlable href: no redirect wrapper, no query string.
        assert (f'<a href="/topics/{slug}/" data-pos="topics-hub" data-topic="{slug}" '
                f'data-category="{cat_id}">') in main, slug
    for cat_id, _name in HUB_CATEGORIES:
        assert f'<a href="#{cat_id}">' in main
        assert f'id="{cat_id}"' in main
    # The filter box only appears when the script un-hides it.
    assert re.search(r'<div class="cc-hub-filter" id="cc-hub-filter" hidden>', page)
    # No image cards.
    assert "<img" not in main
    assert "four views" in main.lower()


def test_hub_page_start_row_and_bottom_signup():
    """Dec 18 2026: a "Start with these" row of five hubs sits between the
    jump links and the categories, and the page ends with the signup block."""
    from frontend import site_skin
    from frontend.topics_data import TOPICS
    page = _page()
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    row = re.search(r'<section class="cc-hub-start" id="cc-hub-start".*?</section>', main, re.S).group(0)
    assert main.index('class="cc-hub-jump"') < main.index(row) < main.index('class="cc-hub-cat"')
    assert ">Start with these</h2>" in row
    slugs = re.findall(r'<a href="/topics/([a-z0-9-]+)/" data-pos="topics-hub-start"', row)
    assert slugs == list(build_topics_index.START_SLUGS) == [
        "artificial-intelligence", "faith-deconstruction", "biblical-literacy", "eschatology",
        "complementarianism-egalitarianism"]
    assert set(slugs) <= set(live_slugs())
    names = {t["slug"]: t["name"] for t in TOPICS}
    hooks = {t["slug"]: t["hook"] for t in TOPICS}
    for slug in slugs:
        assert f'>{build_topics_index.esc(names[slug])}</a>' in row, slug
        assert f'<span class="cc-hub-start-line">{build_topics_index.esc(hooks[slug])}</span>' in row, slug
    # The row's links are not filter items, and the filter hides the row while a word is typed.
    assert "cc-hub-topic" not in row and row.count("<a ") == 5
    assert main.count('data-pos="topics-hub"') == topic_count()
    assert 'if (start) start.hidden = q.length > 0;' in page
    assert not re.search("[\u2013\u2014]|&mdash;|&ndash;|#\\w", re.sub(r"<[^>]+>", " ", row))
    assert not re.search(r"\d", re.sub(r"<[^>]+>", " ", row))  # no counts
    # Signup: one block, last thing in <main>, GA4 source topics-index.
    assert page.count(site_skin.SIGNUP_START) == 1 and site_skin.TOP_SIGNUP_START not in page
    assert main.rstrip().endswith(site_skin.SIGNUP_END)
    assert 'name="source" value="topics-index"' in main
    assert page.count('<form class="cc-inline-signup-form"') == 1
    assert page.count("/assets/signup.js?v=") == 1
    assert '<a href="/#cc-email-box" class="cc-subscribe-btn">Get the Daily Digest</a>' in page


def test_hub_page_start_row_skips_a_slug_with_no_page():
    sections = [{"id": "doctrine", "name": "Doctrine", "topics": [
        {"slug": "eschatology", "name": "Eschatology & End Times", "line": "x", "four_views": True, "terms": "x"}]}]
    row = build_topics_index.build_start_html(sections)
    assert re.findall(r'href="/topics/([a-z0-9-]+)/"', row) == ["eschatology"]
    assert build_topics_index.build_start_html([]) == ""


def test_hub_page_copy_rules():
    page = _page()
    intro = re.search(r'<p class="cc-hub-intro">(.*?)</p>', page).group(1)
    assert "—" not in page and "–" not in page
    assert "#" not in intro
    assert not re.search(r"\d", intro), "intro must not give counts"
    assert not re.search(r"\bfeeds?\b|\bsources\b", intro, re.I)


def test_committed_hub_page_is_current():
    committed = (REPO / "docs" / "topics" / "index.html").read_text(encoding="utf-8")
    year = re.compile(r"&copy; \d{4}")
    assert year.sub("", committed) == year.sub("", _page()), (
        "docs/topics/index.html is stale: run python scripts/build_topics_index.py")


def test_hub_click_tracking():
    page = _page()
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    assert main.count('data-pos="topics-hub"') == topic_count()
    # Every tracked link goes straight to its topic page.
    for href in re.findall(r'<a href="([^"]*)" data-pos="topics-hub"', main):
        assert re.fullmatch(r"/topics/[a-z0-9-]+/", href), href
    script = page.rsplit("<script>", 1)[1]
    assert 'gtag("event", "article_click"' in script
    for param in ("position:", "topic:", "topic_category:", "hub_filter:", "link_url: a.href",
                  'transport_type: "beacon"'):
        assert param in script, param
    assert "preventDefault" not in script and "location.href" not in script
    # Tracking does not depend on the filter box.
    assert script.count("(function ()") == 2


# ── Video badge ─────────────────────────────────────────────────────────────

def test_video_badge_links_to_the_eschatology_videos():
    assert build_topics_index.has_video("eschatology")
    assert not build_topics_index.has_video("baptism")
    assert not build_topics_index.has_video("no-such-topic")
    page = _page()
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    badges = re.findall(r'<a class="cc-hub-video"[^>]*>(.*?)</a>', main)
    with_video = [s for s in live_slugs() if build_topics_index.has_video(s)]
    assert len(badges) == len(with_video) >= 1
    row = re.search(r'<li class="cc-hub-topic"[^>]*>(?:(?!</li>).)*data-topic="eschatology"'
                    r'(?:(?!</li>).)*</li>', main, re.S).group(0)
    link = re.search(r'<a class="cc-hub-video"[^>]*>', row).group(0)
    assert 'href="/topics/eschatology/#video"' in link
    # The anchor exists on the topic page.
    topic = (REPO / "docs" / "topics" / "eschatology" / "index.html").read_text(encoding="utf-8")
    assert 'id="video"' in topic
    # Its own position, so the per-topic link counts stay one per topic.
    assert 'data-pos="topics-hub-video"' in link
    assert 'data-pos="topics-hub"' not in link
    # A plain text link: no player, no thumbnail, no embed on the hub.
    for banned in ("<iframe", "<video", "<img", "youtube", "ytimg"):
        assert banned not in main, banned


def test_video_badge_copy_rules():
    main = _page().split("<main", 1)[1].split("</main>", 1)[0]
    for link, text in re.findall(r'(<a class="cc-hub-video"[^>]*>)(.*?)</a>', main):
        label = re.search(r'aria-label="([^"]*)"', link).group(1)
        for copy in (text, label):
            assert "—" not in copy and "–" not in copy and " - " not in copy
            assert "#" not in copy
            assert not re.search(r"\d", copy), "no counts on the badge"
        assert text == "Video"


# ── Nav: plain Topics link ──────────────────────────────────────────────────

def test_nav_block_is_a_plain_topics_link():
    block = add_topics_nav.build_topics_html()
    inner = [ln.strip() for ln in block.strip().splitlines()[1:-1]]
    assert inner == ['<a class="cc-nav-topics" href="/topics/">Topics</a>']
    assert "<button" not in block and "dropdown-menu" not in block and "hidden" not in block
    assert "@media" not in add_topics_nav.TOPICS_CSS


def test_no_page_keeps_the_topics_dropdown():
    stale = []
    for path in sorted((REPO / "docs").rglob("*.html")):
        html = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"<button[^>]*>\s*Topics\s*</button>", html) or "cc-nav-dropdown-topics" in html:
            stale.append(str(path.relative_to(REPO)))
    assert not stale, f"run python scripts/add_topics_nav.py: {stale[:5]}"


def test_hub_marks_topics_current():
    nav = re.search(r'<nav class="cc-nav">.*?</nav>', _page(), re.S).group(0)
    assert '<a class="cc-nav-topics" href="/topics/" aria-current="page">Topics</a>' in nav
    assert 'class="active"' not in nav


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


@pytest.mark.parametrize("name", [
    "template.html", "digest_template.html", "archive_template.html", "daily_template.html"])
def test_templates_carry_the_current_nav(name):
    src = (REPO / "frontend" / name).read_text(encoding="utf-8")
    m = add_topics_nav.HTML_BLOCK_RE.search(src)
    assert m, f"{name} has no Topics nav markers"
    assert _norm(m.group(0)) == _norm(add_topics_nav.build_topics_html()), (
        f"{name} nav is stale: run python scripts/add_topics_nav.py")
    assert _norm(add_topics_nav.TOPICS_CSS) in _norm(src)


def test_archive_index_python_nav_is_current():
    src = (REPO / "frontend" / "__init__.py").read_text(encoding="utf-8")
    assert '<a class="cc-nav-topics" href="/topics/">Topics</a>' in src
    assert "cc-nav-dropdown-topics" not in src and "cc-nav-submenu" not in src


def test_nav_rewrite_is_idempotent(tmp_path):
    src = (REPO / "frontend" / "archive_template.html").read_text(encoding="utf-8")
    once, _, _ = add_topics_nav._patch_html(src)
    twice, h, c = add_topics_nav._patch_html(once)
    assert once == twice and not h and not c


# ── Breadcrumbs ─────────────────────────────────────────────────────────────

def test_breadcrumb_rewrite_on_a_copy(tmp_path):
    src = REPO / "docs" / "topics" / "baptism" / "index.html"
    page = tmp_path / "baptism" / "index.html"
    page.parent.mkdir()
    shutil.copy(src, page)
    html = page.read_text(encoding="utf-8")
    # Rewind to the old two-level trail.
    old = add_breadcrumbs.BREADCRUMB_NAV_RE.sub(
        '<nav aria-label="Breadcrumb" class="cc-breadcrumb"><a href="/">Home</a>'
        '<span class="cc-breadcrumb-sep">›</span><a href="/#topics">Topics</a>'
        '<span class="cc-breadcrumb-sep">›</span><span aria-current="page">Baptism</span></nav>',
        html)
    page.write_text(old, encoding="utf-8")
    assert "updated" in add_breadcrumbs.process_topic_page(page)
    new = page.read_text(encoding="utf-8")
    assert '<a href="/topics/">Topics</a>' in new
    assert '<a href="/topics/#doctrine">Doctrine</a>' in new
    assert new.count('class="cc-breadcrumb"') == 1
    assert "no change" in add_breadcrumbs.process_topic_page(page)


def test_every_topic_page_has_category_breadcrumb():
    for slug in live_slugs():
        html = (REPO / "docs" / "topics" / slug / "index.html").read_text(encoding="utf-8")
        cat_id, cat_name = hub_category(slug)
        navs = add_breadcrumbs.BREADCRUMB_NAV_RE.findall(html)
        assert len(navs) == 1, slug
        assert '<a href="/topics/">Topics</a>' in navs[0], slug
        assert f'<a href="/topics/#{cat_id}">' in navs[0], slug
        ld = add_breadcrumbs.BREADCRUMB_JSONLD_RE.findall(html)
        assert len(ld) == 1, slug
        data = json.loads(re.sub(r"^<script[^>]*>|</script>$", "", ld[0]))
        names = [i["name"] for i in data["itemListElement"]]
        assert names[:3] == ["Home", "Topics", cat_name], slug
        assert data["itemListElement"][2]["item"].endswith(f"/topics/#{cat_id}")
