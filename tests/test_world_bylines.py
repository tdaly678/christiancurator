"""WORLD (wng.org) bylines on the daily run (Dec 4 2026).

The runner is refused by wng.org on most mornings, so the page read that
names the writer fails and every WORLD piece arrived with no writer. Order
now: the article page (visible byline is not needed, WORLD's JSON-LD author
is the writer), one retry, the cc-feed-proxy Worker, then the feed item's
own <author> unless it is one of the editors who post other writers' pieces.
A posting editor is never credited; the byline stays empty instead.

Fixtures (tests/fixtures/world/, trimmed from the live site): topics.rss
and sift_page.html. No network.

Run: python3 -m pytest tests/test_world_bylines.py
"""
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fetcher import rss_fetcher  # noqa: E402
from fetcher.sources import SOURCES  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "world"
FEED = (FIX / "topics.rss").read_bytes()
PAGE = (FIX / "sift_page.html").read_text(encoding="utf-8")
WORLD = next(s for s in SOURCES if s["name"] == "World Magazine")

PODCAST = "https://wng.org/podcasts/the-world-and-everything-in-it-december-4-2026-1796314974"
GRUBE = "https://wng.org/sift/catholic-school-in-bethlehem-shuts-down-after-local-intimidation-campaign-1796338793"
ROUNDUP = "https://wng.org/roundups/the-clash-over-the-triumphal-arch-1796336612"
NVIDIA = "https://wng.org/sift/senators-question-nvidia-ceo-jensen-huang-1796328802"
PROXY = "https://cc-feed-proxy.example.workers.dev/"


class Resp:
    def __init__(self, status=200, text="", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}


@pytest.fixture(autouse=True)
def no_sleep_no_env(monkeypatch):
    monkeypatch.setattr(rss_fetcher.time, "sleep", lambda _s: None)
    monkeypatch.delenv(rss_fetcher.FEED_PROXY_URL_ENV, raising=False)
    monkeypatch.delenv(rss_fetcher.FEED_PROXY_KEY_ENV, raising=False)


def web(monkeypatch, answer):
    """Route requests.get through answer(url, via_proxy); returns the call log."""
    calls = []

    def fake_get(url, timeout=None, headers=None, params=None):
        via_proxy = url == PROXY
        target = params["url"] if via_proxy else url
        calls.append((target, "proxy" if via_proxy else "direct", headers or {}))
        out = answer(target, via_proxy)
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(rss_fetcher.requests, "get", fake_get)
    return calls


def run_feed(monkeypatch):
    monkeypatch.setattr(rss_fetcher, "_get_feed",
                        lambda *a, **k: SimpleNamespace(status_code=200, content=FEED, headers={}))
    items, health = rss_fetcher.fetch_feed(WORLD)
    return {a["url"]: a for a in items}, health


# ── The page names the writer ────────────────────────────────────────────────

def test_json_ld_author_is_the_writer():
    assert rss_fetcher.page_byline(PAGE) == "Joanna Insco"


def test_json_ld_two_writers():
    page = ('<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","author":['
            '{"@type":"Person","name":"Elizabeth Black"},{"@type":"Person","name":"Travis K. Kircher"}]}]}'
            '</script>')
    assert rss_fetcher.page_byline(page) == "Elizabeth Black and Travis K. Kircher"


def test_page_beats_the_feed_author(monkeypatch):
    """The feed credits Stephen Kloosterman (who posted it); the page names Joanna Insco."""
    calls = web(monkeypatch, lambda url, proxy: Resp(200, PAGE))
    by_url, health = run_feed(monkeypatch)
    assert by_url[NVIDIA]["author"] == "Joanna Insco"
    assert health["byline_from_page"] == {"resolved": 3, "no_byline": 0, "failed": 0}
    assert all(h.get("Accept", "").startswith("text/html") and "Mozilla" in h["User-Agent"]
               for _u, _via, h in calls)
    assert PODCAST not in [u for u, _via, _h in calls]      # media: never a page read


# ── The feed item's own author ───────────────────────────────────────────────

def test_feed_author_is_read_from_the_item():
    import feedparser
    authors = {e.link: rss_fetcher.clean_author(e.get("author", "")) for e in feedparser.parse(FEED).entries}
    assert authors == {PODCAST: "Keegan Martin", GRUBE: "Christina Grube",
                       ROUNDUP: "Arla Eicher", NVIDIA: "Stephen Kloosterman"}


