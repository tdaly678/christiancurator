"""
rss_fetcher.py — fetches and normalizes articles from RSS feeds.

Each feed is downloaded with requests (timeout + browser User-Agent, since some
CDNs block feedparser's default UA) and the bytes are handed to feedparser.
Feeds are fetched in a small thread pool so one slow host can't stall the run.

Every run writes per-source health to docs/feed_health.json:

    {
      "run_at": "...",
      "sources": [{source, url, role, http_status, n_entries, newest_date,
                   bozo, stale, error?}, ...],
      "zero_streaks": {source: {"since": "YYYY-MM-DD",
                                "last_date": "YYYY-MM-DD", "days": N}}
    }

`zero_streaks` is the history: a source that returns 0 items (or errors) on N
distinct run days in a row has days == N. The daily workflow commits the file
and scripts/check_feed_health.py fails the run once any streak reaches
ZERO_STREAK_FAIL_DAYS, after the site has already been published.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path

import feedparser
import requests

from .sources import SOURCES
from .sponsored import sponsored_disclosure

MAX_ARTICLES_PER_SOURCE = 20  # only take the most recent articles per feed
FETCH_TIMEOUT = 15            # seconds per feed
FETCH_WORKERS = 8
STALE_FEED_DAYS = 60          # newest item older than this is flagged "stale"
ZERO_STREAK_FAIL_DAYS = 7     # read by scripts/check_feed_health.py

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 ChristianCurator/1.0 "
    "(+https://www.christiancurator.com/)"
)
# Some sites do the opposite of a CDN block: Ligonier serves its HTML homepage
# to browser UAs and the XML feed only to feed readers. When the browser UA
# yields no items, retry once as a feed reader.
READER_USER_AGENT = "ChristianCurator/1.0 (+https://www.christiancurator.com/) feedparser/6"
ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8"

FEED_HEALTH_PATH = Path(__file__).parent.parent / "docs" / "feed_health.json"

# A busy host answers 429 or 5xx for a moment and serves the feed seconds later.
# Substack does this to the cc-feed-proxy Worker: since the Worker went live on
# 2026-11-09, one to four of the 30 Substack feeds came back HTTP 429 each run.
# Retry those statuses after a pause (Retry-After when given, capped).
RETRY_STATUSES = (429, 502, 503, 504)
RETRY_DELAYS = (4, 12)        # seconds before each retry
RETRY_AFTER_MAX = 30

# Substack's Cloudflare refuses GitHub runner IPs (HTTP 403). When both env vars
# are set, *.substack.com feeds go through the cc-feed-proxy Worker
# (worker/feed-proxy/); otherwise, or if the proxy itself fails, they are
# fetched directly.
FEED_PROXY_URL_ENV = "CC_FEED_PROXY_URL"
FEED_PROXY_KEY_ENV = "CC_FEED_PROXY_KEY"
FEED_PROXY_HEADER = "X-CC-Proxy-Key"
_SUBSTACK_FEED_RE = re.compile(r"^https://[a-z0-9-]+\.substack\.com/feed$", re.IGNORECASE)


def feed_proxy() -> tuple[str, str] | None:
    """(proxy URL, key) when both env vars are set, else None."""
    url = os.environ.get(FEED_PROXY_URL_ENV, "").strip()
    key = os.environ.get(FEED_PROXY_KEY_ENV, "").strip()
    return (url, key) if url and key else None


def uses_proxy(feed_url: str) -> bool:
    return bool(_SUBSTACK_FEED_RE.match(feed_url or ""))


def _get_feed(feed_url: str, ua: str, health: dict) -> requests.Response:
    """GET a feed, through the Worker for Substack feeds when it is configured."""
    headers = {"User-Agent": ua, "Accept": ACCEPT}
    health.pop("proxy_error", None)
    proxy =feed_proxy() if uses_proxy(feed_url) else None
    if proxy:
        try:
            resp = requests.get(proxy[0], timeout=FETCH_TIMEOUT, params={"url": feed_url},
                                headers={**headers, FEED_PROXY_HEADER: proxy[1]})
            # The Worker's own refusals (auth, allowlist, upstream error) carry
            # no upstream status header; fall back to a direct fetch for those.
            if resp.headers.get("X-CC-Upstream-Status"):
                health["via"] = "proxy"
                return resp
            health["proxy_error"] = f"HTTP {resp.status_code}"
        except Exception as e:
            health["proxy_error"] = f"{type(e).__name__}: {e}"[:300]
    health.pop("via", None)
    return requests.get(feed_url, timeout=FETCH_TIMEOUT, headers=headers)

def _retry_wait(resp: requests.Response, default: float) -> float:
    try:
        given = float(resp.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        return default
    return max(0.0, min(given, RETRY_AFTER_MAX))


def _get_feed_patiently(feed_url: str, ua: str, health: dict) -> requests.Response:
    """_get_feed, retried after a pause while the host answers 429 or 5xx."""
    resp = _get_feed(feed_url, ua, health)
    for delay in RETRY_DELAYS:
        if resp.status_code not in RETRY_STATUSES:
            break
        health["retries"] = health.get("retries", 0) + 1
        time.sleep(_retry_wait(resp, delay))
        resp = _get_feed(feed_url, ua, health)
    return resp


# Matches an email address (used to normalize RSS bylines like
# "jakemeador@gmail.com (Jake Meador)" or bare "jpanyard@christianitytoday.com").
_EMAIL_RE = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"


def clean_author(raw: str) -> str:
    """Normalize an RSS author byline.

    Some feeds (RSS 2.0 <author>) provide "email@example.com (Real Name)" —
    extract "Real Name". Bare emails with no name yield "" so junk
    email-derived voice slugs never get generated downstream.
    """
    raw = (raw or "").strip()
    if not raw:
        return ""
    # "email@example.com (Real Name)" -> "Real Name"
    m = re.fullmatch(_EMAIL_RE + r"\s*\((.+?)\)", raw)
    if m:
        return m.group(1).strip()
    # Strip any embedded email addresses; a bare email becomes "".
    cleaned = re.sub(_EMAIL_RE, "", raw)
    # Domain or handle tokens ("dking@lewishouse.org", "lewishouse.org") are never a name.
    cleaned = re.sub(r"\S*@\S*|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|co|uk|edu)\b\S*", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" \t,;:()-")
    # "Words by X" credits X; photo, presenter and producer credits name no writer.
    cleaned = re.sub(r"^words\s+by\s+", "", cleaned, flags=re.IGNORECASE)
    if re.match(r"(?:photography|photographs|photos?|illustrations?|presented|produced|video)\s+by\b",
                cleaned, re.IGNORECASE):
        return ""
    # Machine bylines ("FM AI", "ChatGPT") are not writers.
    if re.search(r"(?:^|\s)(?:AI|A\.I\.|GPT|(?i:chatgpt|bot))$", cleaned):
        return ""
    return cleaned


BYLINE_TIMEOUT = 10   # seconds per article page
BYLINE_WORKERS = 4


def _meta_content(page: str, name: str) -> str:
    key = rf'(?:property|name)=["\']{re.escape(name)}["\']'
    value = r'content=(?:"([^"]*)"|\'([^\']*)\')'
    for pat in (rf'<meta[^>]+{key}[^>]*?{value}', rf'<meta[^>]+{value}[^>]*{key}'):
        m = re.search(pat, page, re.I)
        found = m and (m.group(1) if m.group(1) is not None else m.group(2)) or ""
        if found.strip():
            return html.unescape(found).strip()
    return ""


_GA4_BYLINE_RE = re.compile(r'ga4ArticleContext\s*=\s*\{[^}]*?"byline"\s*:\s*"((?:[^"\\]|\\.)*)"')


_BYLINE_PREFIX_RE = re.compile(
    r"^(?:(?:interview|interviewed|compiled|edited|reported|written|story|text|words)\s+by|by)\s*:?\s+",
    re.IGNORECASE)


def clean_visible_byline(raw: str) -> str:
    """Names only, from a visible byline such as "Interview by Cody Benjamin",
    "Cody Benjamin in Falcon Heights, Minnesota" or "Kathryn Post - Religion
    News Service" (an outlet credit after a dash)."""
    s = " ".join(html.unescape(raw or "").split())
    s = _BYLINE_PREFIX_RE.sub("", s)
    s = re.sub(r"\s*[–—]\s*.*$|\s+[-|]\s+.*$", "", s)
    s = re.sub(r"\s+in\s+[A-Z][^,]*(?:,\s*[A-Z][\w .]*)?$", "", s)
    return s.strip(" ,;")


