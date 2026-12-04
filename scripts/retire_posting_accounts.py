#!/usr/bin/env python3
"""Retire voice pages that belong to a publisher's posting account, not a writer.

First Things' feed puts the WordPress posting account in dc:creator, so our
archive credited First Things pieces to staff who did not write them (the
fetcher now reads the byline from each article page: `byline_from_page` in
fetcher/sources.py). For each slug in ACCOUNTS this script:
  1. finds every archived article credited to the account (day pages and
     their meta.json) and reads the real byline from the article page;
  2. rewrites the byline on each archive day page: a link to the real
     writer's voice page when one exists, plain text when not, and no byline
     at all when the page names nobody;
  3. fixes author/authors in each day's meta.json and re-renders
     docs/archive/index.html from them;
  4. replaces docs/voices/<slug>/index.html with a noindex redirect stub to
     /voices/ (meta refresh + rel=canonical), records the slug in
     frontend/voices_redirects.json with "to": "" (retired: bylines under
     that name are never linked), keeps it in voices_noindex.json and out of
     sitemap-voices.xml, and removes it from voices_data.json and the /voices/
     index.

Accounts in KEEP_BYLINE are the publisher's own visible byline ("FM AI" at
Faithfully Magazine): the voice page is retired but the byline stays as plain
text in meta.json and on the pages; it is never reattributed.

DRY RUN BY DEFAULT. Pass --apply to write. Idempotent: an account already
retired (its redirects entry has "to": "") keeps its archive bylines on a
rerun; only the stub, redirect, noindex, sitemap and index steps are
reasserted. --recheck rereads the article pages for those accounts too
(KEEP_BYLINE still holds). Afterwards run scripts/build_voice_hubs.py and
scripts/build_recent_articles.py.

    python3 scripts/retire_posting_accounts.py
    python3 scripts/retire_posting_accounts.py --apply
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from junk_review_list import (
    DOCS_DIR, NOINDEX_LIST_PATH, REPO_ROOT, SITE, VOICES_DATA_PATH, VOICES_DIR,
    remove_from_sitemap,
)
from delete_junk_voices import INDEX_PATH, card_re

from fetcher.rss_fetcher import fetch_page_byline  # noqa: E402  (path set by junk_review_list)
from frontend.favicon import add_favicon  # noqa: E402

ARCHIVE_DIR = DOCS_DIR / "archive"
REDIRECTS_PATH = REPO_ROOT / "frontend" / "voices_redirects.json"

# slug -> (name, outlet domain[, reason]). Retired on Tom's call only.
ACCOUNTS = {
    "abby-silva": ("Abby Silva", "firstthings.com"),  # 2026-11-12, voices pilot go-live
    # 2026-11-12, voices batch 2 brief: the rest of the go-live audit.
    "german-saucedo": ("German Saucedo", "firstthings.com"),
    "paul-howard": ("Paul Howard", "firstthings.com"),
    "jillian-parks": ("Jillian Parks", "firstthings.com"),
    "stephen-walker": ("Stephen Walker", "firstthings.com"),
    "chloe-hoyle": ("Chloe Hoyle", "firstthings.com"),
    # 2026-11-12, voices cleanup step 2 (voices audit): posting accounts at
    # 9Marks, WORLD and Pew. Bylines were first reattributed from the article
    # pages by scripts/reattribute_bylines.py.
    "jeri-choi": ("Jeri Choi", "9marks.org"),
    "keegan-martin": ("Keegan Martin", "wng.org"),
    "arla-eicher": ("Arla Eicher", "wng.org"),
    "anna-jackson": ("Anna Jackson", "pewresearch.org"),
    "beshay-sakla": ("Beshay Sakla", "pewresearch.org"),
    "reem-nadeem": ("Reem Nadeem", "pewresearch.org"),
    "sara-atske": ("Sara Atske", "pewresearch.org"),
    # 2026-11-12, voices cleanup step 4: pages that are not a person at all.
    "lifeway-research": ("Lifeway Research", "lifeway", "an outlet, not a person"),
    "mere-orthodoxy": ("Mere Orthodoxy", "mereorthodoxy.com", "an outlet, not a person"),
    "fm-ai": ("FM AI", "faithfullymagazine.com", "a machine byline, not a person"),
    "dkinglewishouseorg-derek-king": ("dkinglewishouseorg Derek King", "lewishouse",
                                      "slug built from an email address"),
    "photography-by-christopher-thomond": ("Photography by Christopher Thomond", "theguardian.com",
                                           "a photo credit, not a writer"),
    "presented-by-annie-kelly-with-alaina-demopoulos-produced-by-hanna-adan": (
        "Presented by Annie Kelly with Alaina Demopoulos. Produced by Hanna Adan", "theguardian.com",
        "a podcast credit line, not a person"),
    "words-by-sam-wollaston": ("Words by Sam Wollaston", "theguardian.com", "a credit string, not a voice"),
    # Overnight Nov 12 2026: no Christy Smith byline exists anywhere on the site; the page
    # began as an identity mix with the singer Christy Nockels (voices cleanup step 3).
    "christy-smith": ("Christy Smith", "", "no byline on the site; began as an identity mix with Christy Nockels"),
    # Dec 4 2026 (Tom): the page described the cartoonist Dan Perkins (Tom Tomorrow), who has
    # never written for WORLD. Its one archived piece (wng.org "Is the West breaking up?",
    # 2026-04-17) is by Lauren Smyth per the WORLD page; scripts/voices_cleanup_2026_12_04.py
    # fixed that byline first, so nothing is left here to reattribute.
    "dan-perkins": ("Dan Perkins", "wng.org", "wrong person, not a posting account"),
}

# Retired as voices, but the name is the publisher's own byline: kept as plain
# text, never reattributed (voices cleanup step 4, Nov 12 2026).
KEEP_BYLINE = {"fm-ai"}

STUB = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Voices | Christian Curator</title>
  <meta name="robots" content="noindex, follow" />
  <link rel="canonical" href="{site}/voices/" />
  <meta http-equiv="refresh" content="0; url=/voices/" />
</head>
<body data-pagefind-ignore="all">
  <p>This page has moved to <a href="/voices/">Voices</a>.</p>
</body>
</html>
"""

