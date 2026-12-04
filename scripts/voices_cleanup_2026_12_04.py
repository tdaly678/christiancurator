#!/usr/bin/env python3
"""Voices cleanup approved by Tom on Dec 4 2026: the hand steps around two merges and one retirement.

  1. Renamed writers (RENAMES): every stored byline under the old name becomes
     the name the publisher uses now. Archive day pages, the homepage and the
     digest (the byline link and its text), each day's meta.json (author,
     authors and the day's author list) and docs/yesterday.json. Only byline
     fields and byline links are touched, never a mention in running text.
       Elizabeth Russell -> Elizabeth Black   (WORLD)
     Bekah McCallum is not renamed here. The two archive pieces stored under
     her name were other writers' work (see REATTRIBUTE). The voice-page merge
     itself is still in merge_duplicate_voices.py and voices_redirects.json.
  2. Wrong bylines (REATTRIBUTE): these WORLD URLs were credited to a posting
     editor; the publisher's page names the writer. Plain text when the writer
     has no voice page.
  3. Survivor records (SURVIVOR_ROWS): sourced bio, role, affiliation and
     website for elizabeth-black and bekah-bernhardt, written with the
     apply_voice_bios.py helpers (record, page, /voices/ card).
  4. Display name (DISPLAY_NAMES): r-albert-mohler shows "R. Albert Mohler Jr.",
     the name his bylines carry. The slug does not change.
  5. Website (WEBSITES): michael-brown gets https://askdrbrown.org.

The merges and the retirement themselves are the existing scripts. Order:

    python3 scripts/voices_cleanup_2026_12_04.py --apply
    python3 scripts/merge_duplicate_voices.py --apply     # PAIRS: the two merges
    python3 scripts/retire_posting_accounts.py --apply    # ACCOUNTS: dan-perkins
    python3 scripts/build_voice_hubs.py
    python3 scripts/build_recent_articles.py

DRY RUN BY DEFAULT. --apply writes. Idempotent: a second run changes nothing.
Steps 3 to 5 need beautifulsoup4.
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from curator.author_names import split_authors  # noqa: E402

SITE = "https://www.christiancurator.com"
DOCS = REPO_ROOT / "docs"
ARCHIVE = DOCS / "archive"
VOICES = DOCS / "voices"
DATA = DOCS / "voices_data.json"
INDEX = VOICES / "index.html"
YESTERDAY = DOCS / "yesterday.json"

# old byline name -> (new byline name, old slug, surviving slug)
RENAMES = {
    "Elizabeth Russell": ("Elizabeth Black", "elizabeth-russell", "elizabeth-black"),
}

# article url -> (wrong byline or bylines, byline on the publisher's page, Dec 4 2026)
REATTRIBUTE = {
    "https://wng.org/articles/is-the-west-breaking-up-1776133640": ("Dan Perkins", "Lauren Smyth"),
    "https://wng.org/articles/faith-fueled-fractures-1778712751": (
        ("Bekah McCallum", "Bekah Bernhardt"), "A.S. Ibrahim"),
    "https://wng.org/articles/dwelling-in-willful-unknowing-1787258151": (
        ("Bekah McCallum", "Bekah Bernhardt"), "Douglas Groothuis"),
    "https://wng.org/articles/drummer-boy-1793989737": (
        ("Bekah McCallum", "Bekah Bernhardt"), "Joseph Holmes"),
}

# Research rows in the scripts/apply_voice_bios.py format.
SURVIVOR_ROWS = [
    {
        # The bio is the former elizabeth-russell record's, under the current name.
        # wng.org/authors/elizabeth-black was a 404 on Dec 4 2026 while the old
        # /authors/elizabeth-russell page still answered, so the old page stays a
        # source and the visible website is left empty.
        "slug": "elizabeth-black",
        "decision": "journalist",
        "bio": "Elizabeth Black writes news for WORLD, including briefs for The Sift.",
        "role": "News Writer",
        "affiliation": "WORLD",
        "website": "",
        "bio_sources": [
            "https://wng.org/authors/elizabeth-russell",
            "https://wng.org/sift/abortion-abolitionist-plans-lawsuit-after-arrest-at-college-1795208255",
            "https://wng.org/sift/pca-advances-report-denying-christian-nationalism-1782417754",
        ],
    },
    {
        # WORLD's author page, Dec 4 2026 (the old /authors/bekah-mccallum address
        # redirects to it).
        "slug": "bekah-bernhardt",
        "decision": "journalist",
        "bio": ("Bekah Bernhardt is a reviewer, reporter, and editorial assistant at WORLD. She is a "
                "commissioned Colson Fellow and a graduate of World Journalism Institute and Anderson "
                "University."),
        "role": "Reporter & Reviewer",
        "affiliation": "WORLD",
        "website": "https://wng.org/authors/bekah-bernhardt",
        "bio_sources": ["https://wng.org/authors/bekah-bernhardt"],
    },
]

DISPLAY_NAMES = {"r-albert-mohler": ("R. Albert Mohler", "R. Albert Mohler Jr.")}

WEBSITES = {"michael-brown": "https://askdrbrown.org"}


# ── 1 and 2: bylines ─────────────────────────────────────────────────────────

def byline_link_re(old_slug: str, old_name: str) -> re.Pattern:
    """The byline link to the old page with the old name as its text."""
    return re.compile(
        r'(<a href="(?:' + re.escape(SITE) + r')?/voices/)' + re.escape(old_slug)
        + r'(/"[^>]*>\s*(?:<strong>)?\s*)' + re.escape(html_mod.escape(old_name))
        + r'(\s*(?:</strong>)?\s*</a>)')


def rename_page_bylines(page_html: str) -> tuple[str, int]:
    total = 0
    for old, (new, old_slug, to) in RENAMES.items():
        page_html, n = byline_link_re(old_slug, old).subn(
            lambda m: m.group(1) + to + m.group(2) + html_mod.escape(new) + m.group(3), page_html)
        total += n
    return page_html, total


def rename_author(author: str, mapping: dict[str, str]) -> str:
    """Swap whole names inside a byline string; other names stay as written."""
    names = split_authors(author)
    if not any(n in mapping for n in names):
        return author
    if len(names) == 1:
        return mapping[names[0]]
    out = author
    for old, new in mapping.items():
        out = re.sub(r"(?<![\w.])" + re.escape(old) + r"(?![\w])", new, out)
    return out


def fix_meta(meta: dict) -> tuple[bool, set[str]]:
    """Rename and reattribute bylines in one day's meta.json. Returns (changed, urls)."""
    renames = {old: new for old, (new, _, _) in RENAMES.items()}
    urls: set[str] = set()
    for a in meta.get("articles", []):
        mapping = dict(renames)
        if a.get("url") in REATTRIBUTE:
            wrong, right = REATTRIBUTE[a["url"]]
            for name in (wrong if isinstance(wrong, (list, tuple)) else (wrong,)):
                mapping[name] = right
        author = a.get("author") or ""
        new_author = rename_author(author, mapping)
        new_authors = [mapping.get(n, n) for n in a.get("authors") or []]
        if a.get("url") in REATTRIBUTE and new_author and not new_authors:
            new_authors = split_authors(new_author)      # April rows had no list yet
        if new_author != author or new_authors != (a.get("authors") or []):
            a["author"] = new_author
            a["authors"] = new_authors
            urls.add(a.get("url", ""))
    if not urls:
        return False, urls
    if isinstance(meta.get("authors"), list):
        listed = {n for a in meta.get("articles", []) for n in (a.get("authors") or split_authors(a.get("author") or ""))}
        gone = set(renames)
        rights = set()
        for wrong, right in REATTRIBUTE.values():
            gone.update(wrong if isinstance(wrong, (list, tuple)) else (wrong,))
            rights.add(right)
        kept = [n for n in meta["authors"] if n not in gone or n in listed]
        added = [n for n in listed if n not in kept and (n in renames.values() or n in rights)]
        merged = kept + added
        meta["authors"] = sorted(merged) if meta["authors"] == sorted(meta["authors"]) else merged
    return True, urls


