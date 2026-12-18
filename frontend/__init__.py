"""
frontend package — renders the HTML digest from the Jinja2 template.
"""

from pathlib import Path
from datetime import date
from jinja2 import Environment, FileSystemLoader

from curator.author_names import split_authors, voice_slug
from curator.original_titles import article_original_title, byline_title
from frontend.a11y_css import A11Y_BLOCK
from frontend.archive_sections import archive_sections, render_sections
from frontend.bylines import byline_author, register_filters as register_byline_filters
from frontend.edition_head import apply_edition_head
from frontend.favicon import FAVICON_LINKS
from frontend.pulse_block import daily_index_stub, daily_redirect_stub, page_has_pulse, render_pulse_block
from frontend.site_skin import SUPPORTING_LINE, TAGLINE, apply_chrome
import hashlib
import json
import re

TEMPLATE_DIR = Path(__file__).parent
DOCS_DIR = Path(__file__).parent.parent / "docs"
OUTPUT_HTML = DOCS_DIR / "index.html"
DAILY_DIR = DOCS_DIR / "daily"
ARCHIVE_DIR = DOCS_DIR / "archive"
DIGEST_DIR = DOCS_DIR / "digest"
VOICES_DIR = DOCS_DIR / "voices"
SITEMAP_PATH = DOCS_DIR / "sitemap.xml"
SITEMAP_DIR = DOCS_DIR  # per-section sitemap files live alongside sitemap.xml
RESEARCH_ARTICLES_PATH = DOCS_DIR / "research_articles.json"

# Sources whose articles always qualify for the Research & Data section
# regardless of tagging (in addition to any article tagged "data")
RESEARCH_SOURCES = {"Ryan Burge", "Pew Research", "Barna Group", "Lifeway Research", "Ed Stetzer"}
RESEARCH_MAX = 3          # max slots in the section
RESEARCH_MAX_AGE_DAYS = 60  # articles older than this are retired from the section