URL_RE = re.compile(r'href="(https?://[^"]+)"')


from curator.author_names import base_name, split_authors  # noqa: E402


def split_names(author: str) -> list[str]:
    # A suffix ("Jr.", "PhD") stays with its name: curator/author_names.py.
    return split_authors(author)


def byline_html(author: str, by_name: dict, css: str, strong: bool = True) -> str:
    out = []
    for name in split_names(author):
        slug = by_name.get(name.lower(), "") or by_name.get(base_name(name).lower(), "")
        esc = html_mod.escape(name)
        text = f"<strong>{esc}</strong>" if strong else esc
        out.append(f'<a href="/voices/{slug}/" class="{css}">{text}</a>' if slug
                   else f'<span class="{css}">{text}</span>')
    return ", ".join(out)


def anchor_re(slug: str) -> re.Pattern:
    # The byline link, plus the "·" separator after it (dropped with an empty byline).
    # April 2026 archive pages have no <strong>; the homepage and digest use &middot;.
    return re.compile(
        r'<a href="(?:' + re.escape(SITE) + r')?/voices/' + re.escape(slug)
        + r'/" class="([^"]*)">(<strong>)?[^<]*(?:</strong>)?</a>'
        + r'(\s*(?:<span class="cc-meta-dot">·</span>|&middot;))?'
    )


def replace_byline(m: re.Match, author: str, by_name: dict) -> str:
    """Replacement for an anchor_re match: the real byline, or nothing (separator included)."""
    if not author:
        return ""
    return byline_html(author, by_name, m.group(1), strong=bool(m.group(2))) + (m.group(3) or "")


