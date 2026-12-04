"""Voices cleanup approved by Tom on Dec 4 2026.

Two WORLD writers merged under the name WORLD uses now (Elizabeth Russell into
Elizabeth Black, Bekah McCallum into Bekah Bernhardt), the wrong-person page
dan-perkins retired, r-albert-mohler shown as "R. Albert Mohler Jr.", and a
website for michael-brown. Also the guard that keeps a merged or retired voice
from ever getting a new page.
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import frontend  # noqa: E402
from curator.author_names import voice_slug  # noqa: E402
from curator.voice_generator import extract_new_authors, load_voice_redirects  # noqa: E402
import voices_cleanup_2026_12_04 as cleanup  # noqa: E402

DOCS = ROOT / "docs"
VOICES = DOCS / "voices"
REDIRECTS = json.loads((ROOT / "frontend" / "voices_redirects.json").read_text(encoding="utf-8"))
DATA = {v["slug"]: v for v in json.loads((DOCS / "voices_data.json").read_text(encoding="utf-8"))}

MERGED = {"elizabeth-russell": ("Elizabeth Russell", "elizabeth-black", "Elizabeth Black"),
          "bekah-mccallum": ("Bekah McCallum", "bekah-bernhardt", "Bekah Bernhardt")}
OLD_NAMES = ["Elizabeth Russell", "Bekah McCallum", "Dan Perkins"]


def _article(author):
    return {"source_type": "christian", "author": author}


# ── Mohler: the display name carries the suffix, the bare name still resolves ──

def test_mohler_display_name_and_slug():
    assert DATA["r-albert-mohler"]["name"] == "R. Albert Mohler Jr."
    page = (VOICES / "r-albert-mohler" / "index.html").read_text(encoding="utf-8")
    assert "<title>R. Albert Mohler Jr.: Articles and Bio | Christian Curator</title>" in page
    assert '<h1 class="cc-voice-name">R. Albert Mohler Jr.</h1>' in page
    assert '"name": "R. Albert Mohler Jr."' in page
    assert "Jr. Jr." not in page
    assert not re.search(r"R\. Albert Mohler(?! Jr\.)", page)


@pytest.mark.parametrize("byline", [
    "R. Albert Mohler", "R. Albert Mohler Jr.", "R. Albert Mohler, Jr.", "r. albert mohler jr",
])
def test_mohler_bylines_resolve_with_or_without_the_suffix(byline):
    by_name = frontend.load_voices_by_name()
    assert by_name["r. albert mohler"] == "r-albert-mohler"
    assert by_name["r. albert mohler jr."] == "r-albert-mohler"
    from curator.author_names import split_authors
    (name,) = split_authors(byline)
    assert voice_slug(name, by_name) == "r-albert-mohler"
    assert 'href="/voices/r-albert-mohler/"' in frontend.format_author_links(byline, by_name)


def test_bare_name_alias_never_overrides_or_revives(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "voices_data.json").write_text(json.dumps([
        {"name": "John Smith Jr.", "slug": "john-smith-jr"},
        {"name": "John Smith", "slug": "john-smith"},          # his own page wins
        {"name": "Henry Jones III", "slug": "henry-jones"},
        {"name": "Sam Retired Jr.", "slug": "sam-retired-jr"},
    ]), encoding="utf-8")
    monkeypatch.setattr(frontend, "DOCS_DIR", docs)
    by_name = frontend.load_voices_by_name()
    assert by_name["john smith"] == "john-smith"
    assert by_name["henry jones"] == "henry-jones"
    # The live redirect map retires "Dan Perkins": a suffixed page never brings a retired name back.
    (docs / "voices_data.json").write_text(json.dumps([
        {"name": "Dan Perkins Jr.", "slug": "dan-perkins-jr"}]), encoding="utf-8")
    assert "dan perkins" not in frontend.load_voices_by_name()


# ── Merges ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("loser", sorted(MERGED))
def test_merged_voice_is_a_stub_to_the_survivor(loser):
    old_name, to, new_name = MERGED[loser]
    assert REDIRECTS[loser] == {"to": to, "name": old_name}
    assert loser not in DATA and DATA[to]["name"] == new_name
    stub = (VOICES / loser / "index.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, follow" />' in stub
    assert f'<link rel="canonical" href="https://www.christiancurator.com/voices/{to}/" />' in stub
    assert f'<meta http-equiv="refresh" content="0; url=/voices/{to}/" />' in stub
    assert 'data-pagefind-ignore="all"' in stub
    assert loser in json.loads((ROOT / "frontend" / "voices_noindex.json").read_text())
    assert f"/voices/{loser}/<" not in (DOCS / "sitemap-voices.xml").read_text()
    assert frontend.load_voices_by_name()[old_name.lower()] == to
    sys.path.insert(0, str(ROOT / "scripts"))
    import merge_duplicate_voices
    assert merge_duplicate_voices.PAIRS[loser] == to


def test_no_stored_byline_or_link_uses_an_old_name():
    for meta in sorted((DOCS / "archive").glob("*/meta.json")):
        d = json.loads(meta.read_text(encoding="utf-8"))
        names = set(d.get("authors") or [])
        for a in d.get("articles", []):
            names.add(a.get("author") or "")
            names.update(a.get("authors") or [])
        for old in OLD_NAMES:
            assert old not in names, f"{meta.parent.name}: {old}"
    gone = [f"/voices/{s}/" for s in ("elizabeth-russell", "bekah-mccallum", "dan-perkins")]
    pages = [DOCS / "index.html", DOCS / "digest" / "index.html", VOICES / "index.html",
             *sorted((DOCS / "archive").glob("*/index.html")),
             *sorted(VOICES.glob("*/index.html")), *sorted((DOCS / "topics").glob("*/index.html"))]
    for page in pages:
        if page.parent.name in ("elizabeth-russell", "bekah-mccallum", "dan-perkins"):
            continue
        html = page.read_text(encoding="utf-8", errors="replace")
        for href in gone:
            assert href not in html, f"{page.relative_to(ROOT)} links {href}"


def test_survivor_records_are_sourced():
    black, bekah = DATA["elizabeth-black"], DATA["bekah-bernhardt"]
    assert black["bio"] == "Elizabeth Black writes news for WORLD, including briefs for The Sift."
    assert (black["role"], black["affiliation"]) == ("News Writer", "WORLD")
    # wng.org/authors/elizabeth-black was a 404 on Dec 4 2026: no visible website, and no link to it.
    assert black["website"] == ""
    assert black["bio_sources"] and "https://wng.org/authors/elizabeth-black" not in black["bio_sources"]
    assert bekah["bio"].startswith("Bekah Bernhardt is a reviewer, reporter, and editorial assistant at WORLD.")
    assert bekah["website"] == "https://wng.org/authors/bekah-bernhardt"
    assert bekah["bio_sources"] == ["https://wng.org/authors/bekah-bernhardt"]
    for slug, entry in (("elizabeth-black", black), ("bekah-bernhardt", bekah)):
        page = (VOICES / slug / "index.html").read_text(encoding="utf-8")
        assert entry["bio"] in page
        assert "women navigate faith" not in page
        assert not {chr(0x2013), chr(0x2014)} & set(entry["bio"] + entry["role"])


# ── Dan Perkins: retired, the one piece credited to its real writer ───────────

def test_dan_perkins_is_retired_and_the_piece_is_lauren_smyths():
    assert REDIRECTS["dan-perkins"]["to"] == ""
    assert "wrong person" in REDIRECTS["dan-perkins"]["retired"]
    assert "dan-perkins" not in DATA
    assert "dan perkins" not in frontend.load_voices_by_name()
    stub = (VOICES / "dan-perkins" / "index.html").read_text(encoding="utf-8")
    assert "noindex" in stub and 'url=/voices/"' in stub
    meta = json.loads((DOCS / "archive" / "2026-04-17" / "meta.json").read_text(encoding="utf-8"))
    (row,) = [a for a in meta["articles"]
              if a["url"] == "https://wng.org/articles/is-the-west-breaking-up-1776133640"]
    assert row["author"] == "Lauren Smyth" and row["authors"] == ["Lauren Smyth"]
    assert "Lauren Smyth" in meta["authors"]
    assert not (VOICES / "lauren-smyth").exists()


# ── Michael Brown ────────────────────────────────────────────────────────────

def test_michael_brown_website():
    assert DATA["michael-brown"]["website"] == "https://askdrbrown.org"
    page = (VOICES / "michael-brown" / "index.html").read_text(encoding="utf-8")
    assert page.count('<a href="https://askdrbrown.org"') == 1
    schema = re.search(r'data-cc-marker="CC-PERSON-SCHEMA"[^>]*>(.*?)</script>', page, re.S)
    assert json.loads(schema.group(1))["sameAs"] == ["https://askdrbrown.org"]


# ── Persistence: a merged or retired voice never mints a page again ──────────

def test_redirected_names_and_slugs_never_mint_a_page():
    articles = [_article(n) for n in
                ("Elizabeth Russell", "Bekah McCallum", "Dan Perkins", "R. Albert Mohler Jr.",
                 "elizabeth  russell", "Kevin DeYoung")]
    # existing_slugs is empty: as if every stub directory had been deleted.
    got = [a["slug"] for a in extract_new_authors(articles, existing_slugs=set())]
    assert got == ["kevin-deyoung"]


def test_redirect_guard_matches_by_name_when_the_slug_differs():
    redirects = {"old-slug": {"to": "jane-new", "name": "Jane Old"},
                 "acct": {"to": "", "name": "Posting Account"},
                 "nameless": {"to": "x"}}
    articles = [_article("Jane Old"), _article("Posting Account"), _article("Jane New"),
                _article("Old Slug")]
    got = [a["slug"] for a in extract_new_authors(articles, existing_slugs=set(), redirects=redirects)]
    assert got == ["jane-new"]          # "Old Slug" slugs to old-slug, a redirected slug
    assert extract_new_authors([_article("Jane Old")], set(), redirects={}) == [
        {"name": "Jane Old", "slug": "jane-old"}]


def test_load_voice_redirects_survives_a_missing_or_bad_file(tmp_path):
    assert load_voice_redirects(tmp_path / "none.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2", encoding="utf-8")
    assert load_voice_redirects(bad) == {}
    assert "elizabeth-russell" in load_voice_redirects()


# ── The cleanup script's byline helpers ──────────────────────────────────────

def test_byline_link_is_renamed_and_retargeted_but_text_mentions_are_not():
    html = ('<a href="/voices/elizabeth-russell/" class="cc-author-link cc-article-author">'
            '<strong>Elizabeth Russell</strong></a> <p>Elizabeth Russell said so.</p>'
            '<a href="/voices/bekah-mccallum/" class="cc-author-link">Bekah McCallum</a>')
    out, n = cleanup.rename_page_bylines(html)
    assert n == 2
    assert ('<a href="/voices/elizabeth-black/" class="cc-author-link cc-article-author">'
            '<strong>Elizabeth Black</strong></a>') in out
    assert "<p>Elizabeth Russell said so.</p>" in out
    assert '<a href="/voices/bekah-bernhardt/" class="cc-author-link">Bekah Bernhardt</a>' in out
    assert cleanup.rename_page_bylines(out) == (out, 0)


def test_meta_rows_are_renamed_and_the_one_piece_reattributed():
    url = "https://wng.org/articles/is-the-west-breaking-up-1776133640"
    meta = {"authors": ["Bekah McCallum", "Dan Perkins", "Elizabeth Russell", "Zed Writer"],
            "articles": [
                {"url": "https://wng.org/a", "author": "Elizabeth Russell", "authors": ["Elizabeth Russell"]},
                {"url": "https://wng.org/b", "author": "Bekah McCallum and Zed Writer",
                 "authors": ["Bekah McCallum", "Zed Writer"]},
                {"url": url, "author": "Dan Perkins"},
                {"url": "https://example.com/c", "author": "Dan Perkins", "authors": ["Dan Perkins"]},
            ]}
    changed, urls = cleanup.fix_meta(meta)
    assert changed and urls == {"https://wng.org/a", "https://wng.org/b", url}
    rows = meta["articles"]
    assert (rows[0]["author"], rows[0]["authors"]) == ("Elizabeth Black", ["Elizabeth Black"])
    assert (rows[1]["author"], rows[1]["authors"]) == ("Bekah Bernhardt and Zed Writer",
                                                      ["Bekah Bernhardt", "Zed Writer"])
    assert (rows[2]["author"], rows[2]["authors"]) == ("Lauren Smyth", ["Lauren Smyth"])
    assert rows[3]["author"] == "Dan Perkins"      # only the named URL is reattributed
    assert meta["authors"] == ["Bekah Bernhardt", "Dan Perkins", "Elizabeth Black", "Lauren Smyth", "Zed Writer"]
    assert cleanup.fix_meta(meta) == (False, set())
