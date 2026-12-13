"""Answer box and FAQ on the faith-deconstruction and biblical-literacy hubs (Dec 13 2026).

Both pages were hand-built; they are now written by scripts/build_topic_reference.py
from data/topic_reference/<slug>.json. These tests read the committed pages.
"""

import html as html_mod
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_topic_reference as btr  # noqa: E402

SLUGS = ["faith-deconstruction", "biblical-literacy"]
LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.DOTALL)
SECTION_RE = re.compile(r'<section class="cc-faq" id="faq">(.*?)</section>', re.DOTALL)
ITEM_RE = re.compile(r'<h3 class="cc-faq-q">(.*?)</h3>\s*<p class="cc-faq-a">(.*?)</p>', re.DOTALL)
DEF_RE = re.compile(re.escape(btr.DEF_START) + r"(.*?)" + re.escape(btr.DEF_END), re.DOTALL)
DASH_RE = re.compile("[–—]")


def page(slug):
    return (REPO_ROOT / "docs" / "topics" / slug / "index.html").read_text(encoding="utf-8")


def data(slug):
    return json.loads((REPO_ROOT / "data" / "topic_reference" / f"{slug}.json").read_text(encoding="utf-8"))


def visible(fragment):
    """The text a reader sees, without footnote markers."""
    text = re.sub(r"<sup\b.*?</sup>", "", fragment, flags=re.DOTALL)
    return " ".join(html_mod.unescape(re.sub(r"<[^>]+>", "", text)).split())


def faq_schemas(html):
    docs = [json.loads(body.replace("/* AEO-FAQPAGE-SCHEMA */", "")) for body in LD_RE.findall(html)]
    return [d for d in docs if isinstance(d, dict) and d.get("@type") == "FAQPage"]


@pytest.mark.parametrize("slug", SLUGS)
def test_every_json_ld_block_parses_and_there_is_one_faqpage(slug):
    html = page(slug)
    assert len(faq_schemas(html)) == 1          # json.loads raises on a broken block
    assert html.count('data-cc-marker="AEO-FAQPAGE-SCHEMA"') == 1
    assert html.count('<section class="cc-faq"') == 1


@pytest.mark.parametrize("slug", SLUGS)
def test_schema_text_matches_the_visible_faq(slug):
    html = page(slug)
    sections = SECTION_RE.findall(html)
    assert len(sections) == 1
    shown = [(visible(q), visible(a)) for q, a in ITEM_RE.findall(sections[0])]
    marked = [(e["name"], e["acceptedAnswer"]["text"]) for e in faq_schemas(html)[0]["mainEntity"]]
    assert len(shown) >= 3
    assert marked == shown


@pytest.mark.parametrize("slug", SLUGS)
def test_one_answer_box_before_the_tldr_linking_curated_pieces(slug):
    html = page(slug)
    assert html.count('<section class="cc-definition"') == 1
    blocks = DEF_RE.findall(html)
    assert len(blocks) == 1
    assert html.index(btr.DEF_START) < html.index('<section class="cc-tldr"')
    answer = visible(re.search(r"<p>(.*?)</p>", blocks[0], re.DOTALL).group(1))
    assert 2 <= len(re.findall(r"[.?](?:\s|$)", answer.replace("Jay Y. Kim", "Jay Kim"))) <= 4
    # Every outside link in the answer is a piece already in the page's curated list.
    curated = html[html.index('id="reading"'):]
    links = [h for h in re.findall(r'href="(https://[^"]+)"', blocks[0])]
    assert 1 <= len(links) <= 2
    for href in links:
        assert f'href="{href}"' in curated


@pytest.mark.parametrize("slug", SLUGS)
def test_no_dashes_in_answer_box_faq_or_schema(slug):
    html = page(slug)
    for chunk in (DEF_RE.findall(html)[0], SECTION_RE.findall(html)[0],
                  json.dumps(faq_schemas(html)[0], ensure_ascii=False),
                  json.dumps(data(slug), ensure_ascii=False)):
        assert not DASH_RE.search(chunk)


@pytest.mark.parametrize("slug", SLUGS)
def test_page_is_what_the_builder_writes(slug):
    html = page(slug)
    d = data(slug)
    assert btr.validate(d, slug, html, btr.load_flagged(slug)) == []
    assert btr.build_page(html, d) == html


def test_faq_marker_wraps_only_the_faq():
    html = page("biblical-literacy")
    block = html[html.index(btr.FAQ_START):html.index(btr.FAQ_END)]
    assert block.startswith(btr.FAQ_START + '\n<section class="cc-faq"')
    assert "CC-RECENT-ARTICLES" not in block


def test_adopting_a_hand_built_page_keeps_everything_else():
    hand = ('<main><div class="hero"></div><section class="cc-definition" id="definition">\n<h2>Q?</h2>\n<p>old</p>\n'
            '</section><section class="cc-tldr" id="tldr"><p>t</p></section>\n<!-- CC-FAQ:START -->\n\n'
            '<!-- CC-RECENT-ARTICLES:START --><section class="cc-recent" id="recent">r</section>'
            '<!-- CC-RECENT-ARTICLES:END -->\n<section class="cc-faq" id="faq"><p>old faq</p></section>\n'
            "<!-- CC-FAQ:END -->\n</main>")
    out = btr.adopt_hand_built(hand)
    assert out.count(btr.DEF_START) == 1 and out.count(btr.FAQ_START) == 1
    assert out.index("CC-RECENT-ARTICLES:END") < out.index(btr.FAQ_START)
    assert btr.FAQ_START + '\n<section class="cc-faq"' in out
    strip = lambda s: re.sub(r"\s+", "", s.replace(btr.DEF_START, "").replace(btr.DEF_END, "")
                             .replace(btr.FAQ_START, ""))
    assert strip(out) == strip(hand)
    assert btr.adopt_hand_built(out) == out


def test_footnote_marker_stays_on_the_page_and_out_of_the_schema():
    html = page("faith-deconstruction")
    assert 'id="fnref-1"' in SECTION_RE.findall(html)[0]
    assert 'id="fn-4"' in html                       # the notes list survived the move to data
    assert "[1]" not in json.dumps(faq_schemas(html)[0])
