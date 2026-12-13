#!/usr/bin/env python3
"""build_topic_reference.py: definition box and FAQ (with FAQPage schema) on a topic page.

For a topic page that has data/topic_reference/<slug>.json, writes, idempotently:

1. <!-- CC-REFERENCE-CSS:START/END --> in <head>: the definition and FAQ styles
   (the same rules the hand-built definition pages carry inline). The shared
   docs/assets/topic.css is left alone so branches do not conflict on its hash.
2. <!-- CC-DEFINITION:START/END -->: <section class="cc-definition" id="definition">
   with the question, a short sourced answer and an "Also known as" line. First
   insert goes right before the TL;DR.
3. <!-- CC-FAQ:START/END -->: <section class="cc-faq" id="faq"> with every
   question and answer visible on the page. First insert goes at "faq.place".
   A hand-built page is adopted on its first build (adopt_hand_built()): a
   definition section without markers gets them, and a stray CC-FAQ:START is
   moved next to the FAQ section.
4. The FAQPage JSON-LD (<script ... data-cc-marker="AEO-FAQPAGE-SCHEMA">) is
   rewritten from the same items, so the markup always matches the visible
   text (Google's rule for FAQ markup). Answers are stored as HTML; the schema
   gets the plain text, without footnote markers (<sup>).
5. Optional glossary: <!-- CC-GLOSSARY:START/END --> with
   <section class="cc-glossary" id="glossary"> (a <dl> of terms, its own small
   style block so other pages' CSS does not move) and a DefinedTermSet JSON-LD
   (<script ... data-cc-marker="CC-GLOSSARY-SCHEMA">) built from the same items.
   First insert goes at "glossary.place".
6. "dateModified" in the Article JSON-LD and the visible "Latest addition" line are
   set to "date_modified", unless the page already carries a later date (the
   daily run moves it forward when a newer piece is listed on the hub).

Schema of data/topic_reference/<slug>.json:

{
  "slug": "complementarianism-egalitarianism",
  "date_modified": "2026-11-14",
  "definition": {
    "question": "What are complementarianism and egalitarianism?",
    "html": "<p>Answer paragraph(s); links allowed.</p>",
    "also_known_as": ["biblical manhood and womanhood", "biblical equality"]
  },
  "faq": {
    "label": "Frequently Asked Questions",
    "title": "Men, Women and the Church, Briefly Answered",
    "place": {"before": "<!-- AEO-RELATED-TOPICS:START -->"},   # first insert only
    "items": [{"q": "Question?", "a": "Answer HTML (inline tags and links only)."}],
    "after_html": "<p class='cc-faq-note'>...</p>"            # optional: notes or footnotes after the items
  },
  "glossary": {                                              # optional
    "label": "Glossary", "title": "Terms used on this page",
    "place": {"before": "<!-- AEO-RELATED-TOPICS:START -->"},   # first insert only
    "items": [{"term": "Imago Dei", "def": "Definition HTML (inline tags only)."}]
  },
  "sources": [{"id": "danvers", "publisher": "CBMW", "title": "The Danvers Statement",
               "url": "https://...", "fetched": "2026-11-14"}],   # what the copy rests on
  "notes": "editor notes; never rendered"
}

Rules (validate()): no em or en dashes; no tracking parameters; no Quiet
Revival; no feed counts; no name flagged for the slug in
data/topic_top/flagged_names.json; at least 3 FAQ items, each with a question
ending in "?" and an answer; every link is https:// or an in-page #anchor that
exists on the page (or is written by this builder); every source has a URL and
the ISO date it was opened; a first insert needs its anchor on the page.

Usage:
  python scripts/build_topic_reference.py                     # every slug with a data file
  python scripts/build_topic_reference.py --slug complementarianism-egalitarianism
  python scripts/build_topic_reference.py --check             # validate only
  python scripts/build_topic_reference.py --dry-run           # report, write nothing
Run it before scripts/build_topic_top.py, so the jump nav sees #faq.
Tests: tests/test_build_topic_reference.py
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data" / "topic_reference"
FLAGGED_PATH = REPO_ROOT / "data" / "topic_top" / "flagged_names.json"
TOPICS_DIR = REPO_ROOT / "docs" / "topics"

CSS_START, CSS_END = "<!-- CC-REFERENCE-CSS:START -->", "<!-- CC-REFERENCE-CSS:END -->"
DEF_START, DEF_END = "<!-- CC-DEFINITION:START -->", "<!-- CC-DEFINITION:END -->"
FAQ_START, FAQ_END = "<!-- CC-FAQ:START -->", "<!-- CC-FAQ:END -->"
GLOSS_START, GLOSS_END = "<!-- CC-GLOSSARY:START -->", "<!-- CC-GLOSSARY:END -->"
ASSETS_START = "<!-- CC-TOPIC-ASSETS:START -->"
TLDR_TAG = '<section class="cc-tldr"'

DASH_RE = re.compile("[–—]")
BANNED_RE = re.compile(r"quiet revival", re.I)
FEED_COUNT_RE = re.compile(r"\b\d[\d,]*\s+(?:feeds|sources|outlets)\b", re.I)
TRACKING_RE = re.compile(r"[?&](?:utm_[a-z]+|fbclid|gclid|mc_eid|ref)=", re.I)
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HREF_RE = re.compile(r'href="([^"]*)"')
ID_RE = re.compile(r'\bid="([^"]+)"')
TAG_RE = re.compile(r"<[^>]+>")
SUP_RE = re.compile(r"<sup\b[^>]*>.*?</sup>", re.DOTALL)   # footnote markers are not answer text
BARE_DEF_RE = re.compile(r'<section class="cc-definition" id="definition">.*?</section>', re.DOTALL)
FAQ_SECTION_TAG = '<section class="cc-faq"'
FAQ_SCHEMA_RE = re.compile(
    r'<script(?=[^>]*type="application/ld\+json")(?=[^>]*data-cc-marker="AEO-FAQPAGE-SCHEMA")[^>]*>.*?</script>',
    re.DOTALL,
)
GLOSS_SCHEMA_RE = re.compile(
    r'<script(?=[^>]*type="application/ld\+json")(?=[^>]*data-cc-marker="CC-GLOSSARY-SCHEMA")[^>]*>.*?</script>',
    re.DOTALL,
)
SITE = "https://www.christiancurator.com"
GLOSS_CSS = ("<style>.cc-glossary{margin-top:2.5rem;padding-top:1.75rem;border-top:2px solid #e0ddd8;}"
             ".cc-glossary-label{font-size:10px;font-weight:600;letter-spacing:0.16em;text-transform:uppercase;"
             "color:#2C4A2E;margin-bottom:0.5rem;}.cc-glossary-title{font-family:'Lora',Georgia,serif;"
             "font-size:24px;font-weight:600;margin-bottom:1.1rem;color:#1a1a1a;}"
             ".cc-glossary dt{font-family:'Lora',Georgia,serif;font-size:16px;font-weight:600;color:#1a1a1a;"
             "margin-top:0.9rem;}.cc-glossary dd{font-size:15px;color:#333;line-height:1.65;margin:0.2rem 0 0;}"
             ".cc-glossary dd a{color:#2C4A2E;}</style>")
DATE_MODIFIED_RE = re.compile(r'("dateModified"\s*:\s*")\d{4}-\d{2}-\d{2}(")')
# The label was "Last updated" until Dec 13 2026; either is read, the new one is written.
LAST_UPDATED_RE = re.compile(r'(<p class="cc-last-updated">)(?:Last updated|Latest addition): [^<]*(</p>)')
DATE_LABEL = "Latest addition"

CSS = """<style>
.cc-definition { margin-bottom: 2rem; padding: 1.1rem 1.25rem; background: #f0f4f0; border-left: 3px solid #2C4A2E; border-radius: 0 4px 4px 0; }
.cc-definition-q { font-family: 'Lora', Georgia, serif; font-size: 19px; font-weight: 600; color: #1a1a1a; margin-bottom: 0.45rem; }
.cc-definition p { font-size: 15px; line-height: 1.7; color: #2a2a2a; margin: 0 0 0.6rem; }
.cc-definition p:last-child { margin-bottom: 0; }
.cc-definition .cc-definition-aka { font-size: 13px; color: #555; }
.cc-definition a, .cc-faq-a a { color: #2C4A2E; }
.cc-faq { margin-top: 2.5rem; padding-top: 1.75rem; border-top: 2px solid #e0ddd8; }
.cc-faq-label { font-size: 10px; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase; color: #2C4A2E; margin-bottom: 0.5rem; }
.cc-faq-title { font-family: 'Lora', Georgia, serif; font-size: 24px; font-weight: 600; margin-bottom: 1.25rem; color: #1a1a1a; }
.cc-faq-item { margin-bottom: 1.5rem; }
.cc-faq-item:last-child { margin-bottom: 0; }
.cc-faq-q { font-family: 'Lora', Georgia, serif; font-size: 17px; font-weight: 600; line-height: 1.35; margin-bottom: 0.35rem; color: #1a1a1a; }
.cc-faq-a { font-size: 15px; color: #333; line-height: 1.7; }
</style>"""


def esc(s) -> str:
    return html_mod.escape(str(s if s is not None else ""), quote=True)


def plain(fragment: str) -> str:
    return " ".join(html_mod.unescape(TAG_RE.sub("", SUP_RE.sub("", fragment))).split())


def load_flagged(slug: str, path: Path = FLAGGED_PATH) -> list[str]:
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get(slug) or [])


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("place", "notes"):
                yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


# ---------------------------------------------------------------- validation

def validate(data: dict, slug: str, page_html: str, flagged: list[str] | None = None) -> list[str]:
    errs: list[str] = []
    if data.get("slug") != slug:
        errs.append(f"slug must be {slug!r}")
    if not ISO_RE.match(str(data.get("date_modified", ""))):
        errs.append("date_modified must be YYYY-MM-DD")
    for s in _strings(data):
        if DASH_RE.search(s):
            errs.append(f"em or en dash in {s[:70]!r}")
        if BANNED_RE.search(s):
            errs.append("Quiet Revival is withdrawn and may not be cited")
        if FEED_COUNT_RE.search(s):
            errs.append(f"feed count in {s[:70]!r}")
        if TRACKING_RE.search(s):
            errs.append(f"tracking parameter in {s[:70]!r}")
        for name in flagged or []:
            if name.lower() in s.lower():
                errs.append(f"{name!r} is flagged for this page until Tom reviews it")

    d = data.get("definition")
    if d is not None:
        if not str(d.get("question", "")).strip().endswith("?"):
            errs.append("definition.question must be a question")
        if not str(d.get("html", "")).strip():
            errs.append("definition.html is required")

    faq = data.get("faq")
    items = (faq or {}).get("items") or []
    if faq is not None:
        if len(items) < 3:
            errs.append("faq needs at least 3 items")
        for n, it in enumerate(items, 1):
            if not str(it.get("q", "")).strip().endswith("?"):
                errs.append(f"faq item {n}: q must be a question ending in '?'")
            if not plain(str(it.get("a", ""))):
                errs.append(f"faq item {n}: answer is empty")
        qs = [it.get("q") for it in items]
        if len(qs) != len(set(qs)):
            errs.append("faq has duplicate questions")
        if FAQ_START not in page_html:
            errs += _place_errors("faq", faq.get("place"), page_html)
    gloss = data.get("glossary")
    gitems = (gloss or {}).get("items") or []
    if gloss is not None:
        if len(gitems) < 3:
            errs.append("glossary needs at least 3 terms")
        terms = [str(it.get("term", "")).strip() for it in gitems]
        if any(not t for t in terms) or any(not plain(str(it.get("def", ""))) for it in gitems):
            errs.append("glossary: every item needs a term and a definition")
        if len({t.lower() for t in terms}) != len(terms):
            errs.append("glossary has duplicate terms")
        if GLOSS_START not in page_html:
            errs += _place_errors("glossary", gloss.get("place"), page_html)
    if d is not None and DEF_START not in page_html and TLDR_TAG not in page_html:
        errs.append("definition: no TL;DR on the page to insert before")

    # Ids this builder writes count as present.
    ids = set(ID_RE.findall(page_html))
    if d is not None:
        ids.add("definition")
    if faq is not None:
        ids.add("faq")
    if gloss is not None:
        ids.add("glossary")
    fragments = ([str((d or {}).get("html", ""))] + [str(it.get("a", "")) for it in items]
                 + [str(it.get("def", "")) for it in gitems])
    for frag in fragments:
        for href in HREF_RE.findall(frag):
            if href.startswith("#"):
                if href[1:] not in ids:
                    errs.append(f"link {href} has no target on the page")
            elif href.startswith("/"):
                target = REPO_ROOT / "docs" / href.lstrip("/").split("#")[0]
                if not (target.exists() or (target / "index.html").exists()):
                    errs.append(f"internal link {href} does not exist")
            elif not href.startswith("https://"):
                errs.append(f"link {href!r} must be https:// or an in-page anchor")

    for s in data.get("sources") or []:
        for f in ("id", "publisher", "title", "url", "fetched"):
            if not str(s.get(f, "")).strip():
                errs.append(f"source {s.get('id', '?')}: {f} is required")
        if s.get("fetched") and not ISO_RE.match(str(s["fetched"])):
            errs.append(f"source {s.get('id', '?')}: fetched must be YYYY-MM-DD")
    return errs


def _place_errors(who: str, place, page_html: str) -> list[str]:
    if not isinstance(place, dict) or not (place.get("before") or place.get("after")):
        return [f"{who}: place {{'before': ...}} or {{'after': ...}} is required for the first build"]
    anchor = place.get("before") or place.get("after")
    if anchor not in page_html:
        return [f"{who}: place anchor {anchor[:60]!r} is not on the page"]
    return []


# ---------------------------------------------------------------- rendering

def render_definition(d: dict) -> str:
    aka = d.get("also_known_as") or []
    aka_html = (f'<p class="cc-definition-aka"><strong>Also known as:</strong> {esc(", ".join(aka))}.</p>'
                if aka else "")
    return (f'{DEF_START}\n<section class="cc-definition" id="definition">\n'
            f'<h2 class="cc-definition-q">{esc(d["question"])}</h2>\n{d["html"].strip()}\n{aka_html}\n'
            f"</section>\n{DEF_END}")


def render_faq(faq: dict) -> str:
    items = "\n".join(
        f'<div class="cc-faq-item">\n<h3 class="cc-faq-q">{esc(it["q"])}</h3>\n'
        f'<p class="cc-faq-a">{it["a"].strip()}</p>\n</div>'
        for it in faq["items"]
    )
    after = (faq.get("after_html") or "").strip()
    after = after + "\n" if after else ""
    return (f'{FAQ_START}\n<section class="cc-faq" id="faq">\n'
            f'<h2 class="cc-faq-label">{esc(faq.get("label") or "Frequently Asked Questions")}</h2>\n'
            f'<div class="cc-faq-title">{esc(faq.get("title") or "Briefly Answered")}</div>\n'
            f"{items}\n{after}</section>\n{FAQ_END}")


def render_schema(faq: dict) -> str:
    doc = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": it["q"],
             "acceptedAnswer": {"@type": "Answer", "text": plain(it["a"])}}
            for it in faq["items"]
        ],
    }
    body = json.dumps(doc, indent=2, ensure_ascii=False)
    return f'<script type="application/ld+json" data-cc-marker="AEO-FAQPAGE-SCHEMA">\n{body}\n</script>'


def term_id(term: str) -> str:
    return "term-" + re.sub(r"[^a-z0-9]+", "-", plain(term).lower()).strip("-")


def render_glossary(gloss: dict) -> str:
    items = "\n".join(
        f'<dt id="{term_id(it["term"])}">{esc(it["term"])}</dt>\n<dd>{it["def"].strip()}</dd>'
        for it in gloss["items"]
    )
    return (f'{GLOSS_START}\n<section class="cc-glossary" id="glossary">{GLOSS_CSS}\n'
            f'<h2 class="cc-glossary-label">{esc(gloss.get("label") or "Glossary")}</h2>\n'
            f'<div class="cc-glossary-title">{esc(gloss.get("title") or "Terms used on this page")}</div>\n'
            f"<dl>\n{items}\n</dl>\n</section>\n{GLOSS_END}")


def render_glossary_schema(gloss: dict, slug: str) -> str:
    url = f"{SITE}/topics/{slug}/"
    doc = {
        "@context": "https://schema.org",
        "@type": "DefinedTermSet",
        "name": plain(gloss.get("title") or "Glossary"),
        "url": url + "#glossary",
        "hasDefinedTerm": [
            {"@type": "DefinedTerm", "name": plain(it["term"]), "description": plain(it["def"]),
             "url": f"{url}#{term_id(it['term'])}"}
            for it in gloss["items"]
        ],
    }
    body = json.dumps(doc, indent=2, ensure_ascii=False)
    return f'<script type="application/ld+json" data-cc-marker="CC-GLOSSARY-SCHEMA">\n{body}\n</script>'


def put(page_html: str, start: str, end: str, block: str, place: dict | None) -> str:
    block_re = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    if block_re.search(page_html):
        return block_re.sub(lambda _: block, page_html, count=1)
    place = place or {}
    if place.get("before"):
        i = page_html.index(place["before"])
        return page_html[:i] + block + "\n" + page_html[i:]
    anchor = place["after"]
    i = page_html.index(anchor) + len(anchor)
    return page_html[:i] + "\n" + block + page_html[i:]


def long_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def adopt_hand_built(page_html: str) -> str:
    """Bring a hand-built page under the markers, so a build replaces its blocks in place.

    A definition section with no markers gets them. A CC-FAQ:START marker that
    sits away from the FAQ section (biblical-literacy had the Recent Articles
    block between the two) is moved to right before the section, so the block
    this builder replaces holds the FAQ and nothing else.
    """
    out = page_html
    if DEF_START not in out:
        out = BARE_DEF_RE.sub(lambda m: f"{DEF_START}\n{m.group(0)}\n{DEF_END}", out, count=1)
    if FAQ_START in out and FAQ_END in out and FAQ_SECTION_TAG in out:
        start, sec = out.index(FAQ_START), out.index(FAQ_SECTION_TAG)
        if start < sec and out[start + len(FAQ_START):sec].strip():
            out = out[:start] + out[start + len(FAQ_START):sec].lstrip("\n") + FAQ_START + "\n" + out[sec:]
    return out


def build_page(page_html: str, data: dict) -> str:
    out = adopt_hand_built(page_html)
    head_anchor = ASSETS_START if ASSETS_START in out else "</head>"
    out = put(out, CSS_START, CSS_END, f"{CSS_START}\n{CSS}\n{CSS_END}", {"before": head_anchor})
    if data.get("definition"):
        out = put(out, DEF_START, DEF_END, render_definition(data["definition"]), {"before": TLDR_TAG})
    faq = data.get("faq")
    if faq:
        out = put(out, FAQ_START, FAQ_END, render_faq(faq), faq.get("place"))
        schema = render_schema(faq)
        if FAQ_SCHEMA_RE.search(out):
            out = FAQ_SCHEMA_RE.sub(lambda _: schema, out, count=1)
        else:
            i = out.index(CSS_START)
            out = out[:i] + schema + "\n" + out[i:]
    gloss = data.get("glossary")
    if gloss:
        out = put(out, GLOSS_START, GLOSS_END, render_glossary(gloss), gloss.get("place"))
        schema = render_glossary_schema(gloss, data["slug"])
        if GLOSS_SCHEMA_RE.search(out):
            out = GLOSS_SCHEMA_RE.sub(lambda _: schema, out, count=1)
        else:
            i = out.index(CSS_START)
            out = out[:i] + schema + "\n" + out[i:]
    # The data's date is a floor, never a ceiling: the daily run moves the
    # page date forward when a newer piece is listed on the hub
    # (frontend/topic_updated.py), and a rebuild must not move it back.
    iso = data["date_modified"]
    on_page = DATE_MODIFIED_RE.search(out)
    if on_page:
        iso = max(iso, on_page.group(0).split('"')[-2])
    out = DATE_MODIFIED_RE.sub(lambda m: m.group(1) + iso + m.group(2), out, count=1)
    out = LAST_UPDATED_RE.sub(
        lambda m: f"{m.group(1)}{DATE_LABEL}: {long_date(iso)}{m.group(2)}", out, count=1)
    return out


def slugs_with_data(data_dir: Path = DATA_DIR) -> list[str]:
    return sorted(p.stem for p in data_dir.glob("*.json"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--slug", action="append")
    ap.add_argument("--check", action="store_true", help="validate only")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    errors = 0
    for slug in args.slug or slugs_with_data():
        path = DATA_DIR / f"{slug}.json"
        page = TOPICS_DIR / slug / "index.html"
        if not path.exists() or not page.exists():
            print(f"::error::{slug}: needs data/topic_reference/{slug}.json and a topic page")
            errors += 1
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        html = page.read_text(encoding="utf-8")
        problems = validate(data, slug, html, load_flagged(slug))
        for p in problems:
            print(f"::error::data/topic_reference/{slug}.json: {p}")
        if problems:
            errors += len(problems)
            continue
        if args.check:
            continue
        out = build_page(html, data)
        if out != html and not args.dry_run:
            page.write_text(out, encoding="utf-8")
        print(f"{slug}: {'changed' if out != html else 'unchanged'}")
    if errors:
        print(f"{errors} problem(s)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