def load_research_articles() -> list[dict]:
    """Load the persistent Research & Data article list from docs/research_articles.json."""
    if not RESEARCH_ARTICLES_PATH.exists():
        return []
    try:
        return json.loads(RESEARCH_ARTICLES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def format_author_links(author_str: str, voices: dict, css_class: str = "cc-author-link") -> str:
    """Split a multi-author string and hyperlink each name that has a voice page.

    Splits on commas, semicolons, and the word ' and ' (case-insensitive);
    a suffix stays with its name ("R. Albert Mohler, Jr." is one writer,
    shown as "R. Albert Mohler Jr."; see curator/author_names.py).
    Linked authors render as <a class={css_class}><strong>Name</strong></a>;
    unlinked authors render as <span class={css_class}><strong>Name</strong></span>
    so per-location styling (color, weight) flows through regardless of voice match.
    Authors are joined with ', '.
    """
    if not author_str:
        return ""
    linked = []
    for name in split_authors(author_str):
        slug = voice_slug(name, voices)
        if slug:
            linked.append(f'<a href="/voices/{slug}/" class="{css_class}"><strong>{name}</strong></a>')
        else:
            linked.append(f'<span class="{css_class}"><strong>{name}</strong></span>')
    return ", ".join(linked)


def load_voices_by_name() -> dict:
    """Return a {lowercase_name: slug} dict from docs/voices_data.json for author cross-linking."""
    voices_path = DOCS_DIR / "voices_data.json"
    if not voices_path.exists():
        return {}
    try:
        voices = json.loads(voices_path.read_text(encoding="utf-8"))
        by_name = {v["name"].lower(): v["slug"] for v in voices if "name" in v and "slug" in v}
    except Exception:
        return {}
    # Merged duplicates (scripts/merge_duplicate_voices.py): a byline under the
    # old name ("Carl R. Trueman") links to the surviving page, not the stub.
    # Retired posting accounts ("to": "", scripts/retire_posting_accounts.py)
    # are never linked.
    redirects_path = Path(__file__).parent / "voices_redirects.json"
    retired: set = set()
    if redirects_path.exists():
        try:
            for r in json.loads(redirects_path.read_text(encoding="utf-8")).values():
                if r.get("name") and not r.get("to"):
                    by_name.pop(r["name"].lower(), None)
                    retired.add(r["name"].lower())
                elif r.get("name"):
                    by_name.setdefault(r["name"].lower(), r["to"])
        except Exception:
            pass
    # A page named with a suffix ("R. Albert Mohler Jr.") also answers to the
    # bare name ("R. Albert Mohler"), unless that name is its own page, a
    # merged name or a retired one (Dec 4 2026).
    from curator.author_names import base_name
    for name, slug in list(by_name.items()):
        bare = base_name(name).lower()
        if bare and bare != name and bare not in retired:
            by_name.setdefault(bare, slug)
    return by_name


def update_research_articles(new_articles: list[dict]) -> list[dict]:
    """Merge today's data/research articles into the persistent store.

    - Qualifies: articles tagged 'data' OR from a RESEARCH_SOURCES source.
    - New qualifying articles are prepended (most recent first).
    - Duplicates (by URL) are removed, keeping the newer occurrence.
    - Articles older than RESEARCH_MAX_AGE_DAYS are retired.
    - Result is capped at RESEARCH_MAX entries and saved back to disk.
    Returns the updated list.
    """
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime

    def article_age_days(a: dict) -> float:
        pub = a.get("published", "")
        if not pub:
            return 0.0
        try:
            dt = parsedate_to_datetime(pub)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - dt).total_seconds() / 86400
        except Exception:
            return 0.0

    # Identify qualifying articles from today's scored pool
    qualifying = [
        a for a in new_articles
        if "data" in (a.get("tags") or [])
        or a.get("source_name", "") in RESEARCH_SOURCES
    ]

    # Load existing store
    existing = load_research_articles()

    # Build merged list: new first, then existing; dedupe by URL
    merged = qualifying + existing
    seen_urls: set = set()
    deduped = []
    for a in merged:
        url = a.get("url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            deduped.append(a)

    # Retire articles that are too old
    fresh = [a for a in deduped if article_age_days(a) <= RESEARCH_MAX_AGE_DAYS]

    # Cap at max slots
    result = fresh[:RESEARCH_MAX]

    RESEARCH_ARTICLES_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    added = len([a for a in qualifying if a.get("url") not in {e.get("url") for e in existing}])
    if added:
        print(f"  Research & Data: added {added} new article(s), section now has {len(result)} item(s).")
    else:
        print(f"  Research & Data: no new articles today, keeping {len(result)} existing item(s).")
    return result


def render_html(articles: list[dict], pairings: list[dict], yesterday_articles: list[dict] = None,
                daily_summary: dict = None, research_articles: list[dict] = None,
                media_items: list[dict] = None):
    """Render index.html from template.html using Jinja2.

    Returns the homepage layout dict (frontend/layout.py) so the caller can
    log which picks were shown.
    """
    from frontend.topic_matcher import match_topics
    from curator.topic_classifier import classify_articles, compute_featured_topics
    from frontend.topics_data import TOPICS, TOPICS_BY_CATEGORY, CATEGORIES
    from frontend.hub_links import all_topics_html

    def strip_html(value):
        """Strip HTML tags and collapse whitespace for use in templates."""
        if not value:
            return ""
        clean = re.sub(r'<[^>]+>', '', str(value))
        return re.sub(r'\s+', ' ', clean).strip()

    def article_anchor(url: str) -> str:
        """Convert an article URL into a stable 9-char HTML id (letter prefix + 8 hex chars)."""
        return "a" + hashlib.md5((url or "").encode()).hexdigest()[:8]

    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    env.tests['contains'] = lambda value, item: item in (value or [])
    env.filters['strip_html'] = strip_html
    env.filters['article_anchor'] = article_anchor
    env.filters['format_author_links'] = format_author_links
    register_byline_filters(env)
    env.filters['pub_title'] = byline_title
    template = env.get_template("template.html")

    # Build simplified pairings for the template
    template_pairings = [
        {
            "topic": p["topic"],
            "point_title": p["point"].get("rewritten_title") or p["point"]["title"],
            "point_url": p["point"]["url"],
            "counterpoint_title": p["counterpoint"].get("rewritten_title") or p["counterpoint"]["title"],
            "counterpoint_url": p["counterpoint"]["url"],
        }
        for p in pairings
    ]

    # Match today's articles and themes to relevant deep-dive topic pages (legacy sidebar)
    matched_topics = match_topics(articles, daily_summary)
    if matched_topics:
        labels = ", ".join(t["label"] for t in matched_topics)
        print(f"  Topic matcher: surfacing '{labels}'")

    # Classify articles against the 36 debate topics → compute featured topics for homepage
    classify_articles(articles)
    featured_topics = compute_featured_topics(articles, top_n=3)
    if featured_topics:
        labels = ", ".join(t["name"] for t in featured_topics)
        print(f"  Featured debates today: {labels}")

    # Build article URL → primary topic lookup so the template can show "More on X" for any article
    from frontend.topics_data import TOPICS_BY_SLUG
    article_topic_map = {}
    for article in articles:
        for slug in article.get("debate_topics", []):
            if slug in TOPICS_BY_SLUG:
                topic = TOPICS_BY_SLUG[slug]
                article_topic_map[article["url"]] = {"slug": slug, "name": topic["name"]}
                break  # use first matched topic only

    # Persist today's featured topics so the email sender can use them (and look up yesterday's)
    _save_featured_topic_log(featured_topics)

    # Homepage v2 (P1 Wave 2): lead + subleads, three-column board, debate,
    # Worth Your Time and Research & Data, all picked in frontend/layout.py.
    from frontend.layout import (FOOTER_TOPIC_SLUGS, HOMEPAGE_PER_SECTION, HOMEPAGE_TOPIC_SLUGS,
                                 YOUTUBE_SUBSCRIBE_URL, build_homepage_layout, homepage_topics,
                                 outbound_urls, pulse_line, updated_label)
    from frontend.site_stats import site_stats
    layout = build_homepage_layout(articles, pairings, research_articles or load_research_articles(),
                                   media_items=media_items, daily_summary=daily_summary)
    if layout["lead"]:
        print(f"  Lead: {layout['lead'].get('source_name')}; board columns: "
              f"{ {c['key']: len(c['articles']) for c in layout['board']} }; "
              f"debate pairs: {len(layout['debate'])}")
    if layout["worth_your_time"]:
        print(f"  Worth Your Time: {[a.get('source_name') for a in layout['worth_your_time']]}")
    if layout["watch_listen"]:
        print(f"  Watch and Listen: {[a.get('source_name') for a in layout['watch_listen']]}")
    print(f"  Homepage outbound article links: {len(outbound_urls(layout))}")

    # Compute recent archive dates for the homepage archive list
    archive_dates = []
    if ARCHIVE_DIR.exists():
        for day_dir in sorted(ARCHIVE_DIR.iterdir(), reverse=True):
            if day_dir.is_dir() and (day_dir / "index.html").exists():
                try:
                    d = date.fromisoformat(day_dir.name)
                    archive_dates.append({
                        "iso": day_dir.name,
                        "display": d.strftime("%B %-d, %Y"),
                    })
                except ValueError:
                    pass
        archive_dates = archive_dates[:20]

    shown_updated = updated_label()
    html = template.render(
        articles=articles,
        pairings=template_pairings,
        yesterday_articles=yesterday_articles or [],
        date=date.today().strftime("%B %-d, %Y"),
        weekday=date.today().strftime("%A"),
        today_iso=date.today().isoformat(),
        per_section=HOMEPAGE_PER_SECTION,
        home_topics=homepage_topics(HOMEPAGE_TOPIC_SLUGS),
        footer_topics=homepage_topics(FOOTER_TOPIC_SLUGS),
        all_topics_block=all_topics_html(),
        youtube_subscribe_url=YOUTUBE_SUBSCRIBE_URL,
        daily_summary=daily_summary,
        research_articles=research_articles or load_research_articles(),
        matched_topics=matched_topics,
        featured_topics=featured_topics,
        layout=layout,
        pulse_line=pulse_line(daily_summary),
        updated_label=shown_updated,
        article_topic_map=article_topic_map,
        all_topics=TOPICS,
        topics_by_category=TOPICS_BY_CATEGORY,
        categories=CATEGORIES,
        archive_dates=archive_dates,
        voices_by_name=load_voices_by_name(),
        stats=site_stats(),
    )

    with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"  Rendered HTML to {OUTPUT_HTML}")

    # /daily/YYYY-MM-DD/ is a redirect stub: the Pulse is printed on the day's
    # edition page (render_archive_page below).
    if daily_summary:
        render_daily_page(daily_summary, env, matched_topics=matched_topics)

    # Render the daily digest page (/digest/)
    # Same layout, Pulse and "Updated" label as the homepage just rendered.
    render_digest_page(articles, env, featured_topics=featured_topics, yesterday_articles=yesterday_articles,
                       layout=layout, daily_summary=daily_summary, article_topic_map=article_topic_map,
                       updated=shown_updated)

    # Render the daily archive snapshot and update the archive index
    render_archive_page(articles, template_pairings, env, yesterday_articles=yesterday_articles or [],
                        layout=layout, daily_summary=daily_summary, matched_topics=matched_topics)
    render_archive_index(env)

    # Regenerate the sitemaps (the day's edition page is in sitemap-archive.xml)
    regenerate_sitemap()

    return layout


FEATURED_TOPIC_LOG_PATH = DOCS_DIR / "featured_topic_log.json"


