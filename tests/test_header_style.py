"""The newspaper flag header (Dec 2026): one style block, three files.

The block between the CC-HEADER-STYLE markers lives in docs/assets/site.css
(every inner page) and is copied by scripts/sync_header_style.py into
frontend/template.html and docs/index.html (the homepage does not load
site.css). These tests keep the copies equal and the header's guarantees
(four plain links, the tagline wording, 44px tap targets, a visible focus
ring, no dashes) in place.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from frontend import site_skin as skin  # noqa: E402
from scripts import sync_header_style as sync  # noqa: E402

BLOCK = sync.source_block()


def test_block_is_identical_in_the_skin_template_and_homepage():
    assert sync.stale_targets() == []
    for path in sync.TARGETS:
        text = path.read_text(encoding="utf-8")
        assert text.count(sync.START) == 1 and text.count(sync.END) == 1, path.name
        assert sync.header_block(text) == BLOCK, path.name


def test_block_sits_in_the_head_style_before_the_a11y_block():
    for path in sync.TARGETS:
        text = path.read_text(encoding="utf-8")
        assert text.index("<style>") < text.index(sync.START) < text.index("/* CC-A11Y:START */") < text.index("</head>")


def test_with_block_inserts_once_and_is_idempotent():
    page = "<head><style>\n.x{}\n  /* CC-A11Y:START */.cc-nav{}/* CC-A11Y:END */\n</style></head>"
    out = sync.with_block(page, BLOCK)
    assert out.count(sync.START) == 1 and out.index(sync.END) < out.index("CC-A11Y:START")
    assert sync.with_block(out, BLOCK) == out
    changed = sync.with_block(out, sync.START + "/* new */" + sync.END)
    assert BLOCK not in changed and changed.replace(sync.START + "/* new */" + sync.END, "") == page.replace(
        "  /* CC-A11Y", "\n  /* CC-A11Y")


def test_block_keeps_tap_targets_focus_ring_and_palette():
    assert "min-height: 44px" in BLOCK
    assert ".cc-header a:focus-visible" in BLOCK and "outline: 2px solid" in BLOCK
    assert "prefers-reduced-motion" in BLOCK
    # Current page is marked by a bar, not by color alone
    current = re.search(r'\.cc-header \.cc-nav > a\.active,[^{]*\{([^}]*)\}', BLOCK).group(1)
    assert "box-shadow: inset 0 -3px 0" in current
    # Stays in the site's palette: no color outside the tokens but the tan separator
    assert set(re.findall(r"#[0-9a-fA-F]{3,6}\b", BLOCK)) <= {"#2C4A2E", "#b9a77c"}
    # Only weights every page's font link already requests
    assert set(re.findall(r"font-weight: (\d+)", BLOCK)) <= {"400", "600"}


def test_block_has_no_dashes_and_is_safe_inside_the_jinja_template():
    assert not re.search("[–—]", BLOCK)
    assert "{{" not in BLOCK and "{%" not in BLOCK and "{#" not in BLOCK


def test_header_markup_is_unchanged_four_links_and_tagline():
    for path in sync.TARGETS:
        html = path.read_text(encoding="utf-8")
        header = re.search(r'<header class="cc-header">.*?</header>', html, re.S).group(0)
        nav = re.search(r'<nav class="cc-nav">.*?</nav>', header, re.S).group(0)
        assert re.findall(r"<a\b[^>]*>([^<]+)</a>", nav) == ["Today", "Topics", "Voices", "About"], path.name
        assert "cc-nav-dropdown" not in nav and "<button" not in nav
        assert f'<p class="cc-tagline">{skin.TAGLINE}</p>' in header
        assert 'class="cc-dateline"' in header
    assert skin.TAGLINE == "Christian debates from every side"