def byline_pages() -> list[Path]:
    """Archive day pages, plus the live homepage and digest (re-rendered daily,
    but they carry today's bylines until the next run)."""
    days = [d / "index.html" for d in sorted(ARCHIVE_DIR.iterdir()) if (d / "index.html").exists()]
    return days + [p for p in (DOCS_DIR / "index.html", DOCS_DIR / "digest" / "index.html") if p.exists()]


def credited_urls(slug: str, name: str, domain: str) -> set[str]:
    urls = set()
    for idx in byline_pages():
        page = idx.read_text(encoding="utf-8", errors="replace")
        for m in anchor_re(slug).finditer(page):
            prev = [u for u in URL_RE.findall(page[max(0, m.start() - 4000):m.start()]) if domain in u]
            if prev:
                urls.add(prev[-1])
    for day in sorted(ARCHIVE_DIR.iterdir()):
        meta = day / "meta.json"
        if meta.exists():
            for a in json.loads(meta.read_text(encoding="utf-8")).get("articles", []):
                if name in (a.get("authors") or []) or a.get("author") == name:
                    urls.add(a["url"])
    return urls


def retry_unreadable(urls: list[str], rounds: int = 3, pause: float = 1.5) -> dict[str, str | None]:
    """Refetch pages that failed in the parallel pass, one at a time.

    A large retirement (hundreds of pages) trips the publisher's rate limit, and
    an unreadable page would otherwise lose its byline entirely."""
    out: dict[str, str | None] = {}
    for attempt in range(rounds):
        todo = [u for u in urls if out.get(u) is None]
        if not todo:
            break
        if attempt:
            time.sleep(pause * 10)
        for u in todo:
            time.sleep(pause)
            out[u] = fetch_page_byline(u)
    return out