def test_refused_pages_fall_back_to_feed_author_never_the_editor(monkeypatch):
    calls = web(monkeypatch, lambda url, proxy: Resp(403))
    by_url, health = run_feed(monkeypatch)
    assert by_url[GRUBE]["author"] == "Christina Grube"     # a reporter's own piece
    assert by_url[ROUNDUP]["author"] == ""                  # Arla Eicher posted it
    assert by_url[NVIDIA]["author"] == ""                   # Stephen Kloosterman posted it
    assert by_url[PODCAST]["author"] == "" and by_url[PODCAST]["role"] == "media"
    assert health["byline_from_page"] == {"resolved": 0, "no_byline": 0, "failed": 3,
                                          "from_feed": 1, "errors": {"HTTP 403": 3}}
    assert len(calls) == 3                                  # a refusal is not retried


def test_timeout_is_retried_once_then_falls_back(monkeypatch):
    calls = web(monkeypatch, lambda url, proxy: requests.exceptions.ReadTimeout("slow"))
    by_url, health = run_feed(monkeypatch)
    assert by_url[GRUBE]["author"] == "Christina Grube"
    assert by_url[NVIDIA]["author"] == ""
    assert health["byline_from_page"]["errors"] == {"ReadTimeout": 3}
    assert len(calls) == 6


def test_retry_that_succeeds_uses_the_page(monkeypatch):
    seen = set()

    def answer(url, proxy):
        if url in seen:
            return Resp(200, PAGE)
        seen.add(url)
        return Resp(503)

    web(monkeypatch, answer)
    assert rss_fetcher.read_page_byline(NVIDIA) == ("Joanna Insco", "")


@pytest.mark.parametrize("name", [
    "Travis Kircher", "Travis K. Kircher", "Stephen Kloosterman", "Daniel Devine", "Daniel James Devine",
    "Dan Perkins", "Arla Eicher", "Keegan Martin", "Bekah McCallum", "Bekah Bernhardt",
    "Christina Grube and Travis Kircher",
])
def test_posting_editors_are_never_credited_from_the_feed(name):
    art = {"url": GRUBE, "author": name}
    rss_fetcher.apply_page_bylines([art], {}, fetch=lambda _u: (None, "HTTP 403"),
                                   posting_accounts=WORLD["posting_accounts"])
    assert art["author"] == ""


def test_editor_who_wrote_the_piece_is_credited_from_the_page():
    """The rule is about the feed: when the page names Travis K. Kircher, he wrote it."""
    art = {"url": GRUBE, "author": "Travis Kircher"}
    rss_fetcher.apply_page_bylines([art], {}, fetch=lambda _u: ("Travis K. Kircher", ""),
                                   posting_accounts=WORLD["posting_accounts"])
    assert art["author"] == "Travis K. Kircher"


def test_sources_without_posting_accounts_never_use_the_feed():
    """First Things, CT, 9Marks: an unreadable page still leaves the byline empty."""
    art = {"url": "https://www.firstthings.com/x", "author": "Abby Silva"}
    health = {}
    rss_fetcher.apply_page_bylines([art], health, fetch=lambda _u: None)
    assert art["author"] == ""
    assert health["byline_from_page"] == {"resolved": 0, "no_byline": 0, "failed": 1}
    only_world = [s["name"] for s in SOURCES if s.get("posting_accounts") is not None]
    assert only_world == ["World Magazine"]


def test_page_that_names_nobody_stays_empty_even_with_a_feed_author():
    art = {"url": GRUBE, "author": "Christina Grube"}
    rss_fetcher.apply_page_bylines([art], {}, fetch=lambda _u: ("", ""),
                                   posting_accounts=WORLD["posting_accounts"])
    assert art["author"] == ""


# ── The Worker route ─────────────────────────────────────────────────────────

@pytest.fixture
def proxy_env(monkeypatch):
    monkeypatch.setenv(rss_fetcher.FEED_PROXY_URL_ENV, PROXY)
    monkeypatch.setenv(rss_fetcher.FEED_PROXY_KEY_ENV, "s3cret")


