"""Topic and Voices signup boxes (Dec 13 2026).

frontend/site_skin.py apply_chrome() names the topic in a topic page's signup
copy (as one thing the Daily Digest covers, never as a topic-only email), writes one compact box on every topic page and near the top of the
Voices index (CC-TOP-SIGNUP markers) and keeps the end-of-page block
(CC-INLINE-SIGNUP). Since Dec 18 2026 the compact box follows the top block
only on a hub with the richer top block; on every other hub it sits after the
debate overview (framing paragraphs and key questions), before the debate. Same form, Worker, reCAPTCHA and honeypot as before.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from frontend import site_skin as skin  # noqa: E402
from frontend.topic_redirects import live_topic_dirs  # noqa: E402
from frontend.topics_data import TOPICS  # noqa: E402

DOCS = ROOT / "docs"
DASH_RE = re.compile("[\\u2013\\u2014]|&mdash;|&ndash;|&#821[12];|--(?!>)")
HEADING_RE = re.compile(r'<p class="cc-inline-signup-heading">(.*?)</p>')


def page(canonical: str, body: str) -> str:
    return f"""<!DOCTYPE html><html><head><title>T</title>
<link rel="canonical" href="https://www.christiancurator.com{canonical}" />
</head><body><div class="cc-root">
<header class="cc-header"><div class="cc-top-bar"></div>
<div class="cc-masthead"><p class="cc-tagline">x</p></div>
<nav class="cc-nav"><a href="/">Today</a></nav></header>
<main>{body}
</main>
<footer class="cc-footer"><p>old</p></footer>
</div></body></html>"""


TLDR = '<section class="cc-tldr" id="tldr"><p>Short answer.</p></section>\n'
PLAIN_TOP = ('<!-- CC-TOPIC-TOP:START -->\n<div class="cc-tt"><nav class="cc-tt-jump">jump</nav></div>\n'
             '<!-- CC-TOPIC-TOP:END -->\n')
RICH_TOP = ('<!-- CC-TOPIC-TOP:START -->\n<div class="cc-tt"><nav class="cc-tt-jump">jump</nav>\n'
            '<section class="cc-tt-glance" id="at-a-glance">positions</section>\n'
            '<section class="cc-tt-start" id="start-here">picks</section></div>\n<!-- CC-TOPIC-TOP:END -->\n')
KEY_QUESTIONS = ('<section class="cc-key-questions" id="key-questions">\n<h2>Key Questions</h2>\n'
                 '<ul><li>Last question?</li></ul>\n</section>\n')
DEBATE = '<section class="cc-controversy" id="debate"><h2>The debate.</h2></section>'
# The two shapes the 61 standard hubs use: key questions inside the editorial
# section, or as the next section.
NESTED_OVERVIEW = '<section class="cc-editorial">\n<p>Editorial stays.</p>\n' + KEY_QUESTIONS + '</section>\n'
SIBLING_OVERVIEW = '<section class="cc-editorial">\n<p>Editorial stays.</p>\n</section>\n' + KEY_QUESTIONS
# A rich hub: the box stays right after the top block.
TOPIC_BODY = TLDR + RICH_TOP + NESTED_OVERVIEW + DEBATE
STANDARD_BODY = TLDR + PLAIN_TOP + NESTED_OVERVIEW + DEBATE
VOICES_BODY = ('<h1 class="cc-page-title">Voices</h1>\n'
               '<p class="cc-page-desc">The writers we curate.</p>\n<div class="cc-voice-grid">cards</div>')


# ---------------------------------------------------------------- the copy

@pytest.mark.parametrize("slug,phrase", [
    ("faith-deconstruction", "faith deconstruction"),
    ("prayer", "prayer"),
    ("lords-supper", "the Lord&rsquo;s Supper"),
    ("israel-and-prophecy", "Israel and prophecy"),
    ("artificial-intelligence", "Christianity and AI"),
    ("the-trinity", "the Trinity"),
    ("holy-spirit-spiritual-gifts", "the Holy Spirit and spiritual gifts"),
    ("christian-nationalism", "Christian nationalism"),
    ("progressive-christianity", "progressive Christianity"),
    ("technology", "technology and the Christian life"),
    ("abortion", "abortion and the pro-life movement"),
    ("complementarianism-egalitarianism", "men, women and the church"),
])
def test_heading_names_the_topic_and_keeps_proper_nouns(slug, phrase):
    heading, line = skin.signup_copy(f"topic:{slug}")
    assert heading == f"Get the Daily Digest. The best Christian writing, including on {phrase}."
    assert skin.signup_copy(f"topic-top:{slug}") == (heading, line)
    assert "free email each morning" in line and "Every reader gets the same edition" in line


def test_no_heading_promises_a_topic_only_or_voices_only_email():
    """The email is one edition for every reader: the box leads with the Daily
    Digest and names the topic or the voices as part of it."""
    sources = [f"topic:{t['slug']}" for t in TOPICS] + ["voices-top", "voice:pastors", "voice:kevin-deyoung"]
    for source in sources:
        heading, line = skin.signup_copy(source)
        assert not re.search(r"best writing (on|from|about)\b", heading), heading
        assert "in your inbox" not in heading or heading == skin.VOICE_PAGE_HEADING, heading
        if heading != skin.VOICE_PAGE_HEADING:
            assert heading.startswith("Get the Daily Digest. The best Christian writing, including "), heading
            assert heading.endswith(".") and line == skin.SIGNUP_LINE_SAME, heading
        # the sub line never narrows the email to the page's subject
        assert not re.search(r"\b(on|about) (this|the) (topic|subject)\b|these voices|this writer", line), line


@pytest.mark.parametrize("slug,tail", [
    ("eschatology", "including on the end times."),
    ("the-trinity", "including on the Trinity."),
    ("spiritual-disciplines", "including on the spiritual disciplines."),
    ("atonement", "including on the atonement."),
    ("prayer", "including on prayer."),
])
def test_phrases_that_open_with_the_read_cleanly(slug, tail):
    heading = skin.signup_copy(f"topic:{slug}")[0]
    assert heading.endswith(tail)
    assert "on the the " not in heading and "on on " not in heading


def test_every_topic_has_a_clean_phrase():
    seen = set()
    for t in TOPICS:
        heading, _ = skin.signup_copy("topic:" + t["slug"])
        lead = "Get the Daily Digest. The best Christian writing, including on "
        assert heading.startswith(lead) and heading.endswith("."), t["slug"]
        phrase = heading[len(lead):-1]
        assert not re.search(r"\bthe the\b|\bon on\b", heading), t["slug"]
        assert phrase and "&amp;" not in phrase and " & " not in phrase, t["slug"]
        assert phrase[0].islower() or phrase.split()[0].rstrip(",") in skin.PROPER_WORDS \
            or phrase.split()[0] == "Christianity", (t["slug"], phrase)
        assert not DASH_RE.search(heading) and "#" not in heading, t["slug"]
        assert not re.search(r"\d", heading), t["slug"]  # no counts of any kind
        assert heading not in seen, heading
        seen.add(heading)
    assert set(skin.TOPIC_PHRASES) <= {t["slug"] for t in TOPICS}


def test_voices_copy_and_other_pages():
    assert skin.signup_copy("voices-top")[0] == \
        "Get the Daily Digest. The best Christian writing, including from these voices."
    assert skin.signup_copy("voice:pastors")[0] == skin.VOICES_HEADING
    # A writer's own page does not name the writer: the email is the same for everyone.
    assert skin.signup_copy("voice:kevin-deyoung")[0] == skin.VOICE_PAGE_HEADING
    assert skin.signup_copy("edition:2026-12-12") == (skin.SIGNUP_HEADING, skin.SIGNUP_LINE)
    # A topic slug topics_data.py does not know falls back to the plain heading.
    assert skin.signup_copy("topic:not-a-topic")[0] == skin.SIGNUP_HEADING
    for text in (skin.VOICES_HEADING, skin.VOICE_PAGE_HEADING, skin.TOPIC_HEADING, skin.SIGNUP_LINE_FREE,
                 skin.SIGNUP_LINE_SAME, skin.TOP_SIGNUP_CSS):
        assert not DASH_RE.search(text)


def test_hub_slugs_match_the_hub_builder():
    import build_voice_hubs
    assert skin.VOICE_HUB_SLUGS == {c["slug"] for c in build_voice_hubs.CATEGORIES}


# ---------------------------------------------------------------- placement

def test_topic_page_gets_one_top_box_and_one_end_block():
    out = skin.apply_chrome(page("/topics/faith-deconstruction/", TOPIC_BODY))
    assert out.count(skin.TOP_SIGNUP_START) == 1 and out.count(skin.TOP_SIGNUP_END) == 1
    assert out.count(skin.SIGNUP_START) == 1 and out.count(skin.SIGNUP_END) == 1
    # top box on a rich hub: right after the top block, before the editorial
    assert out.index(skin.TOPIC_TOP_END) < out.index(skin.TOP_SIGNUP_START) < out.index("Editorial stays.")
    assert skin.TOPIC_TOP_END + "\n" + skin.TOP_SIGNUP_START in out
    # end block: after the copy, last thing in <main>
    assert out.index("Editorial stays.") < out.index(skin.SIGNUP_START) < out.index("</main>")
    assert HEADING_RE.findall(out) == [
        "Get the Daily Digest. The best Christian writing, including on faith deconstruction."] * 2
    top = out[out.index(skin.TOP_SIGNUP_START):out.index(skin.TOP_SIGNUP_END)]
    assert 'name="source" value="topic-top:faith-deconstruction"' in top
    assert 'name="source" value="topic:faith-deconstruction"' in out
    assert 'type="email" name="email" id="cc-top-signup-email"' in top and 'name="honeypot"' in top
    assert 'class="cc-inline-signup-form"' in top and "Protected by reCAPTCHA" in top
    # two forms, two different ids, one script tag (a second tag would wire each form twice)
    assert out.count('<form class="cc-inline-signup-form"') == 2
    assert out.count('id="cc-top-signup-email"') == 1 and out.count('id="cc-inline-signup-email"') == 1
    assert out.count("/assets/signup.js?v=") == 1 and "signup.js" not in top


@pytest.mark.parametrize("overview", [NESTED_OVERVIEW, SIBLING_OVERVIEW])
def test_standard_hub_box_sits_after_the_debate_overview(overview):
    out = skin.apply_chrome(page("/topics/prayer/", TLDR + PLAIN_TOP + overview + DEBATE))
    assert out.count(skin.TOP_SIGNUP_START) == 1 and out.count(skin.SIGNUP_START) == 1
    assert skin.TOPIC_TOP_END + "\n" + skin.TOP_SIGNUP_START not in out
    box = out.index(skin.TOP_SIGNUP_START)
    assert out.index("Editorial stays.") < out.index("Last question?") < box < out.index('id="debate"')
    # the box is outside every section: right after the overview's last </section>
    before = out[out.index('<section class="cc-editorial">'):box]
    assert before.endswith("</section>\n")
    assert before.count("<section") == before.count("</section>")
    assert out[out.index(skin.TOP_SIGNUP_END):].startswith(skin.TOP_SIGNUP_END + "\n" + DEBATE)
    top = out[box:out.index(skin.TOP_SIGNUP_END)]
    assert 'name="source" value="topic-top:prayer"' in top  # GA4 source unchanged by the move
    assert skin.apply_chrome(out) == out
    # everything outside the two signup blocks is what the page had
    stripped = skin._SIGNUP_RE.sub("", skin._TOP_SIGNUP_RE.sub("", out))
    assert overview + DEBATE in stripped


def test_standard_hub_moves_an_old_box_down():
    """A page written before Dec 18 2026 (box after the top block) is moved."""
    old = TLDR + PLAIN_TOP + skin.top_signup_html("topic-top:prayer") + NESTED_OVERVIEW + DEBATE
    out = skin.apply_chrome(page("/topics/prayer/", old))
    assert out == skin.apply_chrome(page("/topics/prayer/", TLDR + PLAIN_TOP + NESTED_OVERVIEW + DEBATE))
    assert out.count(skin.TOP_SIGNUP_START) == 1


@pytest.mark.parametrize("body", [
    TLDR + PLAIN_TOP + "<p>No editorial section.</p>" + DEBATE,                      # no overview
    TLDR + PLAIN_TOP + '<section class="cc-editorial"><p>Never closed.</p>' + DEBATE.replace("</section>", ""),
    TLDR + PLAIN_TOP + DEBATE + "\n" + NESTED_OVERVIEW,                              # debate before the overview
    TLDR + PLAIN_TOP + NESTED_OVERVIEW + NESTED_OVERVIEW + DEBATE,                   # two editorial sections
    NESTED_OVERVIEW + TLDR + PLAIN_TOP + DEBATE,                                     # overview above the top block
])
def test_standard_hub_without_the_expected_sections_keeps_the_box_after_the_top_block(body):
    out = skin.apply_chrome(page("/topics/prayer/", body))
    assert out.count(skin.TOP_SIGNUP_START) == 1
    assert skin.TOPIC_TOP_END + "\n" + skin.TOP_SIGNUP_START in out
    assert skin.apply_chrome(out) == out


def test_rich_top_is_read_from_the_block_not_the_page():
    assert skin.has_rich_top(RICH_TOP) and not skin.has_rich_top(PLAIN_TOP)
    # a cc-tt-glance class outside the top block does not count
    assert not skin.has_rich_top(PLAIN_TOP + '<section class="cc-tt-glance">x</section>')
    assert not skin.has_rich_top("<p>No top block.</p>")


def test_idempotent_on_reapply():
    for canonical, body in (("/topics/prayer/", TOPIC_BODY), ("/topics/prayer/", STANDARD_BODY),
                            ("/voices/", VOICES_BODY),
                            ("/voices/pastors/", "<p>Hub.</p>"), ("/voices/kevin-deyoung/", "<p>Bio.</p>")):
        once = skin.apply_chrome(page(canonical, body))
        assert skin.apply_chrome(once) == once, canonical
        assert skin.apply_chrome(skin.apply_chrome(once)) == once, canonical


def test_voices_index_gets_one_box_after_the_intro():
    out = skin.apply_chrome(page("/voices/", VOICES_BODY))
    assert out.count(skin.TOP_SIGNUP_START) == 1 and skin.SIGNUP_START not in out
    assert out.index("The writers we curate.") < out.index(skin.TOP_SIGNUP_START) < out.index("cc-voice-grid")
    assert HEADING_RE.findall(out) == [skin.VOICES_HEADING]
    assert 'name="source" value="voices-top"' in out
    assert out.count('<form class="cc-inline-signup-form"') == 1
    assert out.count("/assets/signup.js?v=") == 1  # the only box on the page carries the script


def test_voice_pages_keep_one_end_block_and_no_top_box():
    for slug, heading in (("pastors", skin.VOICES_HEADING), ("kevin-deyoung", skin.VOICE_PAGE_HEADING)):
        out = skin.apply_chrome(page(f"/voices/{slug}/", "<p>Body.</p>"))
        assert skin.TOP_SIGNUP_START not in out and out.count(skin.SIGNUP_START) == 1
        assert HEADING_RE.findall(out) == [heading]
        assert out.count('<form class="cc-inline-signup-form"') == 1


def test_pages_without_an_anchor_or_off_the_list_get_no_top_box():
    assert skin.TOP_SIGNUP_START not in skin.apply_chrome(page("/topics/prayer/", "<p>No top block.</p>"))
    assert skin.TOP_SIGNUP_START not in skin.apply_chrome(page("/voices/", "<p>No intro line.</p>"))
    for canonical in ("/archive/2026-12-12/", "/archive/", "/topics/", "/about/", "/digest/", "/"):
        assert skin.TOP_SIGNUP_START not in skin.apply_chrome(page(canonical, TOPIC_BODY + VOICES_BODY)), canonical


def test_same_endpoint_and_fields_as_the_homepage_form():
    js = skin.SIGNUP_JS_PATH.read_text(encoding="utf-8")
    assert js.count("https://orange-bird-0b93.tdaly678.workers.dev/") == 1
    assert "form.cc-inline-signup-form" in js and "honeypot: form.honeypot.value" in js
    # The Worker reads these four fields; "source" is optional and is stored on the
    # Brevo contact as SIGNUP_SOURCE (Dec 18 2026; it was ignored before).
    worker = (ROOT / "worker" / "subscribe.js").read_text(encoding="utf-8")
    assert re.findall(r"body\.(\w+)", worker) == ["email", "token", "honeypot", "source"]


# ---------------------------------------------------------------- committed pages

def test_every_committed_topic_page_has_one_of_each_box_naming_the_topic():
    dirs = live_topic_dirs(DOCS / "topics")
    assert len(dirs) == 70
    for d in dirs:
        html = (d / "index.html").read_text(encoding="utf-8")
        slug = d.name
        heading = skin.signup_copy(f"topic:{slug}")[0]
        assert html.count(skin.TOP_SIGNUP_START) == 1, slug
        assert html.count(skin.SIGNUP_START) == 1, slug
        assert HEADING_RE.findall(html) == [heading, heading], slug
        assert html.count('<form class="cc-inline-signup-form"') == 2, slug
        assert f'value="topic-top:{slug}"' in html and f'value="topic:{slug}"' in html, slug
        assert html.count("/assets/signup.js?v=") == 1, slug
        # the old compact line in the top block is gone, so no two forms sit in a row
        assert "cc-tt-signup" not in html, slug
        assert html.index(skin.TOPIC_TOP_END) < html.index(skin.TOP_SIGNUP_START), slug
        box = html.index(skin.TOP_SIGNUP_START)
        if (ROOT / "data" / "topic_top" / f"{slug}.json").exists():
            # the richer top block: the box follows it directly
            assert skin.has_rich_top(html), slug
            assert skin.TOPIC_TOP_END + "\n" + skin.TOP_SIGNUP_START in html, slug
        else:
            # a standard hub: after the framing paragraphs and key questions, before the debate
            assert not skin.has_rich_top(html), slug
            assert html.index('<section class="cc-editorial">') < html.index('id="key-questions"') < box, slug
            assert box < re.search(r'<[a-z0-9]+[^>]*\bid="debate"', html).start(), slug
            assert html[:box].endswith("</section>\n"), slug


def test_committed_voices_pages():
    index = (DOCS / "voices" / "index.html").read_text(encoding="utf-8")
    assert index.count(skin.TOP_SIGNUP_START) == 1 and skin.SIGNUP_START not in index
    assert HEADING_RE.findall(index) == [skin.VOICES_HEADING]
    for rel, heading in (("voices/pastors/index.html", skin.VOICES_HEADING),
                         ("voices/kevin-deyoung/index.html", skin.VOICE_PAGE_HEADING)):
        html = (DOCS / rel).read_text(encoding="utf-8")
        assert HEADING_RE.findall(html) == [heading], rel
        assert skin.TOP_SIGNUP_START not in html, rel
    edition = (DOCS / "archive" / "2026-12-12" / "index.html").read_text(encoding="utf-8")
    assert HEADING_RE.findall(edition) == [skin.SIGNUP_HEADING]