def fix_bylines(apply: bool) -> None:
    pages = [d / "index.html" for d in sorted(ARCHIVE.iterdir()) if (d / "index.html").exists()]
    pages += [p for p in (DOCS / "index.html", DOCS / "digest" / "index.html") if p.exists()]
    n_pages = n_links = 0
    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        new, n = rename_page_bylines(html)
        if n:
            n_pages += 1
            n_links += n
            if apply:
                page.write_text(new, encoding="utf-8")

    n_metas = n_rows = 0
    urls: set[str] = set()
    for path in sorted(ARCHIVE.glob("*/meta.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        changed, day_urls = fix_meta(meta)
        if changed:
            n_metas += 1
            n_rows += len(day_urls)
            urls |= day_urls
            if apply:
                path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    n_yesterday = 0
    if YESTERDAY.exists():
        raw = YESTERDAY.read_text(encoding="utf-8")
        rows = json.loads(raw)
        items = rows if isinstance(rows, list) else rows.get("articles", [])
        renames = {old: new for old, (new, _, _) in RENAMES.items()}
        for a in items:
            if isinstance(a, dict) and a.get("author"):
                new_author = rename_author(a["author"], renames)
                if new_author != a["author"]:
                    a["author"] = new_author
                    n_yesterday += 1
        if n_yesterday and apply:
            indent = 2 if raw.startswith("[\n") or raw.startswith("{\n") else None
            YESTERDAY.write_text(json.dumps(rows, ensure_ascii=False, indent=indent), encoding="utf-8")

    if apply and n_metas:
        import retire_posting_accounts
        retire_posting_accounts.rerender_archive_index()
    verb = "" if apply else "would be "
    print(f"Bylines: {n_links} byline link(s) on {n_pages} page(s) {verb}renamed; "
          f"{n_rows} meta.json row(s) in {n_metas} file(s) ({len(urls)} unique URLs) {verb}rewritten; "
          f"{n_yesterday} yesterday.json row(s).")


# ── 3: survivor records ──────────────────────────────────────────────────────

def ensure_meta_box(page: Path) -> None:
    """A page rendered with no affiliation has no meta box for refresh_meta_box() to fill."""
    html = page.read_text(encoding="utf-8")
    if 'class="cc-voice-meta"' in html:
        return
    bios = list(re.finditer(r'<p class="cc-voice-bio">.*?</p>', html, re.S))
    if not bios:
        return
    end = bios[-1].end()
    box = ('\n<div class="cc-voice-meta">\n<div class="cc-meta-item"><span class="cc-meta-label">Writes for</span>'
           '<span class="cc-meta-value"></span></div>\n</div>')
    page.write_text(html[:end] + box + html[end:], encoding="utf-8")


def apply_survivor_rows(data: list[dict], apply: bool) -> None:
    import apply_voice_bios as bios
    by_slug = {v["slug"]: v for v in data}
    index_html = INDEX.read_text(encoding="utf-8")
    for row in SURVIVOR_ROWS:
        why = bios.check_row(row)
        if why or row["slug"] not in by_slug:
            sys.exit(f"survivor row {row['slug']} refused: {why or 'no voices_data record'}")
        before = json.dumps(by_slug[row["slug"]], sort_keys=True)
        entry = bios.update_record(by_slug[row["slug"]], row)
        entry["website"] = row.get("website", "")
        changed = json.dumps(entry, sort_keys=True) != before
        print(f"Survivor {row['slug']}: record {'updated' if changed else 'already current'}.")
        if apply:
            ensure_meta_box(VOICES / row["slug"] / "index.html")
            bios.refresh_page(row["slug"], entry)
            index_html = bios.refresh_card(index_html, entry)
    if apply:
        INDEX.write_text(index_html, encoding="utf-8")


# ── 4: display names ─────────────────────────────────────────────────────────

def rename_display(data: list[dict], apply: bool) -> None:
    for slug, (old, new) in DISPLAY_NAMES.items():
        entry = next(v for v in data if v["slug"] == slug)
        bare = re.compile(re.escape(old) + r"(?!" + re.escape(new[len(old):]) + r")")
        changed = entry["name"] != new
        entry["name"] = new
        edits = 0
        # The page itself (title, og and twitter titles, schema name, breadcrumb,
        # h1, Recent Articles heading). Book search links write the name with "+".
        page = VOICES / slug / "index.html"
        html = page.read_text(encoding="utf-8")
        out, n = bare.subn(new, html)
        edits += n
        if n and apply:
            page.write_text(out, encoding="utf-8")
        # Its /voices/ card, and links that show the page's name on other voice pages.
        card = f'<div class="cc-voice-card-name">{html_mod.escape(old)}</div>'
        link = re.compile(r'(<a href="/voices/' + re.escape(slug) + r'/">)' + re.escape(html_mod.escape(old)) + r"(</a>)")
        for other in sorted(VOICES.glob("*/index.html")) + [INDEX]:
            if other == page:
                continue
            text = other.read_text(encoding="utf-8", errors="replace")
            if old not in text:
                continue
            fixed = text
            if other == INDEX:
                href = f'<a href="/voices/{slug}/" class="cc-voice-card">'
                at = fixed.find(href)
                if at != -1:
                    stop = fixed.find("</a>", at)
                    fixed = fixed[:at] + fixed[at:stop].replace(
                        card, card.replace(html_mod.escape(old), html_mod.escape(new))) + fixed[stop:]
            fixed = link.sub(lambda m: m.group(1) + html_mod.escape(new) + m.group(2), fixed)
            if fixed != text:
                edits += 1
                if apply:
                    other.write_text(fixed, encoding="utf-8")
        print(f"Display name {slug}: {old} -> {new} "
              f"(record {'changed' if changed else 'already current'}, {edits} page edit(s)).")


# ── 5: websites ──────────────────────────────────────────────────────────────

SCHEMA_RE = re.compile(r'(<script\b[^>]*data-cc-marker="CC-PERSON-SCHEMA"[^>]*>)(.*?)(\s*</script>)', re.S)


def set_websites(data: list[dict], apply: bool) -> None:
    for slug, url in WEBSITES.items():
        entry = next(v for v in data if v["slug"] == slug)
        changed = entry.get("website") != url
        entry["website"] = url
        page = VOICES / slug / "index.html"
        html = page.read_text(encoding="utf-8")
        out = html
        if f'href="{url}"' not in out:
            display = url.replace("https://", "").replace("http://", "").rstrip("/")
            item = (f'<div class="cc-meta-item"><span class="cc-meta-label">Website</span>'
                    f'<a href="{url}" target="_blank" rel="noopener noreferrer" class="cc-meta-link">{display}</a></div>')
            box = re.search(r'<div class="cc-voice-meta">.*?\n(\s*)</div>', out, re.S)
            if box is None:
                sys.exit(f"{slug}: no meta box to carry the website")
            close = box.end() - len(box.group(1)) - len("</div>")
            out = out[:close] + box.group(1) + "  " + item + "\n" + out[close:]

        def with_same_as(m: re.Match) -> str:
            schema = json.loads(m.group(2))
            if schema.get("sameAs") == [url]:
                return m.group(0)
            schema["sameAs"] = [url]
            return m.group(1) + "\n" + json.dumps(schema, ensure_ascii=False, indent=2) + m.group(3)

        out = SCHEMA_RE.sub(with_same_as, out, count=1)
        if out != html and apply:
            page.write_text(out, encoding="utf-8")
        print(f"Website {slug}: {url} (record {'changed' if changed else 'already current'}, "
              f"page {'changed' if out != html else 'already current'}).")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="actually change files (default is a dry run)")
    args = ap.parse_args(argv)
    print(f"voices_cleanup_2026_12_04: {'APPLY' if args.apply else 'DRY RUN (no files changed)'}")

    fix_bylines(args.apply)
    data = json.loads(DATA.read_text(encoding="utf-8"))
    apply_survivor_rows(data, args.apply)
    rename_display(data, args.apply)
    set_websites(data, args.apply)
    if args.apply:
        DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