def _save_featured_topic_log(featured_topics: list):
    """Persist today's featured topics to docs/featured_topic_log.json, keeping 30 days."""
    today_iso = date.today().isoformat()

    log = {}
    if FEATURED_TOPIC_LOG_PATH.exists():
        try:
            log = json.loads(FEATURED_TOPIC_LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            log = {}

    # Store only the fields the email sender needs (strip heavy article data to just title/url/source/summary)
    def _slim_articles(articles):
        def _plain(text):
            """Strip HTML tags and collapse whitespace."""
            if not text:
                return ""
            clean = re.sub(r'<[^>]+>', '', str(text))
            return re.sub(r'\s+', ' ', clean).strip()

        return [
            {
                "title": a.get("rewritten_title") or a.get("title", ""),
                "url": a.get("url", ""),
                "source_name": a.get("source_name", ""),
                "author": a.get("author", ""),
                "summary": _plain(a.get("summary", "")),
            }
            for a in (articles or [])[:2]
        ]

    log[today_iso] = [
        {
            "slug": t["slug"],
            "name": t["name"],
            "hook": t["hook"],
            "category": t["category"],
            "articles": _slim_articles(t.get("articles", [])),
        }
        for t in (featured_topics or [])
    ]

    # Prune entries older than 30 days
    cutoff = (date.today().replace(day=1)).isoformat()  # rough cutoff
    from datetime import timedelta
    cutoff_iso = (date.today() - timedelta(days=30)).isoformat()
    log = {k: v for k, v in log.items() if k >= cutoff_iso}

    FEATURED_TOPIC_LOG_PATH.write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _slug_to_display(slug: str) -> str:
    """Convert a YYYY-MM-DD slug to a human-readable date string."""
    try:
        return date.fromisoformat(slug).strftime("%B %-d, %Y")
    except ValueError:
        return slug


def render_daily_page(daily_summary: dict, env: Environment = None, matched_topics: list = None):
    """Write the redirect stub at docs/daily/YYYY-MM-DD/index.html.

    Until Dec 3 2026 this was a second full page holding the Pulse. The Pulse
    now sits at the top of the day's edition page, /archive/YYYY-MM-DD/
    (render_archive_page), and the old address only points there: meta
    refresh, canonical link and a visible link (frontend/pulse_block.py).
    """
    slug = daily_summary["slug"]
    page_dir = DAILY_DIR / slug
    page_dir.mkdir(parents=True, exist_ok=True)
    output_path = page_dir / "index.html"
    has_pulse = bool(daily_summary.get("paragraphs_html")) and not daily_summary.get("fallback")
    output_path.write_text(daily_redirect_stub(slug, pulse=has_pulse), encoding="utf-8")
    print(f"  Wrote daily redirect stub to {output_path}")
    # /daily/ itself sends the reader to Past editions, so the old section
    # address never 404s.
    index_path = DAILY_DIR / "index.html"
    if not index_path.exists() or index_path.read_text(encoding="utf-8") != daily_index_stub():
        index_path.write_text(daily_index_stub(), encoding="utf-8")


def edition_has_pulse(day_iso: str) -> bool:
    """True when the day's published edition page carries a Daily Pulse."""
    path = ARCHIVE_DIR / day_iso / "index.html"
    try:
        return page_has_pulse(path.read_text(encoding="utf-8"))
    except OSError:
        return False


# The block archive_day_nav() writes (with the Daily Pulse link it carried
# until the Pulse moved onto the page itself), or the older cc-archive-nav
# block (which may hold a nested Daily Pulse div).
DAY_NAV_RE = re.compile(
    r'<div class="cc-digest-nav">.*?</div>(?:\s*<p class="cc-archive-nav-pulse">.*?</p>)?'
    r'|<div class="cc-archive-nav">(?:(?!<div).)*?(?:<div class="cc-archive-nav-pulse">.*?</div>\s*)?</div>',
    re.DOTALL)


def archive_day_nav(day_iso: str, prev_iso: str | None, next_iso: str | None) -> str:
    """Previous day / all past editions / next day."""
    def link(iso, arrow_left):
        if not iso:
            return "<span></span>"
        label = _slug_to_display(iso)
        text = f"&larr; {label}" if arrow_left else f"{label} &rarr;"
        return f'<a href="/archive/{iso}/">{text}</a>'

    return ('<div class="cc-digest-nav">\n'
            f'    {link(prev_iso, True)}\n'
            '    <a href="/archive/">All past editions</a>\n'
            f'    {link(next_iso, False)}\n'
            '  </div>')


def archive_day_isos() -> list[str]:
    """Every published archive day, oldest first."""
    out = []
    for p in ARCHIVE_DIR.iterdir() if ARCHIVE_DIR.exists() else []:
        if p.is_dir() and (p / "index.html").exists():
            try:
                date.fromisoformat(p.name)
            except ValueError:
                continue
            out.append(p.name)
    return sorted(out)


def refresh_archive_day_nav(day_iso: str, days: list[str] | None = None, write: bool = True) -> bool:
    """Rewrite one published archive page's day nav in place. True if it changed.

    Only the nav block is touched. A page with no nav block is left alone.
    """
    days = days if days is not None else archive_day_isos()
    path = ARCHIVE_DIR / day_iso / "index.html"
    if day_iso not in days or not path.exists():
        return False
    i = days.index(day_iso)
    nav = archive_day_nav(day_iso, days[i - 1] if i else None,
                          days[i + 1] if i + 1 < len(days) else None)
    content = path.read_text(encoding="utf-8")
    new = DAY_NAV_RE.sub(lambda m: nav, content, count=1)
    if new == content:
        return False
    if write:
        path.write_text(new, encoding="utf-8")
    return True


def render_archive_page(articles: list[dict], pairings: list[dict], env: Environment,
                        yesterday_articles: list[dict] = None, layout: dict = None,
                        daily_summary: dict = None, matched_topics: list = None):
    """Render the day's edition page to docs/archive/YYYY-MM-DD/index.html.

    One page per day: the full Daily Pulse (``daily_summary``, the same dict
    the homepage and email use) at ``#daily-pulse``, then the board. A day
    with no Pulse prints the board only. ``layout`` is the homepage layout:
    each of its sections becomes an anchored list here, which is where the
    homepage More links land.
    """
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    # Top 10 of today's non-world-news articles by final_score
    today_top = sorted(
        [a for a in articles if a.get("source_type") != "world_news"],
        key=lambda a: a.get("final_score", a.get("score", 0)), reverse=True
    )[:10]

    # Top 10 of yesterday's articles (passed in from caller)
    yesterday_top = sorted(
        [a for a in (yesterday_articles or []) if a.get("source_type") != "world_news"],
        key=lambda a: a.get("final_score", a.get("score", 0)), reverse=True
    )[:10]

    today = date.today()
    date_iso = today.isoformat()                          # e.g. "2026-03-22"
    date_display = today.strftime("%B %-d, %Y")           # e.g. "March 22, 2026"

    # Determine prev date: most recent archive day strictly before today
    existing = sorted(
        [p.name for p in ARCHIVE_DIR.iterdir()
         if p.is_dir() and (p / "index.html").exists() and p.name < date_iso]
    )

    prev_date_iso = existing[-1] if existing else None
    prev_date_display = None
    if prev_date_iso:
        try:
            prev_date_display = date.fromisoformat(prev_date_iso).strftime("%B %-d, %Y")
        except ValueError:
            prev_date_iso = None

    # The day's full Pulse. The email's one-line fallback is not a Pulse.
    summary = daily_summary if daily_summary and not daily_summary.get("fallback") else {}
    pulse_html = render_pulse_block(summary.get("paragraphs_html"), date_iso,
                                    related_days=summary.get("related_days"),
                                    matched_topics=matched_topics)

    voices_by_name = load_voices_by_name()
    template = env.get_template("archive_template.html")
    html = template.render(
        articles=today_top,
        yesterday_articles=yesterday_top,
        pairings=pairings,
        date_iso=date_iso,
        date_display=date_display,
        prev_date_iso=prev_date_iso,
        prev_date_display=prev_date_display,
        next_date_iso=None,
        next_date_display=None,
        pulse_html=pulse_html,
        voices_by_name=voices_by_name,
        sections_html=render_sections(archive_sections(layout), voices_by_name, pulse=bool(pulse_html)),
        day_nav_html=archive_day_nav(date_iso, prev_date_iso, None),
    )

    page_dir = ARCHIVE_DIR / date_iso
    page_dir.mkdir(parents=True, exist_ok=True)
    output_path = page_dir / "index.html"
    with open(output_path, "w", encoding="utf-8") as f:
        # Title and description come from the finished page: the Pulse's topic
        # and first sentence, or the lead headline on a board only day.
        f.write(apply_edition_head(apply_chrome(html), date_iso))
    print(f"  Rendered archive page to {output_path}")

    # Write slim metadata for the search/filter index
    _write_archive_meta(page_dir, articles)

    # Back-patch: update the previous day's page so its "next" link points to today
    if prev_date_iso:
        _patch_archive_next_link(prev_date_iso, date_iso, date_display, env, articles, pairings)


def render_digest_page(articles: list[dict], env: Environment,
                       featured_topics: list = None,
                       yesterday_articles: list = None,
                       layout: dict = None,
                       daily_summary: dict = None,
                       article_topic_map: dict = None,
                       updated: str = None):
    """Render the Daily Digest page to docs/digest/index.html.

    /digest/ is today's edition under its own address: the same Lead, Daily
    Pulse, signup band and board as the homepage, from the same ``layout``
    (frontend/layout.py) and ``daily_summary`` that render_html() gives the
    homepage template. Below the edition it keeps two things of its own: the
    featured topic cards and yesterday's top reads. A day with no Pulse or no
    Lead degrades the way the homepage does; with no ``layout`` at all (an old
    caller) the edition sections are left out.

    ``updated`` is the header's "Updated H:MM AM ET" label; it defaults to the
    render time. ``articles`` is kept for callers and is not read: the board
    comes from ``layout``.
    """
    from frontend.layout import HOMEPAGE_PER_SECTION, YOUTUBE_SUBSCRIBE_URL, updated_label

    DIGEST_DIR.mkdir(parents=True, exist_ok=True)

    today = date.today()
    today_iso = today.isoformat()

    # Top 10 yesterday articles by score
    yesterday_top10 = sorted(
        [a for a in (yesterday_articles or []) if a.get("source_type") != "world_news"],
        key=lambda a: a.get("final_score", a.get("score", 0)), reverse=True
    )[:10]

    template = env.get_template("digest_template.html")
    html = template.render(
        layout=layout or {},
        daily_summary=daily_summary,
        article_topic_map=article_topic_map or {},
        per_section=HOMEPAGE_PER_SECTION,
        youtube_subscribe_url=YOUTUBE_SUBSCRIBE_URL,
        updated_label=updated or updated_label(),
        yesterday_articles=yesterday_top10,
        yesterday_iso=_previous_edition_iso(today_iso),
        date=today.strftime("%B %-d, %Y"),
        weekday=today.strftime("%A"),
        iso_date=today_iso,
        featured_topics=featured_topics or [],
        voices_by_name=load_voices_by_name(),
    )

    output_path = DIGEST_DIR / "index.html"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(apply_chrome(html))
    print(f"  Rendered digest page to {output_path}")


def _previous_edition_iso(today_iso: str) -> str:
    """The newest published edition day before ``today_iso``; "" when none."""
    if not ARCHIVE_DIR.exists():
        return ""
    days = [d.name for d in ARCHIVE_DIR.iterdir()
            if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)
            and d.name < today_iso and (d / "index.html").exists()]
    return max(days, default="")