def rerender_archive_index() -> None:
    sys.path.insert(0, str(REPO_ROOT))
    from jinja2 import Environment, FileSystemLoader
    from frontend import TEMPLATE_DIR, render_archive_index
    render_archive_index(Environment(loader=FileSystemLoader(str(TEMPLATE_DIR))))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="actually change files (default is a dry run)")
    ap.add_argument("--recheck", action="store_true",
                    help="reread article pages for accounts already retired (KEEP_BYLINE still kept)")
    args = ap.parse_args(argv)
    print(f"retire_posting_accounts: {'APPLY' if args.apply else 'DRY RUN (no files changed)'}")

    data = json.loads(VOICES_DATA_PATH.read_text(encoding="utf-8"))
    kept = [v for v in data if v["slug"] not in ACCOUNTS]
    by_name = {v["name"].lower(): v["slug"] for v in kept}
    noindex = set(json.loads(NOINDEX_LIST_PATH.read_text())) if NOINDEX_LIST_PATH.exists() else set()
    redirects = json.loads(REDIRECTS_PATH.read_text()) if REDIRECTS_PATH.exists() else {}
    for r in redirects.values():
        if r.get("name") and r.get("to"):
            by_name.setdefault(r["name"].lower(), r["to"])
    # A page named with a suffix also answers to the bare name (frontend.load_voices_by_name()).
    gone = {r["name"].lower() for r in redirects.values() if r.get("name") and not r.get("to")}
    for n, s in list(by_name.items()):
        if base_name(n).lower() not in gone:
            by_name.setdefault(base_name(n).lower(), s)
    by_name = {n: s for n, s in by_name.items() if s not in noindex and s not in ACCOUNTS}

    # Bylines are reattributed only for accounts not yet retired; on a rerun the
    # archive already holds the result, and refetching would change it.
    active = {slug: acct for slug, acct in ACCOUNTS.items()
              if args.recheck or redirects.get(slug, {}).get("to", None) != ""}
    skipped = [s for s in ACCOUNTS if s not in active]
    if skipped:
        print(f"Already retired, bylines left as they are: {', '.join(skipped)}")
    real: dict[str, str] = {}
    for slug, (name, domain, *_) in active.items():
        urls = sorted(credited_urls(slug, name, domain))
        if slug in KEEP_BYLINE:
            real.update({u: name for u in urls})
            print(f"\n{slug} ({name}): {len(urls)} article(s), byline kept as plain text")
            continue
        with ThreadPoolExecutor(max_workers=4) as pool:
            found = dict(zip(urls, pool.map(fetch_page_byline, urls)))
        found.update(retry_unreadable([u for u in urls if found[u] is None]))
        print(f"\n{slug} ({name}): {len(urls)} article(s)")
        for u in urls:
            real[u] = found[u] or ""
            shown = found[u] if found[u] else ("(page unreadable: no byline)" if found[u] is None else "(no byline on page)")
            linked = [n for n in split_names(real[u]) if n.lower() in by_name]
            print(f"  {u}\n      -> {shown}{'  [voice page: ' + ', '.join(linked) + ']' if linked else ''}")

    # 2. Archive day pages.
    day_pages = 0
    for idx in byline_pages():
        page = idx.read_text(encoding="utf-8", errors="replace")
        new = page
        for slug, (name, domain, *_) in active.items():
            def repl(m: re.Match) -> str:
                prev = [u for u in URL_RE.findall(new[max(0, m.start() - 4000):m.start()]) if domain in u]
                if slug in KEEP_BYLINE:
                    return replace_byline(m, name, by_name)
                return replace_byline(m, real.get(prev[-1], "") if prev else "", by_name)
            new = anchor_re(slug).sub(repl, new)
        if new != page:
            day_pages += 1
            if args.apply:
                idx.write_text(new, encoding="utf-8")

    # 3. meta.json per day.
    metas = 0
    names = {a[0] for a in active.values()}
    for meta in sorted(ARCHIVE_DIR.glob("*/meta.json")):
        d = json.loads(meta.read_text(encoding="utf-8"))
        changed = False
        for a in d.get("articles", []):
            if a.get("author") in names or names & set(a.get("authors") or []):
                author = real.get(a["url"], "")
                if (a.get("author"), a.get("authors")) != (author, split_names(author)):
                    a["author"], a["authors"] = author, split_names(author)
                    changed = True
        if changed:
            d["authors"] = sorted({n for a in d.get("articles", []) for n in a.get("authors", [])})
            metas += 1
            if args.apply:
                meta.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    # 4. Stub, redirect map, noindex, sitemap, voices data and index card.
    index_html = INDEX_PATH.read_text(encoding="utf-8")
    cards = 0
    for slug in ACCOUNTS:
        index_html, n = card_re(slug).subn("", index_html)
        cards += n
    index_html = re.sub(r"(?:—|:) \d+ voices worth following\.", f": {len(kept)} voices worth following.", index_html)
    sitemap_removed = remove_from_sitemap(set(ACCOUNTS), args.apply)
    if args.apply:
        for slug, (name, _, *why) in ACCOUNTS.items():
            (VOICES_DIR / slug).mkdir(exist_ok=True)
            # With the favicon block every page carries, so a rerun leaves old stubs as they are.
            (VOICES_DIR / slug / "index.html").write_text(add_favicon(STUB.format(site=SITE)), encoding="utf-8")
            redirects[slug] = {"to": "", "name": name,
                               "retired": why[0] if why else "posting account, not a writer"}
        VOICES_DATA_PATH.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
        INDEX_PATH.write_text(index_html, encoding="utf-8")
        REDIRECTS_PATH.write_text(json.dumps(dict(sorted(redirects.items())), indent=2) + "\n", encoding="utf-8")
        NOINDEX_LIST_PATH.write_text(json.dumps(sorted(noindex | set(ACCOUNTS)), indent=2) + "\n", encoding="utf-8")

        rerender_archive_index()

    verb = "" if args.apply else "would be "
    print(f"\n{day_pages} archive day page(s) and {metas} meta.json file(s) {verb}rewritten.")
    print(f"{len(data) - len(kept)} voices_data.json entr(ies) {verb}removed; {cards} /voices/ card(s) {verb}removed; "
          f"{sitemap_removed} sitemap URL(s) {verb}removed.")
    if args.apply:
        print("archive index re-rendered.\nNext: python3 scripts/build_voice_hubs.py && python3 scripts/build_recent_articles.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
