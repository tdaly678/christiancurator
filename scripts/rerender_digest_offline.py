#!/usr/bin/env python3
"""Rebuild docs/digest/index.html from pages already committed. No network, no API.

The daily run renders /digest/ from the same layout as the homepage
(frontend.render_digest_page). This script is for a template change between
runs: it reads today's layout back out of the published homepage
(docs/index.html), reads the featured topic cards and yesterday's list from
the digest page already on disk, renders the digest through the real
generator, and then applies the one later workflow step that touches the page
(scripts/inject_featured_deep_dives.py), so the result matches what the next
daily run would write.

It checks itself before writing: the homepage template is rendered from the
recovered layout and its edition sections (Lead and Daily Pulse through the
board) must equal docs/index.html exactly. A mismatch stops the run.

    python scripts/rerender_digest_offline.py            # dry run, prints what it found
    python scripts/rerender_digest_offline.py --write    # write docs/digest/index.html

It refuses to run when the homepage is not today's edition, because the
generator stamps today's date on the page.
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_mod
import random
import re
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

DOCS = REPO_ROOT / "docs"
HOME = DOCS / "index.html"
DIGEST = DOCS / "digest" / "index.html"

# One headline link as frontend/template.html's headline() macro prints it.
HEADLINE_RE = re.compile(
    r'<a href="(?P<url>[^"]*)" class="(?P<cls>[^"]*)" target="_blank" rel="noopener" '
    r'data-pos="(?P<pos>[^"]*)" data-src="(?P<src>[^"]*)">(?P<title>.*?)</a>', re.S)
SRC_RE = re.compile(r'<div class="cc-src">(.*?)</div>', re.S)
NAME_RE = re.compile(r'<(?:a|span)\b[^>]*class="cc-author-link[^"]*"[^>]*><strong>(.*?)</strong></(?:a|span)>', re.S)
PUB_RE = re.compile(r'<span class="cc-pub-date">(.*?)</span>', re.S)
ALSO_RE = re.compile(r'<div class="cc-also">(.*?)</div>', re.S)
ALSO_LINK_RE = re.compile(r'<a href="([^"]*)"[^>]*data-src="([^"]*)" title="([^"]*)">', re.S)


def _between(text: str, start: str, end: str) -> str:
    a = text.find(start)
    if a < 0:
        return ""
    b = text.find(end, a + len(start))
    return text[a:b] if b >= 0 else text[a:]


def _article(chunk: str, siblings: dict) -> dict | None:
    """One article dict from the markup around a headline link."""
    m = HEADLINE_RE.search(chunk)
    if not m:
        return None
    a = {"url": m["url"], "title": m["title"], "rewritten_title": m["title"], "source_name": m["src"]}
    src = SRC_RE.search(chunk)
    if src:
        names = NAME_RE.findall(src.group(1))
        if names:
            a["author"] = ", ".join(names)
        pub = PUB_RE.search(src.group(1))
        if pub:
            a["published_display"] = pub.group(1)
    also = ALSO_RE.search(chunk)
    if also:
        siblings[a["url"]] = [{"url": u, "source_name": s, "title": html_mod.unescape(t)}
                              for u, s, t in ALSO_LINK_RE.findall(also.group(1))]
    return a


def _items(block: str, tag_open: str, tag_close: str, siblings: dict) -> list[dict]:
    out = []
    for chunk in block.split(tag_open)[1:]:
        a = _article(chunk.split(tag_close)[0], siblings)
        if a:
            out.append(a)
    return out


def parse_homepage(page: str) -> dict:
    """The layout, Pulse and labels the homepage was rendered from."""
    siblings: dict = {}
    layout: dict = {"lead": None, "subleads": [], "board": [], "worth_your_time": [], "debate": [],
                    "watch_listen": [], "pinned_video": None, "research": [], "siblings": siblings}
    topic_map: dict = {}

    front = _between(page, '<section class="cc-front', "</section>")
    lead_html = _between(front, '<article class="cc-lead"', "</article>")
    if lead_html:
        lead = _article(lead_html, siblings)
        preview = re.search(r'<p class="cc-lead-preview">(.*?)</p>', lead_html, re.S)
        if preview:
            lead["summary"] = preview.group(1)
        topic = re.search(r'<a href="/topics/([^/"]+)/" class="cc-topic-link">More on (.*?) &rarr;</a>', lead_html)
        if topic:
            topic_map[lead["url"]] = {"slug": topic.group(1), "name": topic.group(2)}
        layout["lead"] = lead
        layout["subleads"] = _items(front, '<article class="cc-sublead"', "</article>", siblings)

    daily_summary = None
    pulse = _between(front, '<aside class="cc-pulse"', "</aside>")
    if pulse:
        subject = re.search(r'<h2 class="cc-pulse-title">(.*?)</h2>', pulse, re.S)
        body = _between(pulse, '<div class="cc-pulse-body">', "</div>")
        slug = re.search(r'href="/archive/(\d{4}-\d{2}-\d{2})/#daily-pulse"', pulse)
        daily_summary = {"subject": subject.group(1) if subject else "",
                         "paragraphs_html": re.findall(r"<p>(.*?)</p>", body, re.S),
                         "slug": slug.group(1) if slug else ""}

    for m in re.finditer(r'<section class="cc-sec cc-sec-(\w+)" aria-labelledby="s-\1">\s*'
                         r'<h2 id="s-\1" class="cc-tape[^"]*">(.*?)</h2>(.*?)</section>', page, re.S):
        if m.group(1) == "wide":
            continue
        layout["board"].append({"key": m.group(1), "label": html_mod.unescape(m.group(2)),
                                "articles": _items(m.group(3), '<li class="cc-board-item"', "</li>", siblings)})

    wyt = _between(page, '<section class="cc-sec cc-wyt"', "</section>")
    for chunk in wyt.split('<li class="cc-wyt-item"')[1:]:
        chunk = chunk.split("</li>")[0]
        a = _article(chunk, siblings)
        note = re.search(r'<p class="cc-note">(.*?)</p>', chunk, re.S)
        if note:
            a["summary"] = note.group(1)
        layout["worth_your_time"].append(a)

    debate = _between(page, '<section class="cc-sec cc-sec-wide cc-debate"', "</section>")
    for pair in debate.split('<div class="cc-debate-pair">')[1:]:
        topic = re.search(r'<div class="cc-debate-topic">(.*?)</div>', pair, re.S)
        labels = re.findall(r'<div class="cc-debate-side-label">(.*?)</div>', pair, re.S)
        sides = [_article(c, siblings) for c in pair.split('<div class="cc-debate-card')[1:3]]
        if len(sides) == 2 and all(sides) and len(labels) >= 2:
            layout["debate"].append({"topic": topic.group(1) if topic else "", "label_a": labels[0],
                                     "label_b": labels[1], "a": sides[0], "b": sides[1]})

    watch = _between(page, '<section class="cc-sec cc-sec-wide cc-wl"', "</section>")
    pinned = _between(watch, '<div class="cc-wl-pinned">', '<ul class="cc-wl-list">')
    if pinned:
        link = re.search(r'<a class="cc-video-title" href="([^"]*)"[^>]*data-src="([^"]*)">(.*?)</a>', pinned, re.S)
        fmt = re.search(r'<div class="cc-fmt">.*? video(?: &middot; (.*?))?</div>', pinned, re.S)
        img = re.search(r'<img src="([^"]*)"', pinned)
        more = re.search(r'<a class="cc-more" href="/topics/([^/"]+)/">More on (.*?)</a>', pinned)
        layout["pinned_video"] = {
            "url": link.group(1), "source_name": link.group(2), "title": link.group(3),
            "thumbnail": img.group(1) if img else "", "duration_display": (fmt.group(1) or "") if fmt else "",
            "topic_slug": more.group(1) if more else "", "topic_name": more.group(2) if more else ""}
    for chunk in watch.split('<li class="cc-wl-item">')[1:]:
        chunk = chunk.split("</li>")[0]
        a = _article(chunk, siblings)
        fmt = re.search(r'<div class="cc-fmt">(Video|Podcast)(?: &middot; (.*?))?</div>', chunk, re.S)
        a["media_format"] = "video" if fmt and fmt.group(1) == "Video" else "podcast"
        a["duration_display"] = (fmt.group(2) or "") if fmt else ""
        layout["watch_listen"].append(a)

    research = _between(page, '<section class="cc-sec cc-research"', "</section>")
    for m in re.finditer(r'<a href="([^"]*)" class="cc-hl"[^>]*data-pos="research" data-src="([^"]*)">(.*?)</a>',
                         research, re.S):
        layout["research"].append({"url": m.group(1), "source_name": m.group(2), "title": m.group(3)})

    dateline = re.search(r'<div class="cc-dateline">\s*<span>(.*?)</span>\s*'
                         r'<span class="cc-strip-updated">(.*?)</span>', page, re.S)
    return {"layout": layout, "daily_summary": daily_summary, "article_topic_map": topic_map,
            "dateline": dateline.group(1).strip() if dateline else "",
            "updated": dateline.group(2).strip() if dateline else ""}


# ── The digest's own sections, read from the digest page on disk ────────────

def _old_article(chunk: str, title_class: str) -> dict | None:
    """An article from the pre-redesign digest markup (inline onclick tracking)."""
    m = re.search(r'<a\b[^>]*class="%s"[^>]*>(.*?)</a>' % re.escape(title_class), chunk, re.S)
    href = re.search(r'href="([^"]*)"', m.group(0)) if m else None
    if not m or not href:
        return None
    source = re.search(r"'article_source':'([^']*)'", m.group(0))
    a = {"url": href.group(1), "title": m.group(1).strip(), "original_title": m.group(1).strip(),
         "source_name": source.group(1) if source else ""}
    meta = chunk[m.end():]
    names = NAME_RE.findall(meta)
    if names:
        a["author"] = ", ".join(names)
    pub = PUB_RE.search(meta)
    if pub:
        a["published_display"] = pub.group(1)
    return a


def _new_article(chunk: str) -> dict | None:
    a = _article(chunk, {})
    if a:
        a["original_title"] = a.pop("rewritten_title")
    return a


def parse_digest_extras(page: str) -> dict:
    """Featured topic cards and yesterday's list from a digest page, in either
    the old markup or the current one."""
    topics = []
    featured = _between(page, '<section class="cc-featured"', "</section>")
    for card in featured.split('<article class="cc-featured-card">')[1:]:
        card = card.split("</article>")[0]
        slug = re.search(r'href="/topics/([^/"]+)/"', card)
        name = re.search(r'class="cc-featured-name">(.*?)</(?:div|h3)>', card, re.S)
        cat = re.search(r'<div class="cc-featured-cat">(.*?)</div>', card, re.S)
        hook = re.search(r'<p class="cc-featured-hook">(.*?)</p>', card, re.S)
        if not slug or not name:
            continue
        arts = []
        for chunk in card.split('<div class="cc-featured-article">')[1:]:
            a = _old_article(chunk, "cc-featured-article-title") or _new_article(chunk)
            if a:
                arts.append(a)
        text = lambda m: html_mod.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
        topics.append({"slug": slug.group(1), "name": text(name), "category": text(cat),
                       "hook": hook.group(1).strip() if hook else "",
                       "summary": hook.group(1).strip() if hook else "", "articles": arts})

    yesterday = []
    block = _between(page, 'cc-yesterday"', "</section>")
    if 'class="cc-yesterday-item"' in block:
        for chunk in block.split('<li class="cc-yesterday-item">')[1:]:
            a = _new_article(chunk.split("</li>")[0])
            if a:
                yesterday.append(a)
    else:
        for chunk in re.split(r'<article class="cc-headline-(?:lead|item)">', block)[1:]:
            chunk = chunk.split("</article>")[0]
            a = _old_article(chunk, "cc-headline-lead-title") or _old_article(chunk, "cc-headline-title")
            if a:
                yesterday.append(a)
    return {"featured_topics": topics, "yesterday": yesterday}


# ── Rendering ───────────────────────────────────────────────────────────────

def make_env():
    """The same Jinja environment frontend.render_html() builds."""
    import frontend
    from curator.original_titles import byline_title
    from frontend.bylines import register_filters
    from jinja2 import Environment, FileSystemLoader

    def strip_html(value):
        if not value:
            return ""
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(value))).strip()

    env = Environment(loader=FileSystemLoader(str(frontend.TEMPLATE_DIR)))
    env.tests["contains"] = lambda value, item: item in (value or [])
    env.filters["strip_html"] = strip_html
    env.filters["article_anchor"] = lambda url: "a" + hashlib.md5((url or "").encode()).hexdigest()[:8]
    env.filters["format_author_links"] = frontend.format_author_links
    register_filters(env)
    env.filters["pub_title"] = byline_title
    return env


EDITION_START = "<!-- LEAD + DAILY PULSE -->"
EDITION_END = "<!-- Subscribe -->"
SIGNUP_BAND_RE = re.compile(r"<!-- SIGNUP BAND.*?</section>", re.S)


def edition_region(page: str) -> str:
    """Lead and Pulse through the board, without the signup band (its copy
    differs by page on purpose) and without blank-line differences."""
    region = SIGNUP_BAND_RE.sub("", _between(page, EDITION_START, EDITION_END))
    return "\n".join(line.rstrip() for line in region.split("\n") if line.strip())


def verify_against_homepage(env, parsed: dict, home_page: str, today: date) -> list[str]:
    """Render the homepage template from the recovered layout; its edition
    sections must equal the published homepage line for line."""
    import frontend
    from frontend.layout import HOMEPAGE_PER_SECTION, YOUTUBE_SUBSCRIBE_URL
    rendered = env.get_template("template.html").render(
        layout=parsed["layout"], daily_summary=parsed["daily_summary"],
        article_topic_map=parsed["article_topic_map"], per_section=HOMEPAGE_PER_SECTION,
        youtube_subscribe_url=YOUTUBE_SUBSCRIBE_URL, updated_label=parsed["updated"],
        date=today.strftime("%B %-d, %Y"), weekday=today.strftime("%A"), today_iso=today.isoformat(),
        voices_by_name=frontend.load_voices_by_name())
    want = edition_region(home_page).split("\n")
    got = edition_region(rendered).split("\n")
    problems = [f"line {i + 1}:\n  homepage: {w.strip()[:160]}\n  rebuilt:  {g.strip()[:160]}"
                for i, (w, g) in enumerate(zip(want, got)) if w != g]
    if len(want) != len(got):
        problems.append(f"{len(want)} lines on the homepage, {len(got)} rebuilt")
    return problems


def featured_deep_dives(page: str) -> str:
    """Apply scripts/inject_featured_deep_dives.py to one page (same picks:
    the script seeds its choice with today's date)."""
    import inject_featured_deep_dives as fdd
    topics = fdd.collect_topics()
    rng = random.Random(int(date.today().strftime("%Y%m%d")))
    chosen = fdd.pick(topics, fdd.N_TOPICS, rng)
    voices = fdd.pick(fdd.collect_voices(), fdd.N_VOICES, rng)
    return fdd.inject(page, fdd.build_block(chosen, voices, total_topics=len(topics)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write docs/digest/index.html (default: dry run)")
    args = ap.parse_args(argv)

    import frontend
    today = date.today()
    home_page = HOME.read_text(encoding="utf-8")
    parsed = parse_homepage(home_page)
    if today.strftime("%B %-d, %Y") not in parsed["dateline"]:
        print(f"docs/index.html is dated '{parsed['dateline']}', not today ({today.isoformat()}). "
              "Run this on the day of the edition.", file=sys.stderr)
        return 1

    env = make_env()
    problems = verify_against_homepage(env, parsed, home_page, today)
    if problems:
        print("The layout read from docs/index.html does not render back to the same page:", file=sys.stderr)
        for p in problems[:10]:
            print(" ", p, file=sys.stderr)
        return 1

    extras = parse_digest_extras(DIGEST.read_text(encoding="utf-8")) if DIGEST.exists() else {
        "featured_topics": [], "yesterday": []}
    layout = parsed["layout"]
    print(f"Lead: {(layout['lead'] or {}).get('rewritten_title')}")
    print(f"Subleads: {len(layout['subleads'])}; board: "
          f"{ {c['key']: len(c['articles']) for c in layout['board']} }; "
          f"Worth Your Time: {len(layout['worth_your_time'])}; debate pairs: {len(layout['debate'])}; "
          f"Watch and Listen: {len(layout['watch_listen'])}"
          f"{' + pinned video' if layout['pinned_video'] else ''}; research: {len(layout['research'])}")
    print(f"Daily Pulse: {'yes' if parsed['daily_summary'] else 'no'}; {parsed['updated']}")
    print(f"Featured topics: {[t['slug'] for t in extras['featured_topics']]}; "
          f"yesterday's list: {len(extras['yesterday'])}")
    print("Homepage check: the recovered layout renders the homepage's edition sections exactly.")
    if not args.write:
        print("Dry run. Pass --write to rebuild docs/digest/index.html.")
        return 0

    frontend.render_digest_page([], env, featured_topics=extras["featured_topics"],
                                yesterday_articles=extras["yesterday"], layout=layout,
                                daily_summary=parsed["daily_summary"],
                                article_topic_map=parsed["article_topic_map"], updated=parsed["updated"])
    page = featured_deep_dives(DIGEST.read_text(encoding="utf-8"))
    DIGEST.write_text(page, encoding="utf-8")
    print("Applied the Featured deep dives block (scripts/inject_featured_deep_dives.py).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