def ct_visible_byline(page: str) -> str | None:
    """Christianity Today: `ga4ArticleContext.byline`. None when absent."""
    m = _GA4_BYLINE_RE.search(page)
    if not m:
        return None
    try:
        author = json.loads(f'"{m.group(1)}"')
    except ValueError:
        author = m.group(1)
    return clean_visible_byline(author)


_GHOST_BYLINE_START = re.compile(r'<span class="meta-authors"\s+data-byline\s*>')
_GHOST_AUTHOR_TAG_RE = re.compile(
    r'<a\b[^>]*\bdata-tag-slug="author-[^"]*"[^>]*>.*?'
    r'class="meta-author-name"[^>]*>\s*(?:<em>)?\s*([^<]+?)\s*(?:</em>)?\s*</div>', re.S)


def ghost_visible_byline(page: str) -> str | None:
    """Mere Orthodoxy (Ghost theme): the byline block (`data-byline`) lists the
    post's tags as candidates and shows only the `author-*` tags. The page's
    meta author, JSON-LD author and `data-post-author` are the posting account
    ("Mere Orthodoxy", or "Jake Meador" on essays by others), so when the block
    is present it is the only source: "" when it names no author tag. None when
    the page has no such block."""
    start = _GHOST_BYLINE_START.search(page)
    if not start:
        return None
    end = page.find("meta-authors-fallback", start.end())
    block = page[start.end():end if end != -1 else start.end() + 20000]
    names = []
    for n in _GHOST_AUTHOR_TAG_RE.findall(block):
        n = " ".join(html.unescape(n).split())
        # "E. Wesley Reynolds, III": the comma would split one writer in two.
        n = re.sub(r",\s*(Jr\.?|Sr\.?|II|III|IV)$", r" \1", n)
        # One tag for a couple, "John and Jena Starke": two writers, one surname.
        couple = re.fullmatch(r"([A-Z][\w.]*) (?:and|&) ([A-Z][\w.]*) (\S.*)", n)
        if couple:
            n = f"{couple[1]} {couple[3]} and {couple[2]} {couple[3]}"
        if n not in names:
            names.append(n)
    return " and ".join(names)


