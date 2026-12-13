"""Search titles and descriptions for the pages on page two of Google
(Dec 13 2026): the /voices/ index and the discipleship, creation-care,
atonement and prayer hubs. Sources: frontend/topics_data.py (seo_title,
seo_description; written by scripts/sync_topic_head.py) and
curator/voice_generator.py (apply_voices_index_head)."""

import html as html_mod
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

import sync_topic_head as sth  # noqa: E402
from curator import voice_generator as vg  # noqa: E402
from frontend.topics_data import TOPICS_BY_SLUG  # noqa: E402

DOCS = REPO_ROOT / "docs"
TOPIC_SLUGS = ["discipleship", "creation-care", "atonement", "prayer"]
PAGES = {slug: DOCS / "topics" / slug / "index.html" for slug in TOPIC_SLUGS}
PAGES["voices"] = DOCS / "voices" / "index.html"
MAX_TITLE = 60
MAX_DESCRIPTION = 155
DASH_RE = re.compile("[\u2013\u2014]")


def meta(page: str, attr: str, key: str) -> str | None:
    for tag in re.findall(r"<meta\b[^>]*>", page):
        if re.search(rf'\b{attr}="{re.escape(key)}"', tag):
            return html_mod.unescape(re.search(r'\bcontent="([^"]*)"', tag).group(1))
    return None


def title(page: str) -> str:
    return html_mod.unescape(re.search(r"<title>(.*?)</title>", page, re.S).group(1)).strip()


def head(page: str) -> str:
    return page[:page.index("</head>")]


def article_schema(page: str) -> dict:
    for body in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(body)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "Article":
            return data
    raise AssertionError("no Article JSON-LD")


# ---------------------------------------------------------------- lengths

@pytest.mark.parametrize("name", sorted(PAGES))
def test_title_and_description_lengths(name):
    page = PAGES[name].read_text(encoding="utf-8")
    assert len(title(page)) <= MAX_TITLE, title(page)
    assert title(page).endswith(" | Christian Curator")
    desc = meta(page, "name", "description")
    assert desc and 110 <= len(desc) <= MAX_DESCRIPTION, desc


@pytest.mark.parametrize("name", sorted(PAGES))
def test_one_title_one_description_and_no_dashes(name):
    h = head(PAGES[name].read_text(encoding="utf-8"))
    assert h.count("<title>") == 1
    for attr, key in (("name", "description"), ("property", "og:title"), ("property", "og:description"),
                      ("name", "twitter:title"), ("name", "twitter:description")):
        assert len(re.findall(rf'<meta\b[^>]*\b{attr}="{re.escape(key)}"', h)) == 1, key
        assert not DASH_RE.search(meta(h, attr, key)), key
    assert not DASH_RE.search(title(h))


@pytest.mark.parametrize("slug", TOPIC_SLUGS)
def test_topic_data_holds_the_values_within_limits(slug):
    topic = TOPICS_BY_SLUG[slug]
    assert sth.length_problems(slug, topic["seo_title"], topic["seo_description"]) == []
    assert not topic["seo_title"].startswith("On ")


# ---------------------------------------------------------------- consistency

@pytest.mark.parametrize("slug", TOPIC_SLUGS)
def test_topic_page_tags_all_carry_the_topic_data(slug):
    topic = TOPICS_BY_SLUG[slug]
    page = PAGES[slug].read_text(encoding="utf-8")
    full = topic["seo_title"] + " | Christian Curator"
    assert title(page) == full
    assert meta(page, "name", "description") == topic["seo_description"]
    # Preview tags name the page without the site suffix (build_topic_og.py).
    assert meta(page, "property", "og:title") == topic["seo_title"]
    assert meta(page, "name", "twitter:title") == topic["seo_title"]
    assert meta(page, "property", "og:description") == topic["seo_description"]
    assert meta(page, "name", "twitter:description") == topic["seo_description"]
    schema = article_schema(page)
    assert schema["headline"] == full
    assert schema["description"] == topic["seo_description"]
    assert meta(page, "property", "og:image").startswith("https://www.christiancurator.com/og/topics/")


def test_every_topic_with_a_search_title_is_in_sync_with_its_page():
    stale = []
    for slug, topic in TOPICS_BY_SLUG.items():
        path = DOCS / "topics" / slug / "index.html"
        if not topic.get("seo_title") or not path.exists():
            continue
        page = path.read_text(encoding="utf-8")
        if sth.sync_page(slug, page, topic["seo_title"], topic["seo_description"]) != page:
            stale.append(slug)
    assert stale == [], "run: python scripts/sync_topic_head.py --apply"