def test_refused_page_is_read_through_the_worker(monkeypatch, proxy_env):
    calls = web(monkeypatch, lambda url, proxy:
                Resp(200, PAGE, {"X-CC-Upstream-Status": "200"}) if proxy else Resp(403))
    by_url, health = run_feed(monkeypatch)
    assert by_url[NVIDIA]["author"] == "Joanna Insco"
    assert health["byline_from_page"] == {"resolved": 3, "no_byline": 0, "failed": 0}
    proxied = [(u, h) for u, via, h in calls if via == "proxy"]
    assert sorted(u for u, _h in proxied) == sorted([GRUBE, ROUNDUP, NVIDIA])
    assert all(h[rss_fetcher.FEED_PROXY_HEADER] == "s3cret" for _u, h in proxied)
    assert all(rss_fetcher.FEED_PROXY_HEADER not in h for _u, via, h in calls if via == "direct")


def test_worker_that_does_not_know_pages_falls_back_to_the_feed(monkeypatch, proxy_env):
    """Before the Worker is redeployed it answers 400 with no upstream header."""
    web(monkeypatch, lambda url, proxy: Resp(400, "url must be ...") if proxy else Resp(403))
    by_url, health = run_feed(monkeypatch)
    assert by_url[GRUBE]["author"] == "Christina Grube"
    assert by_url[NVIDIA]["author"] == ""
    assert health["byline_from_page"]["errors"] == {"HTTP 403; proxy HTTP 400": 3}


def test_worker_error_page_is_never_parsed_as_an_article(monkeypatch, proxy_env):
    web(monkeypatch, lambda url, proxy:
        Resp(403, PAGE, {"X-CC-Upstream-Status": "403"}) if proxy else Resp(403))
    assert rss_fetcher.read_page_byline(NVIDIA) == (None, "HTTP 403; proxy HTTP 403")
    web(monkeypatch, lambda url, proxy: requests.exceptions.ConnectionError() if proxy else Resp(403))
    assert rss_fetcher.read_page_byline(NVIDIA) == (None, "HTTP 403; proxy ConnectionError")


def test_only_world_article_pages_go_to_the_worker(monkeypatch, proxy_env):
    assert rss_fetcher.page_uses_proxy(GRUBE) and rss_fetcher.page_uses_proxy(ROUNDUP)
    for url in (PODCAST, "https://wng.org/", "https://wng.org/sift/a-b?x=1", "http://wng.org/sift/a-b",
                "https://www.firstthings.com/article/2026/12/x", "https://evil.com/sift/a-b"):
        assert not rss_fetcher.page_uses_proxy(url), url
    calls = web(monkeypatch, lambda url, proxy: Resp(403))
    assert rss_fetcher.fetch_page_byline("https://www.firstthings.com/article/2026/12/x") is None
    assert [via for _u, via, _h in calls] == ["direct"]


def test_python_and_worker_allow_the_same_page_paths():
    js = (ROOT / "worker" / "feed-proxy" / "proxy.js").read_text(encoding="utf-8")
    sections = re.search(r"PAGE_PATH_RE = /\^\\/\(\?:([a-z|]+)\)", js).group(1)
    assert f"(?:{sections})" in rss_fetcher._PROXY_PAGE_RE.pattern


def test_world_source_maps_russell_to_black():
    assert WORLD["byline_aliases"]["Elizabeth Russell"] == "Elizabeth Black"
    assert "Bekah McCallum" not in WORLD["byline_aliases"]


def test_elizabeth_russell_is_stored_as_elizabeth_black_from_the_page():
    articles = [{"url": "https://wng.org/sift/x", "author": ""}]
    rss_fetcher.apply_page_bylines(
        articles, {}, fetch=lambda _u: ("Elizabeth Russell", ""),
        posting_accounts=WORLD["posting_accounts"], aliases=WORLD["byline_aliases"])
    assert articles[0]["author"] == "Elizabeth Black"


def test_elizabeth_russell_is_stored_as_elizabeth_black_from_the_feed():
    articles = [{"url": "https://wng.org/sift/x", "author": "Elizabeth Russell"}]
    health = {}
    rss_fetcher.apply_page_bylines(
        articles, health, fetch=lambda _u: (None, "HTTP 403"),
        posting_accounts=WORLD["posting_accounts"], aliases=WORLD["byline_aliases"])
    assert articles[0]["author"] == "Elizabeth Black"
    assert health["byline_from_page"]["from_feed"] == 1