_ERLC_AUTHORS_START = re.compile(r'<div class="post_authors"\s*>')
_ERLC_AUTHOR_NAME_RE = re.compile(
    r'<p class="author_name[^"]*"\s*>\s*(?:<a\b[^>]*>)?\s*([^<]+?)\s*(?:</a>)?\s*</p>', re.S)


def erlc_visible_byline(page: str) -> str | None:
    """ERLC (erlc.com): the feed creator is the staff member who posted the
    piece (Amanda Hays, Lauren Pratt, Lindsay Nicolet), not the writer. The
    writer is in the page's first `post_authors` block, one
    `post_author auth_num_N` entry per writer. A desk credit ("Policy Staff")
    names no writer, and neither does a podcast page, whose blocks list the
    host, the guest and the people on other episodes. None when the page has
    no such block (SCOTUS case pages carry no byline at all)."""
    start = _ERLC_AUTHORS_START.search(page)
    if not start:
        return None
    nxt = _ERLC_AUTHORS_START.search(page, start.end())
    block = page[start.end():nxt.start() if nxt else start.end() + 20000]
    names = []
    for entry in re.split(r'<div class="post_author auth_num_\d+"\s*>', block)[1:]:
        m = _ERLC_AUTHOR_NAME_RE.search(entry)
        if not m:
            continue
        n = " ".join(html.unescape(m.group(1)).split())
        if not n or re.search(r"\bstaff$", n, re.I) or n.upper() == "ERLC":
            continue
        if n not in names:
            names.append(n)
    return " and ".join(names)