def test_voices_index_tags_agree():
    page = PAGES["voices"].read_text(encoding="utf-8")
    assert title(page) == vg.VOICES_INDEX_TITLE
    assert meta(page, "name", "description") == vg.VOICES_INDEX_DESCRIPTION
    assert meta(page, "property", "og:title") == vg.VOICES_INDEX_TITLE
    assert meta(page, "name", "twitter:title") == vg.VOICES_INDEX_TITLE
    assert meta(page, "property", "og:description") == vg.VOICES_INDEX_DESCRIPTION
    assert meta(page, "name", "twitter:description") == vg.VOICES_INDEX_DESCRIPTION
    assert 'rel="canonical" href="https://www.christiancurator.com/voices/"' in page


# ---------------------------------------------------------------- the writers

TOPIC_PAGE = """<!DOCTYPE html><html><head>
<title>On Prayer | Christian Curator</title>
<meta content="Old &amp; long description." name="description"/>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "On Prayer | Christian Curator",
  "description": "Old & long description.",
  "publisher": {
    "@type": "Organization",
    "name": "Christian Curator"
  },
  "dateModified": "2026-11-12"
}
</script>
<script type="application/ld+json">{"@type": "FAQPage", "description": "faq stays"}</script>
</head><body><h1>On Prayer</h1><p>"description": "body stays"</p></body></html>"""


def test_set_head_changes_title_description_and_article_schema_only():
    out = sth.set_head(TOPIC_PAGE, "Prayer: How to Pray", 'God\'s "plan" & ours')
    assert "<title>Prayer: How to Pray | Christian Curator</title>" in out
    assert '<meta content="God\'s &quot;plan&quot; &amp; ours" name="description"/>' in out
    schema = article_schema(out)
    assert schema["headline"] == "Prayer: How to Pray | Christian Curator"
    assert schema["description"] == 'God\'s "plan" & ours'
    assert schema["dateModified"] == "2026-11-12" and schema["publisher"]["name"] == "Christian Curator"
    assert '"description": "faq stays"' in out and '"description": "body stays"' in out
    assert "<h1>On Prayer</h1>" in out
    assert sth.set_head(out, "Prayer: How to Pray", 'God\'s "plan" & ours') == out


def test_length_problems_flags_long_values():
    assert sth.length_problems("x", "A" * 41, "ok") == ["x: title is 61 characters (limit 60)"]
    assert sth.length_problems("x", "A" * 40, "d" * 156) == ["x: description is 156 characters (limit 155)"]
    assert sth.length_problems("x", "A" * 40, "d" * 155) == []


OLD_VOICES_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Voices | Christian Curator</title>
  <meta name="description" content="Meet the writers." />
  <link rel="canonical" href="https://www.christiancurator.com/voices/" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="Voices | Christian Curator" />
  <meta property="og:description" content="Meet the voices." />
  <meta property="og:url" content="https://www.christiancurator.com/voices/" />
</head>
<body><h1 class="cc-page-title">Voices</h1><meta name="description" content="body copy stays" /></body></html>"""


def test_voices_index_head_replaces_old_tags_and_is_idempotent():
    out = vg.apply_voices_index_head(OLD_VOICES_HEAD)
    h = head(out)
    assert title(out) == vg.VOICES_INDEX_TITLE
    assert "Voices | Christian Curator</title>" not in h.replace(vg.VOICES_INDEX_TITLE, "")
    assert "Meet the" not in h
    for key in ("og:title", "og:description"):
        assert h.count(f'property="{key}"') == 1
    assert h.count('name="description"') == 1
    assert '<meta property="og:type" content="website" />' in h
    assert '<meta property="og:url" content="https://www.christiancurator.com/voices/" />' in h
    assert 'content="body copy stays"' in out and '<h1 class="cc-page-title">Voices</h1>' in out
    assert vg.apply_voices_index_head(out) == out


def test_daily_voices_render_keeps_the_head(monkeypatch, tmp_path):
    """The index is re-rendered from the committed file; the head must survive."""
    (tmp_path / "index.html").write_text(
        OLD_VOICES_HEAD.replace(
            "<body>", '<body><main><p>x: 3 voices worth following.</p><div class="cc-voices-grid">old</div>\n</main>'),
        encoding="utf-8")
    monkeypatch.setattr(vg, "VOICES_DIR", tmp_path)
    out = vg._render_voices_index_raw([{"name": "Jen Wilkin", "slug": "jen-wilkin", "role": "Author", "bio": "Bio."}])
    assert title(out) == vg.VOICES_INDEX_TITLE
    assert meta(out, "name", "description") == vg.VOICES_INDEX_DESCRIPTION
    assert "/voices/jen-wilkin/" in out


def test_voices_constants_within_limits():
    assert len(vg.VOICES_INDEX_TITLE) <= MAX_TITLE
    assert len(vg.VOICES_INDEX_DESCRIPTION) <= MAX_DESCRIPTION
    assert not DASH_RE.search(vg.VOICES_INDEX_TITLE + vg.VOICES_INDEX_DESCRIPTION)