def _split_author_names(author_str: str) -> list[str]:
    """Split a multi-author byline (commas, semicolons, ' and ') into clean individual names."""
    return split_authors(author_str)


def _write_archive_meta(page_dir: Path, articles: list[dict]):
    """Write a slim meta.json alongside the archive page for the filter index."""
    non_world = [a for a in articles if a.get("source_type") != "world_news"]

    article_data = []
    for a in non_world:
        if not a.get("url"):
            continue
        auth_str = byline_author(a)  # an eponymous independent keeps the writer
        article_data.append({
            "title":   a.get("rewritten_title") or a.get("title", ""),
            "original_title": article_original_title(a),
            "url":     a.get("url", ""),
            "author":  auth_str,
            "authors": _split_author_names(auth_str),
            "source":  (a.get("source_name") or "").strip(),
            "tags":    a.get("tags") or [],
        })

    authors = sorted({name for d in article_data for name in d["authors"]})
    sources = sorted(set(d["source"] for d in article_data if d["source"]))
    tags    = sorted(set(t for d in article_data for t in d["tags"]))

    with open(page_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump({"authors": authors, "sources": sources, "tags": tags,
                   "articles": article_data}, f, ensure_ascii=False)


def _patch_archive_next_link(
    target_iso: str, next_iso: str, next_display: str,
    env: Environment, today_articles: list[dict], today_pairings: list[dict]
):
    """Point a previous archive page's day nav at the new next day.

    Only the nav block is rewritten (archive_day_nav); the page's articles are
    left as published. Until Dec 2026 this looked for a ``cc-archive-nav``
    block the template had stopped writing, so no page ever got a next link.
    """
    if refresh_archive_day_nav(target_iso):
        print(f"  Updated archive nav on {ARCHIVE_DIR / target_iso / 'index.html'}")


def _backfill_archive_meta():
    """Generate meta.json for archive days that don't have one (or are missing article data),
    by parsing existing HTML."""
    for day_dir in ARCHIVE_DIR.iterdir():
        if not day_dir.is_dir():
            continue
        meta_path = day_dir / "meta.json"
        html_path = day_dir / "index.html"
        if not html_path.exists():
            continue
        # Re-run backfill if meta.json is missing or lacks the articles key
        if meta_path.exists():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8"))
                if "articles" in existing:
                    continue
            except Exception:
                pass
        try:
            content = html_path.read_text(encoding="utf-8")

            article_data = []

            # Lead article (has distinct cc-lead-title / cc-author / cc-source classes)
            lead_m = re.search(
                r'<a href="([^"]+)" class="cc-lead-title"[^>]*>([^<]+)</a>'
                r'.*?<div class="cc-lead-meta">(.*?)</div>',
                content, re.DOTALL
            )
            if lead_m:
                url   = lead_m.group(1)
                title = lead_m.group(2).strip()
                meta_html = lead_m.group(3)
                author = (re.findall(r'<span class="cc-author">([^<]+)</span>', meta_html) or [""])[0].strip()
                source = (re.findall(r'<span class="cc-source">([^<]+)</span>', meta_html) or [""])[0].strip()
                tags   = re.findall(r'<span class="cc-article-tag">([^<]+)</span>', meta_html)
                article_data.append({"title": title, "url": url, "author": author, "source": source, "tags": tags})

            # Article list items (cc-article-title links + adjacent cc-article-meta divs)
            for m in re.finditer(
                r'<a href="([^"]+)" class="cc-article-title"[^>]*>([^<]+)</a>\s*'
                r'<div class="cc-article-meta">(.*?)</div>',
                content, re.DOTALL
            ):
                url       = m.group(1)
                title     = m.group(2).strip()
                meta_html = m.group(3)
                tags      = re.findall(r'<span class="cc-article-tag">([^<]+)</span>', meta_html)
                spans     = [s.strip() for s in re.findall(r'<span>([^<]+)</span>', meta_html)
                             if s.strip() and s.strip() != "·"]
                if len(spans) >= 2:
                    author, source = spans[0], spans[-1]
                elif spans:
                    author, source = "", spans[0]
                else:
                    author, source = "", ""
                article_data.append({"title": title, "url": url,
                                     "author": author,
                                     "authors": _split_author_names(author),
                                     "source": source, "tags": tags})

            # Also enrich the lead entry (first item) with split author names
            if article_data:
                article_data[0]["authors"] = _split_author_names(article_data[0].get("author", ""))

            authors = sorted({name for d in article_data for name in d.get("authors", [])})
            sources = sorted(set(d["source"] for d in article_data if d["source"]))
            tags    = sorted(set(t for d in article_data for t in d["tags"]))

            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({"authors": authors, "sources": sources, "tags": tags,
                           "articles": article_data}, f, ensure_ascii=False)
        except Exception as e:
            print(f"  Warning: could not backfill meta for {day_dir.name}: {e}")


def render_archive_index(env: Environment):
    """Regenerate docs/archive/index.html — a filterable chronological listing of all archive days."""
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    # Backfill meta.json for any archive days that pre-date this feature
    _backfill_archive_meta()

    # Collect all dated subdirectories with full article-level metadata
    days = []
    all_authors: set = set()
    all_sources: set = set()
    all_tags: set = set()

    for day_dir in ARCHIVE_DIR.iterdir():
        if not day_dir.is_dir() or not (day_dir / "index.html").exists():
            continue
        try:
            d = date.fromisoformat(day_dir.name)
        except ValueError:
            continue
        meta = {}
        meta_path = day_dir / "meta.json"
        if meta_path.exists():
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        authors  = meta.get("authors", [])
        sources  = meta.get("sources", [])
        tags     = meta.get("tags", [])
        articles = meta.get("articles", [])
        all_authors.update(authors)
        all_sources.update(sources)
        all_tags.update(tags)
        days.append({
            "pulse":    edition_has_pulse(day_dir.name),
            "iso":      day_dir.name,
            "display":  d.strftime("%B %-d, %Y"),
            "weekday":  d.strftime("%A"),
            "articles": articles,
        })

    days.sort(key=lambda x: x["iso"], reverse=True)

    # Group by month for the default day-list view
    from collections import OrderedDict
    months: dict = OrderedDict()
    for day in days:
        month_key = day["iso"][:7]
        try:
            month_label = date.fromisoformat(day["iso"]).strftime("%B %Y")
        except ValueError:
            month_label = month_key
        if month_key not in months:
            months[month_key] = {"label": month_label, "days": []}
        months[month_key]["days"].append(day)

    sorted_authors = sorted(all_authors)
    sorted_sources = sorted(all_sources)
    sorted_tags    = sorted(all_tags)

    # Serialise article data for embedding in the page (escape </script> sequences)
    archive_data_json = json.dumps(
        [{"iso": d["iso"], "display": d["display"], "articles": d["articles"]} for d in days],
        ensure_ascii=False
    ).replace("</script>", "<\\/script>")

    def opt(val, label=None):
        label = label or val
        escaped = val.replace('"', '&quot;')
        return f'        <option value="{escaped}">{label}</option>'

    lines = [
        '<!DOCTYPE html>',
        '<html lang="en">',
        '<head>',
        '  <meta charset="UTF-8" />',
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />',
        '  ' + FAVICON_LINKS,
        '  <title>Past Editions | Christian Curator</title>',
        '  <meta name="description" content="Every past edition of Christian Curator. Each one has the Daily Pulse, when there was one, and every story from that day." />',
        '  <link rel="canonical" href="https://www.christiancurator.com/archive/" />',
        '  <script async src="https://www.googletagmanager.com/gtag/js?id=G-3NJ5DSPFXL"></script>',
        '  <script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag("js",new Date());gtag("config","G-3NJ5DSPFXL");</script>',
        '  <link rel="preconnect" href="https://fonts.googleapis.com" />',
        '  <link href="https://fonts.googleapis.com/css2?family=Lora:ital,wght@0,400;0,500;0,600;1,400&family=Source+Sans+3:wght@300;400;600&display=swap" rel="stylesheet" />',
        '  <style>',
        '    *,*::before,*::after{box-sizing:border-box;margin:0;padding:0;}',
        '    body{font-family:"Source Sans 3",sans-serif;background:#faf9f7;color:#1a1a1a;font-size:16px;line-height:1.5;}',
        '    .cc-root{max-width:640px;margin:0 auto;padding:0 20px 4rem;}',
        '    .cc-header{border-bottom:1px solid #e0ddd8;padding:0.75rem 0 0;margin-bottom:2rem;}',
        '    .cc-top-bar{display:flex;align-items:center;justify-content:space-between;margin-bottom:0.75rem;font-size:12px;color:#6b6b6b;}',
        '    .cc-back-link{font-size:12px;color:#2C4A2E;text-decoration:none;font-weight:600;}',
        '    .cc-back-link:hover{text-decoration:underline;}',
        '    .cc-subscribe-btn{background:#2C4A2E;color:#fff;border:none;padding:5px 14px;font-size:12px;border-radius:3px;cursor:pointer;font-family:"Source Sans 3",sans-serif;text-decoration:none;display:inline-block;}',
        '    .cc-subscribe-btn:hover{background:#3a5f3c;}',
        '    .cc-masthead{text-align:center;padding:0.5rem 0 1rem;border-bottom:2.5px solid #1a1a1a;}',
        '    .cc-site-name{font-family:"Lora",Georgia,serif;font-size:46px;font-weight:600;letter-spacing:-0.02em;line-height:1;color:#1a1a1a;text-decoration:none;}',
        '    .cc-site-name:hover{color:#2C4A2E;}',
        '    .cc-tagline{font-size:12px;letter-spacing:0.18em;text-transform:uppercase;color:#6b6b6b;margin:8px 0 0;font-weight:300;}',
        '    h1{font-family:"Lora",Georgia,serif;font-size:24px;font-weight:600;margin:1.75rem 0 0.5rem;}',
        '    .cc-archive-intro{font-size:14px;color:#666;margin-bottom:1.25rem;}',
        '    .cc-filter-bar{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:0.5rem;}',
        '    .cc-filter-bar select{font-family:"Source Sans 3",sans-serif;font-size:12px;color:#1a1a1a;background:#fff;border:1px solid #d0cdc8;border-radius:3px;padding:5px 8px;cursor:pointer;flex:1;min-width:140px;}',
        '    .cc-filter-bar select:focus{outline:none;border-color:#2C4A2E;}',
        '    .cc-filter-clear{font-family:"Source Sans 3",sans-serif;font-size:12px;background:none;border:1px solid #d0cdc8;border-radius:3px;padding:5px 12px;cursor:pointer;color:#6b6b6b;white-space:nowrap;}',
        '    .cc-filter-clear:hover{border-color:#2C4A2E;color:#2C4A2E;}',
        '    .cc-filter-count{font-size:12px;color:#6b6b6b;margin-bottom:1.25rem;min-height:1.2em;}',
        '    .cc-month{margin-bottom:2rem;}',
        '    .cc-month-label{font-size:10px;font-weight:600;letter-spacing:0.16em;text-transform:uppercase;color:#2C4A2E;padding-bottom:0.5rem;border-bottom:1px solid #e0ddd8;margin-bottom:0.75rem;}',
        '    .cc-day-link{display:flex;align-items:baseline;gap:10px;padding:0.6rem 0;border-bottom:1px solid #f0ede8;text-decoration:none;color:#1a1a1a;}',
        '    .cc-day-link:last-child{border-bottom:none;}',
        '    .cc-day-link:hover .cc-day-display{text-decoration:underline;text-decoration-color:#2C4A2E;}',
        '    .cc-day-weekday{font-size:12px;color:#6b6b6b;min-width:60px;}',
        '    .cc-day-display{font-family:"Lora",Georgia,serif;font-size:15px;font-weight:500;}',
        '    .cc-day-pulse{margin-left:auto;font-size:11px;font-weight:600;letter-spacing:0.1em;text-transform:uppercase;color:#2C4A2E;white-space:nowrap;}',
        '    .cc-result-group{margin-bottom:2rem;}',
        '    .cc-result-date{font-size:10px;font-weight:600;letter-spacing:0.16em;text-transform:uppercase;color:#2C4A2E;padding-bottom:0.5rem;border-bottom:1px solid #e0ddd8;margin-bottom:0.75rem;}',
        '    .cc-result-date a{color:#2C4A2E;text-decoration:none;}',
        '    .cc-result-date a:hover{text-decoration:underline;}',
        '    .cc-result-item{padding:0.75rem 0;border-bottom:1px solid #f0ede8;}',
        '    .cc-result-item:last-child{border-bottom:none;}',
        '    .cc-result-title{font-family:"Lora",Georgia,serif;font-size:15px;font-weight:500;line-height:1.35;color:#1a1a1a;text-decoration:none;display:block;margin-bottom:4px;}',
        '    .cc-result-title:hover{text-decoration:underline;text-decoration-color:#2C4A2E;}',
        '    .cc-result-meta{font-size:12px;color:#6b6b6b;}',
        '    .cc-result-meta .cc-meta-dot{margin:0 4px;}',
        '    .cc-footer{margin-top:3rem;padding-top:1.5rem;border-top:1px solid #e0ddd8;text-align:center;font-size:12px;color:#6b6b6b;}',
        '    .cc-footer a{color:#2C4A2E;text-decoration:none;}',
        '    .cc-footer a:hover{text-decoration:underline;}',
        '    .cc-nav{display:flex;justify-content:center;align-items:center;gap:2rem;padding:0.6rem 0 0;border-top:1px solid #e0ddd8;margin-top:0.75rem;}',
        '    .cc-nav a{font-size:12px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;color:#6b6b6b;text-decoration:none;}',
        '    .cc-nav a:hover{color:#2C4A2E;}',
        '    .cc-nav a.active{color:#1a1a1a;border-bottom:2px solid #1a1a1a;padding-bottom:2px;}',
        '    .cc-nav-dropdown{position:relative;display:inline-block;}',
        '    .cc-nav-dropdown-toggle{font-size:12px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;color:#1a1a1a;cursor:pointer;display:flex;align-items:center;gap:4px;background:none;border:none;font-family:inherit;padding:0;}',
        '    .cc-nav-dropdown-toggle:hover{color:#2C4A2E;}',
        '    .cc-nav-dropdown-toggle::after{content:"▾";font-size:10px;letter-spacing:0;}',
        '    .cc-nav-dropdown-menu{display:none;position:absolute;top:100%;left:50%;transform:translateX(-50%);background:#fff;border:1px solid #e0ddd8;border-radius:4px;padding:14px 0 6px;min-width:140px;z-index:100;box-shadow:0 4px 12px rgba(0,0,0,0.08);}',
        '    .cc-nav-dropdown:hover .cc-nav-dropdown-menu,.cc-nav-dropdown:focus-within .cc-nav-dropdown-menu{display:block;}',
        '    .cc-nav-dropdown-menu a{display:block;padding:7px 18px;font-size:12px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;color:#6b6b6b;text-decoration:none;white-space:nowrap;}',
        '    .cc-nav-dropdown-menu a:hover{color:#2C4A2E;background:#f7f5f2;}',
        '    .cc-nav-dropdown-menu a.active{color:#1a1a1a;}',
        '    /* CC-NAV-TOPICS-SUBMENU:START */',
        '    .cc-nav a.cc-nav-topics{white-space:nowrap;}',
        '    .cc-nav a.cc-nav-topics[aria-current="page"]{color:#1a1a1a;border-bottom:2px solid #1a1a1a;padding-bottom:2px;}',
        '    /* CC-NAV-TOPICS-SUBMENU:END */',
        '    @media(max-width:600px){.cc-site-name{font-size:32px;}.cc-filter-bar select{min-width:100%;}}',
        '    ' + A11Y_BLOCK,
        '  </style>',
        '</head>',
        '<body>',
        '  <div class="cc-root">',
        '    <header class="cc-header">',
        '      <div class="cc-top-bar">',
        "        <a href='/' class='cc-back-link'>← Today</a>",
        "        <a href='/#cc-email-box' class='cc-subscribe-btn'>Get the Daily Digest</a>",
        '      </div>',
        '      <div class="cc-masthead">',
        "        <a href='/' class='cc-site-name'>Christian Curator</a>",
        f"        <p class='cc-tagline'>{TAGLINE}</p>",
        '      </div>',
        '      <nav class="cc-nav">',
        '        <a href="/">Today</a>',
        '        <!-- CC-TOPICS-DROPDOWN:START -->',
        '        <a class="cc-nav-topics" href="/topics/">Topics</a>',
        '        <!-- CC-TOPICS-DROPDOWN:END -->',
        '        <a href="/voices/">Voices</a>',
        '        <a href="/about/">About</a>',
        '      </nav>',
        '    </header>',
        '    <h1>Past editions</h1>',
        '    <p class="cc-archive-intro">Each edition includes the Daily Pulse, when there was one, and every story from that day. Browse by day, or filter by author, tag or outlet.</p>',
        '    <div class="cc-filter-bar">',
        '      <select id="cc-filter-author" onchange="ccApplyFilters()">',
        '        <option value="">All Authors</option>',
        *[opt(a) for a in sorted_authors],
        '      </select>',
        '      <select id="cc-filter-tag" onchange="ccApplyFilters()">',
        '        <option value="">All Tags</option>',
        *[opt(t, t.title()) for t in sorted_tags],
        '      </select>',
        '      <select id="cc-filter-outlet" onchange="ccApplyFilters()">',
        '        <option value="">All Outlets</option>',
        *[opt(s) for s in sorted_sources],
        '      </select>',
        '      <button class="cc-filter-clear" onclick="ccClearFilters()">Clear</button>',
        '    </div>',
        '    <p class="cc-filter-count" id="cc-filter-count"></p>',
        '    <div id="cc-results" style="display:none;"></div>',
        '    <div id="cc-day-list">',
    ]

    for month_data in months.values():
        lines.append('      <div class="cc-month">')
        lines.append(f'        <div class="cc-month-label">{month_data["label"]}</div>')
        for day in month_data["days"]:
            lines.append(
                f'        <a href="/archive/{day["iso"]}/" class="cc-day-link">'
                f'<span class="cc-day-weekday">{day["weekday"]}</span>'
                f'<span class="cc-day-display">{day["display"]}</span>'
                + ('<span class="cc-day-pulse">Daily Pulse</span>' if day["pulse"] else '')
                + '</a>'
            )
        lines.append('      </div>')

    lines += [
        '    </div>',  # /cc-day-list
        '    <footer class="cc-footer">',
        '      <div class="cc-footer-name">Christian Curator</div>',
        f'      <div class="cc-footer-tagline">{SUPPORTING_LINE}</div>',
        '    </footer>',
        '  </div>',
        f'  <script>var ARCHIVE_DATA={archive_data_json};</script>',
        '  <script>',
        '    function ccApplyFilters() {',
        '      var author = document.getElementById("cc-filter-author").value;',
        '      var tag    = document.getElementById("cc-filter-tag").value;',
        '      var outlet = document.getElementById("cc-filter-outlet").value;',
        '      var dayList = document.getElementById("cc-day-list");',
        '      var resultsEl = document.getElementById("cc-results");',
        '      var countEl = document.getElementById("cc-filter-count");',
        '      if (!author && !tag && !outlet) {',
        '        dayList.style.display = "";',
        '        resultsEl.style.display = "none";',
        '        countEl.textContent = "";',
        '        return;',
        '      }',
        '      dayList.style.display = "none";',
        '      var groups = [];',
        '      var totalArticles = 0;',
        '      var seenUrls = {};',
        '      ARCHIVE_DATA.forEach(function(day) {',
        '        var matching = (day.articles || []).filter(function(a) {',
        '          var authorOk = !author || (a.authors ? a.authors.indexOf(author) !== -1 : a.author === author);',
        '          var tagOk    = !tag    || (a.tags && a.tags.indexOf(tag) !== -1);',
        '          var outletOk = !outlet || a.source === outlet;',
        '          return authorOk && tagOk && outletOk && !seenUrls[a.url];',
        '        });',
        '        matching.forEach(function(a) { seenUrls[a.url] = true; });',
        '        if (matching.length) { groups.push({day: day, articles: matching}); totalArticles += matching.length; }',
        '      });',
        '      var html = "";',
        '      groups.forEach(function(g) {',
        '        html += \'<div class="cc-result-group">\';',
        '        html += \'<div class="cc-result-date"><a href="/archive/\' + g.day.iso + \'/">\' + g.day.display + \'</a></div>\';',
        '        g.articles.forEach(function(a) {',
        '          var meta = a.author ? a.author + \'<span class="cc-meta-dot">·</span>\' + a.source : a.source;',
        '          html += \'<div class="cc-result-item">\';',
        '          html += \'<a href="\' + a.url + \'" class="cc-result-title" target="_blank" rel="noopener">\' + a.title + \'</a>\';',
        '          html += \'<div class="cc-result-meta">\' + meta + \'</div>\';',
        '          html += \'</div>\';',
        '        });',
        '        html += \'</div>\';',
        '      });',
        '      if (!html) html = \'<p style="font-size:14px;color:#6b6b6b;padding:1rem 0;">No articles found.</p>\';',
        '      resultsEl.innerHTML = html;',
        '      resultsEl.style.display = "";',
        '      var issueWord = groups.length === 1 ? "issue" : "issues";',
        '      var articleWord = totalArticles === 1 ? "article" : "articles";',
        '      countEl.textContent = totalArticles + " " + articleWord + " across " + groups.length + " " + issueWord;',
        '    }',
        '    function ccClearFilters() {',
        '      ["cc-filter-author","cc-filter-tag","cc-filter-outlet"].forEach(function(id){ document.getElementById(id).value = ""; });',
        '      ccApplyFilters();',
        '    }',
        '  </script>',
        '</body>',
        '</html>',
    ]

    output_path = ARCHIVE_DIR / "index.html"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(apply_chrome("\n".join(lines) + "\n"))
    print(f"  Rendered archive index to {output_path} ({len(days)} days listed)")


TOPICS_DIR = DOCS_DIR / "topics"


def _file_mtime_iso(path):
    """Return the file's mtime as a YYYY-MM-DD string, or today if unreadable."""
    try:
        from datetime import datetime, timezone
        ts = path.stat().st_mtime
        return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
    except Exception:
        return date.today().isoformat()


def _write_urlset(path, entries):
    """Write a sitemap urlset file. entries = [(url, changefreq, priority, lastmod), ...]"""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, changefreq, priority, lastmod in entries:
        lines += [
            "  <url>",
            f"    <loc>{url}</loc>",
            f"    <lastmod>{lastmod}</lastmod>",
            f"    <changefreq>{changefreq}</changefreq>",
            f"    <priority>{priority}</priority>",
            "  </url>",
        ]
    lines.append("</urlset>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


VOICES_NOINDEX_PATH = Path(__file__).parent / "voices_noindex.json"
SITEMAP_LASTMOD_PATH = Path(__file__).parent.parent / "data" / "sitemap_lastmod.json"


def load_noindex_voices() -> set:
    """Slugs of voice pages deliberately noindexed by scripts/prepare_noindex.py."""
    if not VOICES_NOINDEX_PATH.exists():
        return set()
    try:
        return set(json.loads(VOICES_NOINDEX_PATH.read_text(encoding="utf-8")))
    except Exception:
        return set()


def regenerate_sitemap():
    """Regenerate sitemap.xml as a sitemap-index pointing to per-section sitemaps.

    Sections: core (home/digest/about/hub indexes), topics, voices, archive
    (the per-day edition pages). /daily/ redirect stubs are not listed.
    lastmod is the page's dateModified, else the date its visible content last
    changed (frontend/sitemap_lastmod.py, state in data/sitemap_lastmod.json);
    the homepage, digest and archive index change every day. Edition pages
    use their own date. The index lastmod is the newest in each child.

    Priority/changefreq tuned to favor deep evergreen content (topics, voices)
    over high-volume frozen content (the per-day edition pages).
    """
    from frontend.sitemap_lastmod import LastmodState
    today_iso = date.today().isoformat()
    base = "https://www.christiancurator.com"
    state = LastmodState(SITEMAP_LASTMOD_PATH)

    def page_lastmod(url, path):
        try:
            html = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return _file_mtime_iso(path)
        return state.lastmod(url, html, today_iso)

    # --- Core hub URLs (always-on, high priority) ---
    core_entries = [
        (f"{base}/",        "daily",   "1.0", today_iso),
        (f"{base}/digest/", "daily",   "0.9", today_iso),
        (f"{base}/about/",  "monthly", "0.6", page_lastmod(f"{base}/about/", DOCS_DIR / "about" / "index.html")),
        (f"{base}/archive/","daily",   "0.7", today_iso),
    ]
    if (TOPICS_DIR / "index.html").exists():
        core_entries.append((f"{base}/topics/", "weekly", "0.8",
                             page_lastmod(f"{base}/topics/", TOPICS_DIR / "index.html")))
    if (VOICES_DIR / "index.html").exists():
        core_entries.append((f"{base}/voices/", "weekly", "0.8",
                             page_lastmod(f"{base}/voices/", VOICES_DIR / "index.html")))

    # --- Topics (deepest evergreen content) ---
    topic_entries = []
    if TOPICS_DIR.exists():
        from frontend.topic_redirects import retired_topic_slugs
        retired = retired_topic_slugs()  # redirect stubs stay out of the sitemap
        for topic_dir in sorted(TOPICS_DIR.iterdir()):
            idx = topic_dir / "index.html"
            if topic_dir.is_dir() and idx.exists() and topic_dir.name not in retired:
                url = f"{base}/topics/{topic_dir.name}/"
                topic_entries.append((url, "weekly", "0.9", page_lastmod(url, idx)))

    # --- Voices (deep author/contributor profiles) ---
    # The page's own robots tag decides (frontend/robots.py): a page whose HTML
    # says noindex is never listed. frontend/voices_noindex.json is honoured too,
    # but it can lag the pages (the Nov 14 2026 run noindexed 10 new pages whose
    # list update was never committed, and the Nov 15 gate failed on them).
    from frontend.robots import page_has_noindex
    voice_entries = []
    noindex_voices = load_noindex_voices()
    if VOICES_DIR.exists():
        for voice_dir in sorted(VOICES_DIR.iterdir()):
            idx = voice_dir / "index.html"
            if voice_dir.name in noindex_voices or page_has_noindex(idx):
                continue
            if voice_dir.is_dir() and idx.exists():
                url = f"{base}/voices/{voice_dir.name}/"
                voice_entries.append((url, "monthly", "0.9", page_lastmod(url, idx)))

    # /daily/YYYY-MM-DD/ pages are redirect stubs to the day's edition page
    # (frontend/pulse_block.py) and are never listed. sitemap-daily.xml, which
    # listed them until Dec 3 2026, is removed.
    stale_daily_sitemap = SITEMAP_DIR / "sitemap-daily.xml"
    if stale_daily_sitemap.exists():
        stale_daily_sitemap.unlink()

    # --- Edition pages: one per day, the Daily Pulse plus that day's board ---
    archive_entries = []
    if ARCHIVE_DIR.exists():
        for day_dir in sorted(ARCHIVE_DIR.iterdir()):
            idx = day_dir / "index.html"
            if day_dir.is_dir() and idx.exists():
                archive_entries.append((
                    f"{base}/archive/{day_dir.name}/",
                    "never", "0.5", day_dir.name,
                ))

    # Write per-section sitemaps
    sections = [
        ("sitemap-core.xml",    core_entries),
        ("sitemap-topics.xml",  topic_entries),
        ("sitemap-voices.xml",  voice_entries),
        ("sitemap-archive.xml", archive_entries),
    ]
    written = []
    for filename, entries in sections:
        if not entries:
            continue
        _write_urlset(SITEMAP_DIR / filename, entries)
        written.append((filename, len(entries), max(e[3] for e in entries)))
    state.save()

    # Write sitemap index at /sitemap.xml. The archive sitemap is still written
    # (and its pages stay crawlable via links), but it is not submitted: 250+
    # frozen edition pages dilute crawl budget that should go to topics and voices.
    unlisted = {"sitemap-archive.xml"}
    idx_lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for filename, _count, newest in written:
        if filename in unlisted:
            continue
        idx_lines += [
            "  <sitemap>",
            f"    <loc>{base}/{filename}</loc>",
            f"    <lastmod>{newest}</lastmod>",
            "  </sitemap>",
        ]
    idx_lines.append("</sitemapindex>")
    with open(SITEMAP_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(idx_lines) + "\n")

    listed = [(n, c) for n, c, _newest in written if n not in unlisted]
    total = sum(c for _, c in listed)
    detail = ", ".join(f"{n}={c}" for n, c in listed)
    print(f"  Regenerated sitemap index with {total} URL(s) across {len(listed)} sitemaps ({detail}); "
          f"also wrote unlisted {', '.join(sorted(unlisted))}.")