# Outlet themes whose visible byline beats the page metadata: (reader, strict).
# A reader returns None when the page is not its theme. Strict: an empty
# visible byline means the page names no writer (the metadata is a posting
# account); otherwise an empty one falls back to the metadata.
VISIBLE_BYLINE_READERS = ((ct_visible_byline, False), (ghost_visible_byline, True),
                          (erlc_visible_byline, True))


def page_byline(page: str) -> str:
    """The writer named on an article page: the visible byline when an outlet
    reader in VISIBLE_BYLINE_READERS recognizes the page (Christianity Today,
    Mere Orthodoxy), else <meta name="author">, else the JSON-LD author
    Person(s). CT's Yoast JSON-LD author is the editing account
    (`point_editor`) and Mere Orthodoxy's metadata names a posting account, so
    on those pages the metadata is never reached. Profile URLs and "staff"
    placeholders yield ""."""
    author = ""
    for reader, strict in VISIBLE_BYLINE_READERS:
        visible = reader(page)
        if visible is None:
            continue
        if strict:
            return clean_author(visible)
        author = visible
        break
    author = author or _meta_content(page, "author")
    if not author:
        names = []
        for block in re.findall(
            r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I
        ):
            for m in re.finditer(r'"author"\s*:\s*(\[[^\]]*\]|\{[^}]*\})', block):
                for n in re.findall(r'"name"\s*:\s*"([^"]+)"', m.group(1)):
                    if n not in names:
                        names.append(n)
            if names:
                break
        author = " and ".join(names)
    author = clean_author(html.unescape(author))
    if author.lower().startswith(("http://", "https://")) or author.lower() in ("staff", "admin"):
        return ""
    return author


# Article pages are fetched like a browser would. WORLD (wng.org) refuses the
# GitHub runner on most mornings (feed_health: every page "failed" on 16 of
# the 22 runs from Nov 13 to Dec 4 2026) while the same request is served
# from a home connection, so a failed read is retried once and then, for
# pages the cc-feed-proxy Worker allows, fetched through the Worker.
BYLINE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
BYLINE_RETRY_PAUSE = 3   # seconds before the one direct retry
# Must match PAGE_PATH_RE in worker/feed-proxy/proxy.js.
_PROXY_PAGE_RE = re.compile(r"^https://wng\.org/(?:sift|roundups|articles|opinions)/[a-z0-9-]+$")


def page_uses_proxy(url: str) -> bool:
    return bool(_PROXY_PAGE_RE.match(url or ""))


def _get_page(url: str) -> tuple[str | None, str]:
    """(page HTML, "") or (None, why the page could not be read)."""
    reason = ""
    for attempt in range(2):
        try:
            resp = requests.get(url, timeout=BYLINE_TIMEOUT * (attempt + 1), headers=BYLINE_HEADERS)
        except Exception as e:
            reason = type(e).__name__
        else:
            if resp.status_code < 400:
                return resp.text, ""
            reason = f"HTTP {resp.status_code}"
            if resp.status_code not in RETRY_STATUSES:
                break   # a refusal (403) will not change in three seconds
        if attempt == 0:
            time.sleep(BYLINE_RETRY_PAUSE)
    proxy = feed_proxy() if page_uses_proxy(url) else None
    if proxy:
        try:
            resp = requests.get(proxy[0], timeout=FETCH_TIMEOUT, params={"url": url},
                                headers={**BYLINE_HEADERS, FEED_PROXY_HEADER: proxy[1]})
        except Exception as e:
            return None, f"{reason}; proxy {type(e).__name__}"
        # Only an answer from the publisher counts; the Worker's own refusals
        # (an older Worker that does not know page URLs) carry no such header.
        if resp.headers.get("X-CC-Upstream-Status") and resp.status_code < 400:
            return resp.text, ""
        reason = f"{reason}; proxy HTTP {resp.status_code}"
    return None, reason


def read_page_byline(url: str) -> tuple[str | None, str]:
    """(byline, "") from the article page, or (None, reason) when it cannot be read."""
    page, reason = _get_page(url)
    return (None, reason) if page is None else (page_byline(page), "")


