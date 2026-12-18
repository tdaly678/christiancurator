"""Internal links for topic hubs (Dec 13 2026): the /topics/ index, the
homepage All topics list, the Related topics block on each hub, and the
sitemaps. Code: frontend/hub_links.py, scripts/add_related_topics.py,
scripts/apply_home_topics.py."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from frontend import hub_links, topics_hub  # noqa: E402
from frontend.topic_redirects import retired_topic_slugs  # noqa: E402
import add_related_topics as art  # noqa: E402
import inject_featured_deep_dives as fdd  # noqa: E402

DOCS = ROOT / "docs"
TOPICS = DOCS / "topics"
SITE = "https://www.christiancurator.com"
LIVE = topics_hub.live_slugs()
DASH_RE = re.compile("[" + chr(0x2013) + chr(0x2014) + "]")
TOPIC_HREF_RE = re.compile(r'href="/topics/([a-z0-9-]+)/"')


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def topic_dirs() -> set[str]:
    return {d.name for d in TOPICS.iterdir() if d.is_dir()}


def robots(html: str) -> str:
    m = re.search(r'<meta[^>]*name="robots"[^>]*>', html)
    return m.group(0) if m else ""


def canonical(html: str) -> str:
    tag = re.search(r'<link[^>]*rel="canonical"[^>]*>', html).group(0)
    return re.search(r'href="([^"]+)"', tag).group(1)


# ── /topics/ index ──────────────────────────────────────────────────────────

def test_every_topic_dir_is_live_or_a_recorded_redirect():
    assert topic_dirs() == set(LIVE) | set(retired_topic_slugs())
    assert len(LIVE) == 70


def test_topics_index_lists_every_live_hub_and_no_redirect():
    linked = set(TOPIC_HREF_RE.findall(read(TOPICS / "index.html")))
    assert set(LIVE) <= linked
    assert not linked & set(retired_topic_slugs())
    assert linked <= topic_dirs()


def test_redirect_dirs_are_noindex_stubs():
    for slug in retired_topic_slugs():
        html = read(TOPICS / slug / "index.html")
        assert "noindex" in robots(html)
        assert 'http-equiv="refresh"' in html


# ── Related topics on each hub ──────────────────────────────────────────────

@pytest.fixture(scope="module")
def related():
    return hub_links.related_map()


def test_related_map_covers_every_hub_with_four_to_six_links(related):
    assert set(related) == set(LIVE)
    for slug, links in related.items():
        assert 4 <= len(links) <= 6, slug
        assert slug not in links
        assert len(set(links)) == len(links), slug
        assert set(links) <= set(LIVE), slug


def test_related_links_come_from_the_editorial_neighbours(related):
    neighbours = hub_links.load_neighbours()
    for slug, links in related.items():
        for other in links:
            assert other in neighbours[slug] or slug in neighbours[other], (slug, other)
        assert links[:hub_links.CORE_COUNT] == neighbours[slug][:hub_links.CORE_COUNT], slug


def test_every_unindexed_hub_gets_at_least_three_inbound_links(related):
    inbound = hub_links.inbound_counts(related)
    priority = hub_links.priority_slugs()
    assert len(priority) == 35
    for slug in priority:
        assert inbound[slug] >= 3, slug
    assert min(inbound.values()) >= 1


def test_related_map_is_deterministic(related):
    assert hub_links.related_map() == related
    assert hub_links.related_map(list(reversed(LIVE))) == related


def test_priority_hubs_are_preferred_among_relevant_hubs():
    neighbours = {"a": ["b", "c", "d", "e", "f", "g", "h"]}
    slugs = list("abcdefgh")
    for s in slugs[1:]:
        neighbours[s] = ["a"]
    picked = hub_links.related_map(slugs, priority={"h"}, neighbours=neighbours)["a"]
    assert picked[:3] == ["b", "c", "d"]
    assert "h" in picked and len(picked) == 6


def test_data_files_name_only_live_hubs():
    neighbours = hub_links.load_neighbours()
    assert set(neighbours) == set(LIVE)
    for slug, links in neighbours.items():
        assert len(links) >= hub_links.RELATED_COUNT, slug
        assert slug not in links and set(links) <= set(LIVE), slug
    assert hub_links.priority_slugs() <= set(LIVE)


@pytest.mark.parametrize("slug", LIVE)
def test_published_hub_carries_the_generated_block(slug, related):
    html = read(TOPICS / slug / "index.html")
    assert html.count(art.MARKER_START) == 1 and html.count(art.MARKER_END) == 1
    links = art.current_links(html)
    assert links == related[slug]
    assert 4 <= len(links) <= 6 and slug not in links
    for other in links:
        assert (TOPICS / other / "index.html").exists()
    # Re-applying writes nothing new.
    assert art.render_page(html, related[slug]) == html


def test_related_block_escapes_names_and_has_no_dashes():
    block = art.build_section_html(["worship-and-liturgy", "lords-supper"])
    assert "Worship &amp; Liturgy" in block
    assert not DASH_RE.search(block)
    text = re.sub(r"<style>.*?</style>", "", block, flags=re.S)
    assert not re.search(r"\d", re.sub(r"<[^>]+>", " ", text))


def test_related_block_is_framed_as_debates_with_each_hub_question():
    """Dec 18 2026: the block is headed "Keep reading: related debates" and
    each link carries the question topics_data.py holds for that hub."""
    from frontend.topics_data import TOPICS
    hooks = {t["slug"]: t["hook"] for t in TOPICS}
    slugs = ["worship-and-liturgy", "lords-supper", "eschatology"]
    block = art.build_section_html(slugs)
    assert '<div class="cc-related-topics-label">Keep reading: related debates</div>' in block
    assert "Deep-Dive" not in block
    assert TOPIC_HREF_RE.findall(block) == slugs  # same links, same order
    for slug in slugs:
        link = re.search(rf'<a class="cc-related-topic-link" href="/topics/{slug}/">(.*?)</a>', block).group(1)
        assert '<span class="cc-related-topic-name">' in link
        question = re.search(r'<span class="cc-related-topic-q">(.*?)</span>', link).group(1)
        assert art.html_mod.unescape(question) == hooks[slug]
    # a slug with no question still gets a plain link
    assert "cc-related-topic-q" not in art.link_html("not-a-topic")


def test_check_mode_passes_on_the_committed_pages(capsys):
    assert art.main(["--check"]) == 0
    assert "Stale: 0 of 70" in capsys.readouterr().out


# ── Homepage ────────────────────────────────────────────────────────────────

def test_all_topics_block_links_every_hub_once():
    block = hub_links.all_topics_html()
    slugs = TOPIC_HREF_RE.findall(block)
    assert sorted(slugs) == sorted(LIVE)
    assert 'href="/topics/"' in block
    assert not DASH_RE.search(block)
    text = re.sub(r"<style>.*?</style>", "", block, flags=re.S)
    assert not re.search(r"\d", re.sub(r"<[^>]+>", " ", text))  # no counts
    assert "<script" not in block  # plain crawlable links


def test_published_homepage_links_every_hub_and_the_index_pages():
    html = read(DOCS / "index.html")
    assert set(LIVE) <= set(TOPIC_HREF_RE.findall(html))
    assert not set(retired_topic_slugs()) & set(TOPIC_HREF_RE.findall(html))
    footer = re.search(r'<footer class="cc-footer">.*?</footer>', html, re.S).group(0)
    for href in ("/topics/", "/archive/", "/digest/"):
        assert f'href="{href}"' in footer, href
    assert html.count(hub_links.ALL_START) == 1
    assert html.index(hub_links.ALL_END) < html.index("</main>")


def test_apply_all_topics_is_idempotent_and_homepage_only():
    html = read(DOCS / "index.html")
    assert hub_links.apply_all_topics(html) == html
    bare = hub_links._ALL_RE.sub("", html)
    assert hub_links.ALL_START not in bare
    once = hub_links.apply_all_topics(bare)
    assert once.count(hub_links.ALL_START) == 1
    assert hub_links.apply_all_topics(once) == once
    other = read(TOPICS / "baptism" / "index.html")
    assert hub_links.apply_all_topics(other) == other


def test_template_prints_the_block_so_the_daily_run_keeps_it():
    import test_homepage_layout as thl  # same directory; reuses its template harness
    articles = [thl.art(i, col) for col in ("church", "commentary", "news") for i in range(30)]
    layout = thl.layout_mod.build_homepage_layout(articles, [], [])
    assert hub_links.ALL_START not in thl.render(layout)
    html = thl.render(layout, all_topics_block=hub_links.all_topics_html())
    assert html.count(hub_links.ALL_START) == 1
    assert set(LIVE) <= set(TOPIC_HREF_RE.findall(html))
    assert html.index(hub_links.ALL_END) < html.index("</main>")
    assert "all_topics_block=all_topics_html()" in read(ROOT / "frontend" / "__init__.py")


def test_deep_dives_block_stays_above_the_all_topics_list():
    html = "<main>x\n" + hub_links.all_topics_html() + "  </main>"
    block = fdd.BLOCK_START + "dd" + fdd.BLOCK_END
    once = fdd.inject(html, block)
    assert once.index(fdd.BLOCK_START) < once.index(hub_links.ALL_START) < once.index("</main>")
    assert fdd.inject(once, block) == once
    assert fdd.ALL_TOPICS_START == hub_links.ALL_START


# ── Sitemaps, robots, canonicals ────────────────────────────────────────────

def locs(name: str) -> list[str]:
    return re.findall(r"<loc>([^<]+)</loc>", read(DOCS / name))


def test_sitemap_index_lists_core_and_topics():
    index = locs("sitemap.xml")
    assert f"{SITE}/sitemap-core.xml" in index
    assert f"{SITE}/sitemap-topics.xml" in index


def test_topics_sitemap_has_every_live_hub_and_no_redirect():
    assert sorted(locs("sitemap-topics.xml")) == sorted(f"{SITE}/topics/{s}/" for s in LIVE)


def test_core_sitemap_has_the_index_pages():
    core = locs("sitemap-core.xml")
    for path in ("/", "/topics/", "/archive/", "/digest/"):
        assert f"{SITE}{path}" in core, path


@pytest.mark.parametrize("path", ["topics", "archive", "digest"] + [f"topics/{s}" for s in LIVE])
def test_listed_pages_are_indexable_with_their_own_canonical(path):
    html = read(DOCS / path / "index.html")
    assert "noindex" not in robots(html)
    assert canonical(html) == f"{SITE}/{path}/"


def test_priority_file_is_dated():
    data = json.loads(read(hub_links.PRIORITY_PATH))
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["as_of"])
