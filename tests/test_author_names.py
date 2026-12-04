"""A name suffix stays with its name (Tom, Dec 3 2026).

"R. Albert Mohler, Jr." was rendered as Mohler plus a second author "Jr" on
the homepage, digest and archive lists, and listed that way in archive
meta.json. Covers the shared splitter, every renderer that uses it, the
repair script, and the committed pages.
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
from curator.author_names import base_name, split_authors, voice_slug  # noqa: E402
import importlib  # noqa: E402
sec = importlib.import_module("frontend.archive_sections")
from scripts import fix_split_suffix_bylines as fix  # noqa: E402

DOCS = ROOT / "docs"
VOICES = {"r. albert mohler": "r-albert-mohler", "jemar tisby": "jemar-tisby", "mary mohler": "mary-mohler"}


@pytest.mark.parametrize("raw", [
    "R. Albert Mohler, Jr", "R. Albert Mohler, Jr.", "R. Albert Mohler Jr",
    "R. Albert Mohler Jr.", "R. Albert Mohler, JR.", "R. Albert Mohler,Jr.",
])
def test_mohler_is_one_writer_in_every_suffix_form(raw):
    assert split_authors(raw) == ["R. Albert Mohler Jr."]


def test_other_suffixes_and_real_coauthors():
    assert split_authors("John Smith, Sr.") == ["John Smith Sr."]
    assert split_authors("Henry Jones, III") == ["Henry Jones III"]
    assert split_authors("Jemar Tisby, PhD") == ["Jemar Tisby, PhD"]
    assert split_authors("John Seel, Ph.D.") == ["John Seel, Ph.D."]
    assert split_authors("R. Albert Mohler, Jr., and Mary Mohler") == ["R. Albert Mohler Jr.", "Mary Mohler"]
    assert split_authors("Kenneth Berding, Keith R. Krell and Ann Lee") == [
        "Kenneth Berding", "Keith R. Krell", "Ann Lee"]
    assert split_authors("A One & B Two") == ["A One & B Two"]
    assert split_authors("A One & B Two, Jr.", ampersand=True) == ["A One", "B Two Jr."]
    assert split_authors("") == [] and split_authors(None) == []
    # No name before it: nothing to join to.
    assert split_authors("Jr") == ["Jr"]


def test_base_name_and_voice_lookup():
    assert base_name("R. Albert Mohler Jr.") == "R. Albert Mohler"
    assert base_name("Jemar Tisby, PhD") == "Jemar Tisby"
    assert base_name("Mary Mohler") == "Mary Mohler"
    assert voice_slug("R. Albert Mohler Jr.", VOICES) == "r-albert-mohler"
    assert voice_slug("Nobody Known Jr.", VOICES) == "" and voice_slug("X", None) == ""


def test_template_filter_links_the_whole_name():
    fmt = frontend.format_author_links   # the filter the homepage, digest and archive templates use
    out = fmt("R. Albert Mohler, Jr.", VOICES)
    assert out == ('<a href="/voices/r-albert-mohler/" class="cc-author-link">'
                   '<strong>R. Albert Mohler Jr.</strong></a>')
    assert "<strong>Jr" not in out
    assert fmt("Jemar Tisby, PhD", VOICES, "cc-author-link cc-lead-author").count("<strong>") == 1


def test_archive_sections_and_meta_keep_one_name():
    assert sec._author_links("R. Albert Mohler, Jr.", VOICES).count("<strong>") == 1
    assert "/voices/r-albert-mohler/" in sec._author_links("R. Albert Mohler, Jr.", VOICES)
    assert frontend._split_author_names("R. Albert Mohler, Jr.") == ["R. Albert Mohler Jr."]


def test_script_splitters_agree():
    import reattribute_bylines
    import retire_posting_accounts
    assert reattribute_bylines.split_names("R. Albert Mohler, Jr.") == ["R. Albert Mohler Jr."]
    assert retire_posting_accounts.split_names("R. Albert Mohler, Jr.") == ["R. Albert Mohler Jr."]
    assert "/voices/r-albert-mohler/" in reattribute_bylines.byline_html(
        "R. Albert Mohler, Jr.", VOICES, "article")


def test_repair_joins_the_split_and_is_idempotent():
    page = ('<a href="/voices/r-albert-mohler/" class="cc-author-link"><strong>R. Albert Mohler</strong></a>, '
            '<span class="cc-author-link"><strong>Jr</strong></span>, Albert Mohler '
            '<span class="cc-author-link cc-lead-author"><strong>Jemar Tisby</strong></span>, '
            '<span class="cc-author-link cc-lead-author"><strong>PhD</strong></span> '
            '<span class="cc-author-link"><strong>Ann Lee</strong></span>, '
            '<span class="cc-author-link"><strong>Bo Li</strong></span>')
    out, fixed = fix.fix_html(page)
    assert fixed == ["R. Albert Mohler Jr.", "Jemar Tisby, PhD"]
    assert ('<a href="/voices/r-albert-mohler/" class="cc-author-link">'
            '<strong>R. Albert Mohler Jr.</strong></a>, Albert Mohler') in out
    assert "<strong>Jr</strong>" not in out and "<strong>PhD</strong>" not in out
    assert "<strong>Ann Lee</strong></span>, <span" in out      # real co-authors stay two
    assert fix.fix_html(out) == (out, [])

    meta = {"authors": ["Ann Lee", "Jr", "R. Albert Mohler"], "articles": [
        {"author": "R. Albert Mohler, Jr.", "authors": ["R. Albert Mohler", "Jr"]},
        {"author": "Ann Lee", "authors": ["Ann Lee"]}]}
    assert fix.fix_meta(meta)
    assert meta["articles"][0]["authors"] == ["R. Albert Mohler Jr."]
    assert meta["authors"] == ["Ann Lee", "R. Albert Mohler Jr."]
    assert fix.fix_meta(meta) == []


SUFFIX_AUTHOR_RE = re.compile(r">(?:<strong>)?(?:Jr|Sr|PhD|Ph\.D|II|III|IV)\.?(?:</strong>)?</(?:a|span)>")


def test_no_published_byline_lists_a_suffix_as_an_author():
    bad = []
    for path in DOCS.rglob("*.html"):
        if "_pagefind" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "cc-author-link" in text and fix.fix_html(text)[1]:
            bad.append(str(path.relative_to(ROOT)))
    assert not bad, bad[:5]
    for rel in ("index.html", "digest/index.html"):
        text = (DOCS / rel).read_text(encoding="utf-8")
        assert "<strong>Jr</strong>" not in text and "<strong>Jr.</strong>" not in text, rel
    for path in (DOCS / "archive").glob("*/meta.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert not {"Jr", "Jr.", "PhD", "Ph.D"} & set(data.get("authors", [])), path


def test_voice_named_with_a_suffix_answers_to_the_bare_name():
    # Dec 4 2026: the r-albert-mohler page is named "R. Albert Mohler Jr.", and
    # bylines written without the suffix must still link to it.
    by_name = frontend.load_voices_by_name()
    assert by_name["r. albert mohler jr."] == "r-albert-mohler"
    assert by_name["r. albert mohler"] == "r-albert-mohler"
    for byline in ("R. Albert Mohler", "R. Albert Mohler, Jr.", "R. Albert Mohler Jr."):
        assert voice_slug(split_authors(byline)[0], by_name) == "r-albert-mohler"
    assert by_name["mary mohler"] == "mary-mohler"
