"""Hand-picked related links on topic hubs: the ``pinned`` pairs and the
``voices_line`` list in data/topic_related.json (frontend/hub_links.py,
scripts/add_related_topics.py)."""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

import add_related_topics as art  # noqa: E402
from frontend import hub_links  # noqa: E402
from frontend.topic_redirects import retired_topic_slugs  # noqa: E402
from frontend.topics_data import TOPICS_BY_SLUG  # noqa: E402

TOPICS_DIR = REPO_ROOT / "docs" / "topics"
BIG_HUBS = [
    "faith-deconstruction", "biblical-literacy", "complementarianism-egalitarianism",
    "artificial-intelligence", "eschatology", "israel-and-prophecy", "predestination-free-will",
]
# The pairs the search pass asked for: page -> hubs its block must link.
KEPT_PAIRS = {
    "complementarianism-egalitarianism": ["discipleship"],
    "artificial-intelligence": ["discipleship", "prayer"],
    "predestination-free-will": ["prayer"],
    "heaven-hell-eternity": ["eschatology"],
}

PAGE = f"""<html><head><style>.cc-related-topics {{ margin: 0; }}</style></head><body>
<section class="cc-synthesis"><p>Synthesis.</p></section>
{art.MARKER_START}
<nav aria-label="Related topics" class="cc-related-topics">
<div class="cc-related-topics-label">Related Deep-Dive Topics</div>
<div class="cc-related-topics-list">
<a class="cc-related-topic-link" href="/topics/technology/">Technology</a>
</div>
</nav>
{art.MARKER_END}
<p>After.</p></body></html>"""


def block(html: str) -> str:
    return re.search(re.escape(art.MARKER_START) + ".*?" + re.escape(art.MARKER_END), html, re.S).group(0)


def hrefs(html: str) -> list[str]:
    return re.findall(r'href="(/[^"]+)"', block(html))


# ---------------------------------------------------------------- pinned pairs

NEIGHBOURS = {
    "a": ["b", "c", "d", "e", "f", "g", "h"],
    "b": ["a"], "c": ["a"], "d": ["a"], "e": ["a"], "f": ["a"], "g": ["a"], "h": ["a"], "z": ["b"],
}


def test_a_pinned_hub_takes_a_place_right_after_the_core_neighbours():
    slugs = sorted(NEIGHBOURS)
    plain = hub_links.related_map(slugs, priority={"e", "f", "g"}, neighbours=NEIGHBOURS)["a"]
    assert "h" not in plain  # the fill prefers the hubs that need links
    pinned = hub_links.related_map(slugs, priority={"e", "f", "g"}, neighbours=NEIGHBOURS, pinned={"a": ["h"]})["a"]
    assert pinned[:3] == ["b", "c", "d"] and "h" in pinned
    assert len(pinned) == hub_links.RELATED_COUNT


def test_a_pin_outside_the_neighbour_list_is_still_linked():
    slugs = sorted(NEIGHBOURS)
    picks = hub_links.related_map(slugs, priority=set(), neighbours=NEIGHBOURS, pinned={"a": ["z"]})["a"]
    assert "z" in picks and len(picks) == hub_links.RELATED_COUNT


def test_a_pin_never_links_the_page_itself_or_a_hub_that_is_not_live():
    slugs = sorted(NEIGHBOURS)
    plain = hub_links.related_map(slugs, priority=set(), neighbours=NEIGHBOURS)
    pinned = hub_links.related_map(slugs, priority=set(), neighbours=NEIGHBOURS,
                                   pinned={"a": ["a", "no-such-topic", "ai-and-the-church"]})
    assert pinned == plain


def test_pinned_map_is_deterministic():
    assert hub_links.related_map() == hub_links.related_map()


# ---------------------------------------------------------------- the /voices/ line

def test_voices_line_is_written_only_when_asked():
    with_line = art.render_page(PAGE, ["technology", "prayer"], True)
    assert hrefs(with_line) == ["/topics/technology/", "/topics/prayer/", "/voices/"]
    assert "<p>Synthesis.</p>" in with_line and "<p>After.</p>" in with_line
    assert 'href="/voices/"' not in art.render_page(with_line, ["technology", "prayer"], False)


def test_render_is_idempotent_and_keeps_the_line_when_not_told():
    out = art.render_page(PAGE, ["technology", "prayer"], True)
    assert art.render_page(out, ["technology", "prayer"], True) == out
    assert art.render_page(out, ["technology", "prayer"]) == out  # None: keep what the page has
    assert out.count(art.MARKER_START) == 1 and out.count("cc-related-voices") == 1


def test_voices_line_copy_is_plain():
    assert not re.search("[\u2013\u2014#]", re.sub(r'style="[^"]*"', "", art.VOICES_LINE))
    assert not re.search(r"\d", re.sub(r"<[^>]+>", "", art.VOICES_LINE))  # no counts


# ---------------------------------------------------------------- data file and committed pages

def test_data_file_pins_only_live_topics_and_says_why():
    data = json.loads(hub_links.RELATED_PATH.read_text(encoding="utf-8"))
    retired = retired_topic_slugs()
    assert not (REPO_ROOT / "data" / "topic_related" / "extras.json").exists()  # one data file, not two
    for slug, entry in data["pinned"].items():
        for s in [slug] + entry["topics"]:
            assert s in TOPICS_BY_SLUG and s not in retired, s
            assert (TOPICS_DIR / s / "index.html").exists(), s
        assert slug not in entry["topics"]
        assert len(entry["topics"]) <= hub_links.RELATED_COUNT - hub_links.CORE_COUNT, slug
        assert entry.get("why"), f"{slug}: say why the pages relate"
        assert not re.search("[\u2013\u2014]", entry["why"])
    assert hub_links.load_pinned() == {s: e["topics"] for s, e in data["pinned"].items()}
    for slug, topics in KEPT_PAIRS.items():
        assert set(topics) <= set(data["pinned"][slug]["topics"]), slug
    assert sorted(data["voices_line"]) == sorted(BIG_HUBS)
    assert hub_links.voices_line_slugs() == set(BIG_HUBS)


def test_the_kept_pairs_are_on_the_committed_pages():
    related = hub_links.related_map()
    for slug, topics in KEPT_PAIRS.items():
        html = (TOPICS_DIR / slug / "index.html").read_text(encoding="utf-8")
        linked = art.current_links(html)
        assert set(topics) <= set(linked), slug
        assert linked == related[slug] and slug not in linked


def test_only_the_big_hubs_link_the_voices_index_from_the_block():
    for path in sorted(TOPICS_DIR.glob("*/index.html")):
        slug = path.parent.name
        html = path.read_text(encoding="utf-8")
        if art.MARKER_START not in html:
            continue  # a retired slug's redirect stub
        assert block(html).count('href="/voices/"') == (1 if slug in BIG_HUBS else 0), slug


def test_target_hubs_are_reached_from_a_related_block():
    related = hub_links.related_map()
    inbound = hub_links.inbound_counts(related)
    for target in ("discipleship", "prayer", "eschatology", "atonement"):
        assert inbound[target] >= 3, target


def test_a_plain_run_of_the_script_keeps_the_pins_and_the_voices_line(capsys):
    assert art.main(["--check"]) == 0
    assert "Stale: 0 of 70" in capsys.readouterr().out