def fetch_page_byline(url: str) -> str | None:
    """Byline from the article page, or None when the page cannot be read."""
    return read_page_byline(url)[0]


def _name_key(name: str) -> tuple[str, str]:
    """First and last name, so "Travis K. Kircher" is "Travis Kircher"."""
    words = re.findall(r"[a-z']+", re.sub(r",.*$", "", name.lower()))
    return (words[0], words[-1]) if words else ("", "")


def is_posting_account(author: str, accounts) -> bool:
    """True when any name in a feed author string is a listed posting account."""
    keys = {_name_key(n) for n in accounts}
    return any(_name_key(n) in keys for n in re.split(r"\s+and\s+|\s*[,&;]\s*", author) if n.strip())


def apply_byline_alias(author: str, aliases) -> str:
    """Replace a stored byline when the source lists a current name for it."""
    if not author or not aliases:
        return author
    return aliases.get(author, author)


def apply_page_bylines(articles: list[dict], health: dict, fetch=read_page_byline,
                       posting_accounts=None, aliases=None) -> None:
    """For sources whose feed author is a posting account: set each article's
    author from its page. A page that names no writer leaves the author empty.

    A page that cannot be read also leaves it empty, unless the source lists
    its `posting_accounts` (the editors who post other people's pieces): then
    the feed author is kept when it is not one of them, since on those feeds
    a reporter's name is the reporter's own piece. A posting account is never
    credited. aliases maps an old stored name to the name used now
    (Elizabeth Russell to Elizabeth Black on WORLD)."""
    urls = [a["url"] for a in articles if a.get("url")]
    with ThreadPoolExecutor(max_workers=BYLINE_WORKERS) as pool:
        found = dict(zip(urls, pool.map(fetch, urls)))
    resolved = failed = from_feed = 0
    errors: dict[str, int] = {}
    for a in articles:
        result = found.get(a.get("url"))
        byline, reason = result if isinstance(result, tuple) else (result, "")
        if byline is None:
            failed += 1
            if reason:
                errors[reason] = errors.get(reason, 0) + 1
            feed_author = a.get("author") or ""
            if posting_accounts is not None and feed_author and not is_posting_account(
                    feed_author, posting_accounts):
                byline = feed_author
                from_feed += 1
        elif byline:
            resolved += 1
        a["author"] = apply_byline_alias(byline or "", aliases)
    health["byline_from_page"] = {"resolved": resolved, "no_byline": len(articles) - resolved - failed,
                                  "failed": failed}
    if from_feed:
        health["byline_from_page"]["from_feed"] = from_feed
    if errors:
        health["byline_from_page"]["errors"] = errors
        print(f"  Byline pages unreadable ({health.get('source', '')}): {errors}"
              f"{f'; {from_feed} credited from the feed' if from_feed else ''}")


