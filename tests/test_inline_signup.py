"""Inline Daily Digest signup on edition, voice and topic pages (Dec 12 2026).

frontend/site_skin.py apply_chrome() writes one block at the end of <main>
(CC-INLINE-SIGNUP markers); docs/assets/signup.js wires it to the same Worker,
reCAPTCHA key and fields as the homepage form and the topic top block.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from frontend import site_skin as skin  # noqa: E402

DOCS = ROOT / "docs"
WORKER = "https://orange-bird-0b93.tdaly678.workers.dev/"
SITE_KEY = "6LfNEL4sAAAAAMOuBd1AqaSaL6GLd9WnkOXSjkMV"
DASH_RE = re.compile("[\\u2013\\u2014]|&mdash;|&ndash;|&#821[12];")


def page(canonical: str, body_class: str = "") -> str:
    cls = f' class="{body_class}"' if body_class else ""
    return f"""<!DOCTYPE html><html><head><title>T</title>
<link rel="canonical" href="{canonical}" />
</head><body{cls}><div class="cc-root">
<header class="cc-header"><div class="cc-top-bar"></div>
<div class="cc-masthead"><p class="cc-tagline">x</p></div>
<nav class="cc-nav"><a href="/">Today</a></nav></header>
<main><p>Body copy stays.</p>
</main>
<footer class="cc-footer"><p>old</p></footer>
</div></body></html>"""


@pytest.mark.parametrize("path,source", [
    ("/archive/2026-12-12/", "edition:2026-12-12"),
    ("/voices/kevin-deyoung/", "voice:kevin-deyoung"),
    ("/topics/eschatology/", "topic:eschatology"),
])
def test_block_ends_main_on_edition_voice_and_topic_pages(path, source):
    out = skin.apply_chrome(page("https://www.christiancurator.com" + path))
    assert out.count(skin.SIGNUP_START) == 1 and out.count(skin.SIGNUP_END) == 1
    assert out.index("Body copy stays.") < out.index(skin.SIGNUP_START)
    assert out.index(skin.SIGNUP_END) < out.index("</main>") < out.index('<footer class="cc-footer">')
    block = out[out.index(skin.SIGNUP_START):out.index(skin.SIGNUP_END)]
    assert f'name="source" value="{source}"' in block
    assert 'type="email" name="email"' in block and 'name="honeypot"' in block
    assert '<label class="cc-inline-signup-label" for="cc-inline-signup-email">' in block
    assert out.count('id="cc-inline-signup-email"') == 1
    assert f"/assets/signup.js?v={skin.signup_version()}" in block
    assert "Protected by reCAPTCHA" in block
    assert skin.apply_chrome(out) == out


@pytest.mark.parametrize("path", ["/archive/", "/voices/", "/about/", "/digest/", "/"])
def test_other_pages_get_no_block(path):
    out = skin.apply_chrome(page("https://www.christiancurator.com" + path))
    assert skin.SIGNUP_START not in out


def test_topics_index_ends_with_the_block():
    """Dec 18 2026: the /topics/ index is the one index page with the block."""
    out = skin.apply_chrome(page("https://www.christiancurator.com/topics/"))
    assert out.count(skin.SIGNUP_START) == 1 and skin.TOP_SIGNUP_START not in out
    block = out[out.index(skin.SIGNUP_START):out.index(skin.SIGNUP_END)]
    assert 'name="source" value="topics-index"' in block
    assert f'<p class="cc-inline-signup-heading">{skin.SIGNUP_HEADING}</p>' in block
    assert out.index(skin.SIGNUP_END) < out.index("</main>")
    assert out.count("/assets/signup.js?v=") == 1
    assert skin.apply_chrome(out) == out


def test_homepage_and_stubs_are_left_alone():
    home = page("https://www.christiancurator.com/topics/prayer/", body_class="cc-home")
    assert skin.apply_chrome(home) == home
    stub = '<html><head><link rel="canonical" href="https://www.christiancurator.com/voices/x/"></head><body></body></html>'
    assert skin.apply_chrome(stub) == stub


def test_canonical_is_read_in_either_attribute_order():
    html = '<link href="https://www.christiancurator.com/topics/fasting/" rel="canonical"/>'
    assert skin.signup_source(html) == "topic:fasting"
    assert skin.signup_source('<link rel="canonical" href="https://www.christiancurator.com/404.html" />') == ""


def test_signup_script_posts_to_the_same_worker_with_the_same_fields():
    js = skin.SIGNUP_JS_PATH.read_text(encoding="utf-8")
    home = (ROOT / "frontend" / "template.html").read_text(encoding="utf-8")
    topic = (DOCS / "assets" / "topic.js").read_text(encoding="utf-8")
    for src in (js, home, topic):
        assert src.count(WORKER) == 1 and SITE_KEY in src
        assert "action: 'subscribe'" in src
        assert re.search(r"JSON\.stringify\(\{ email: email, token: token, honeypot: ", src)
    # reCAPTCHA is loaded on first focus or on submit, never at startup.
    assert "form.addEventListener('focusin', loadCaptcha);" in js
    assert "form.cc-inline-signup-form" in js and "cc-tt-signup-form" not in js


def test_committed_pages_carry_the_block_once_and_no_dashes():
    for rel, source in (("archive/2026-12-03/index.html", "edition:2026-12-03"),
                        ("archive/2026-03-21/index.html", "edition:2026-03-21"),
                        ("voices/kevin-deyoung/index.html", "voice:kevin-deyoung"),
                        ("voices/pastors/index.html", "voice:pastors"),
                        ("topics/eschatology/index.html", "topic:eschatology"),
                        ("topics/religious-liberty/index.html", "topic:religious-liberty")):
        html = (DOCS / rel).read_text(encoding="utf-8")
        assert html.count(skin.SIGNUP_START) == 1, rel
        assert html.count('id="cc-inline-signup-email"') == 1, rel
        assert f'name="source" value="{source}"' in html, rel
        assert html.index(skin.SIGNUP_END) < html.index("</main>"), rel
    index = (DOCS / "topics" / "index.html").read_text(encoding="utf-8")
    assert index.count(skin.SIGNUP_START) == 1 and 'name="source" value="topics-index"' in index
    assert index.index(skin.SIGNUP_END) < index.index("</main>")
    for rel in ("archive/index.html", "voices/index.html", "about/index.html",
                "digest/index.html", "404.html", "index.html"):
        assert skin.SIGNUP_START not in (DOCS / rel).read_text(encoding="utf-8"), rel
    assert not DASH_RE.search(skin.inline_signup_html("topic:x"))
    assert not DASH_RE.search(skin.SIGNUP_JS_PATH.read_text(encoding="utf-8"))