def _entry_datetime(entry) -> datetime | None:
    """Best publish time for an entry: published_parsed, then updated_parsed."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return datetime(*parsed[:6], tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _entry_published(entry, dt: datetime | None) -> str:
    """RFC 2822 date string for the scorer's 30-day cutoff.

    The scorer parses `published` with parsedate_to_datetime, which can't read
    Atom/ISO dates and silently keeps items with an empty string. Normalizing
    from the parsed struct means every dated item gets the cutoff.
    """
    if dt is not None:
        return format_datetime(dt)
    return entry.get("published") or entry.get("updated") or ""


def parse_duration(raw) -> int | None:
    """Seconds from an itunes:duration value ("3591", "26:24", "01:33:02")."""
    raw = str(raw or "").strip()
    if not raw:
        return None
    try:
        secs = 0
        for part in raw.split(":"):
            secs = secs * 60 + int(float(part))
        return secs or None
    except ValueError:
        return None


APPLE_LOOKUP_URL = "https://itunes.apple.com/lookup"


def apple_episode_urls(apple_id, timeout: int = FETCH_TIMEOUT) -> dict[str, str]:
    """{episode guid: Apple Podcasts episode URL} for one show, or {} on failure.

    Many podcast feeds give every episode the show's homepage as its link, or no
    link at all. The Watch and Listen lane needs a page for the episode itself,
    and Apple's episode pages play in any browser.
    """
    try:
        resp = requests.get(APPLE_LOOKUP_URL, timeout=timeout, params={
            "id": apple_id, "entity": "podcastEpisode", "limit": 50})
        results = resp.json().get("results", [])
    except Exception:
        return {}
    return {r["episodeGuid"]: r["trackViewUrl"].replace("&uo=4", "")
            for r in results if r.get("episodeGuid") and r.get("trackViewUrl")}


def _generic_links(feed) -> set[str]:
    """Entry links that are not episode-specific: the channel link, or any link
    shared by several entries (e.g. every episode pointing at the show page)."""
    seen, shared = set(), set()
    for e in feed.entries:
        link = e.get("link", "")
        (shared if link in seen else seen).add(link)
    channel = feed.feed.get("link")
    return shared | ({channel} if channel else set()) | {""}


def _article_role(source: dict, title: str) -> str:
    role = source.get("role", "primary")
    pattern = source.get("discovery_title_pattern")
    if role == "primary" and pattern and re.search(pattern, title, re.IGNORECASE):
        return "discovery"
    return role


def fetch_feed(source: dict) -> tuple[list[dict], dict]:
    """Fetch and parse a single RSS feed. Returns (articles, health)."""
    health = {
        "source": source["name"],
        "url": source["url"],
        "role": source.get("role", "primary"),
        "http_status": None,
        "n_entries": 0,
        "newest_date": None,
        "bozo": False,
    }
    feed = None
    for ua in (USER_AGENT, READER_USER_AGENT):
        health.pop("error", None)
        try:
            resp = _get_feed_patiently(source["url"], ua, health)
        except Exception as e:
            health["error"] = f"{type(e).__name__}: {e}"[:300]
            return [], health
        health["http_status"] = resp.status_code
        if resp.status_code >= 400:
            health["error"] = f"HTTP {resp.status_code}"
            feed = None
            continue
        feed = feedparser.parse(resp.content)
        if feed.entries:
            if ua is READER_USER_AGENT:
                health["user_agent"] = "reader"
            break
    if feed is None:
        return [], health

    health["bozo"] = bool(feed.bozo)
    if feed.bozo and not feed.entries:
        health["error"] = f"parse error: {feed.get('bozo_exception')}"[:300]
    health["n_entries"] = len(feed.entries)

    newest = None
    articles = []
    fetched_at = datetime.utcnow().isoformat()
    for entry in feed.entries:
        dt = _entry_datetime(entry)
        if dt and (newest is None or dt > newest):
            newest = dt
    is_media = source.get("role") == "media"
    # Podcast feeds without episode pages: swap in Apple Podcasts episode URLs.
    # Episodes that still have no page get url "" and never reach the lane.
    generic, apple = set(), {}
    if is_media and source.get("apple_podcast_id"):
        generic = _generic_links(feed)
        if any(e.get("link", "") in generic for e in feed.entries[:MAX_ARTICLES_PER_SOURCE]):
            apple = apple_episode_urls(source["apple_podcast_id"])
            health["apple_episode_urls"] = len(apple)
    for entry in feed.entries[:MAX_ARTICLES_PER_SOURCE]:
        # YouTube channel feeds mix in Shorts; the media lane wants full videos.
        if is_media and "/shorts/" in entry.get("link", ""):
            continue
        dt = _entry_datetime(entry)
        # Extract author — prefer entry-level, fall back to feed-level
        author = clean_author(
            entry.get("author")
            or getattr(entry.get("author_detail"), "name", None)
            or feed.feed.get("author")
            or ""
        )
        # Capture full article body from content:encoded if available.
        # feedparser stores this in entry.content[0].value.
        # Used by the large feature card to show a 3-4 sentence preview.
        content_list = entry.get("content", [])
        full_content = content_list[0].get("value", "") if content_list else ""
        title = entry.get("title", "").strip()
        # Paid partner and vendor guest posts never enter the pool.
        disclosure = sponsored_disclosure(full_content, entry.get("summary", ""))
        if disclosure:
            health.setdefault("sponsored_dropped", []).append(title[:120])
            print(f"  Sponsored post dropped ({source['name']}): {title[:80]} [{disclosure[:80]}]")
            continue

        url = entry.get("link", "")
        if url in generic:
            url = apple.get(entry.get("id", ""), "")
        # Feed items that are not articles at all (Pew newsletters).
        if source.get("drop_url_pattern") and re.search(source["drop_url_pattern"], url):
            health.setdefault("url_dropped", []).append(title[:120])
            continue
        # Podcast episodes inside an article feed (WORLD): media, not bylines.
        # The feed's creator on them is a posting account, never the host.
        item_media = is_media or bool(
            source.get("media_url_pattern") and re.search(source["media_url_pattern"], url))
        if item_media and not is_media:
            author = ""
        media_fields = {}
        if item_media:
            media_fields = {
                "media_format": source.get("media_format", "podcast"),
                "duration_seconds": parse_duration(entry.get("itunes_duration")),
            }
        articles.append({
            **media_fields,
            "source_name": source["name"],
            "source_category": source["category"],
            "source_type": source.get("source_type", "christian"),
            "independent": source.get("independent", False),
            "creates_voices": source.get("creates_voices", True),
            **({"highlight": source["highlight"]} if source.get("highlight") else {}),
            "role": "media" if item_media else _article_role(source, title),
            "author": author,
            "title": title,
            # Publisher headline, kept apart from any rewrite: shown wherever a
            # headline sits under a byline (curator/original_titles.py).
            "original_title": title,
            "url": url,
            "summary": entry.get("summary", ""),
            "full_content": full_content,
            "published": _entry_published(entry, dt),
            "fetched_at": fetched_at,
            # Curator fields (populated later)
            "score": None,
            "tags": [],
            "rewritten_title": None,
        })

    written = [a for a in articles if a["role"] != "media"]
    if source.get("byline_from_page") and written:
        apply_page_bylines(written, health, posting_accounts=source.get("posting_accounts"),
                           aliases=source.get("byline_aliases"))

    if newest:
        health["newest_date"] = newest.date().isoformat()
        health["stale"] = (datetime.now(timezone.utc) - newest).days > STALE_FEED_DAYS
    return articles, health


def write_feed_health(health: list[dict], path: Path = FEED_HEALTH_PATH) -> dict:
    """Write this run's health plus the rolling zero-item streaks."""
    today = date.today().isoformat()
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        previous = {}
    old_streaks = previous.get("zero_streaks", {})

    streaks = {}
    for h in health:
        name = h["source"]
        if h["n_entries"] > 0:
            continue
        prev = old_streaks.get(name)
        if prev and prev.get("last_date") == today:
            streaks[name] = prev  # re-run on the same day: don't double count
        elif prev:
            streaks[name] = {"since": prev["since"], "last_date": today, "days": prev["days"] + 1}
        else:
            streaks[name] = {"since": today, "last_date": today, "days": 1}

    report = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": health,
        "zero_streaks": streaks,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def fetch_all() -> list[dict]:
    """Fetch all sources in parallel and return a flat list of articles.

    Source order is preserved so downstream tie-breaking is unchanged.
    """
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        results = list(pool.map(fetch_feed, SOURCES))

    all_articles = []
    health = []
    for articles, h in results:
        all_articles.extend(articles)
        health.append(h)
        status = h.get("error") or f"{h['n_entries']} items, newest {h['newest_date']}"
        print(f"  {'OK  ' if h['n_entries'] else 'FAIL'} {h['source']}: {status}")

    try:
        report = write_feed_health(health)
        empty = [h["source"] for h in health if not h["n_entries"]]
        if empty:
            print(f"  WARNING: {len(empty)} feed(s) returned 0 items: {', '.join(empty)}")
        long_dead = {k: v["days"] for k, v in report["zero_streaks"].items()
                     if v["days"] >= ZERO_STREAK_FAIL_DAYS}
        if long_dead:
            print(f"  WARNING: feeds empty for {ZERO_STREAK_FAIL_DAYS}+ days: {long_dead}")
    except Exception as e:
        print(f"  (feed health log skipped: {e})")
    return all_articles
