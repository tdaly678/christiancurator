"""Who a byline credits: the writer, the outlet, or both.

One rule for every page that prints a byline (homepage, digest, archive pages,
archive sections, archive meta.json):

- Outlet sources: an item with no author, or whose author is the outlet's own
  name, shows only the outlet, unlinked.
- Independent writers (``independent: True`` in fetcher/sources.py, where the
  source is named after the writer, e.g. Ryan Burge): the writer is always
  credited. The byline is used when the feed gives one, else the source name.
  When that name is the source name the outlet is not repeated, so the page
  reads "Ryan Burge", linked to the voice page, never "Ryan Burge · Ryan Burge".
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def independent_source_names() -> frozenset[str]:
    """Lower-cased names of the independent sources in fetcher/sources.py."""
    try:
        from fetcher.sources import SOURCES
    except Exception:
        return frozenset()
    return frozenset(s["name"].strip().lower() for s in SOURCES
                     if s.get("independent") and s.get("name"))


def _source(article) -> str:
    return (article.get("source_name") or article.get("source") or "").strip()


def is_independent(article) -> bool:
    return bool(article.get("independent")) or _source(article).lower() in independent_source_names()


def byline_parts(article) -> tuple[str, str]:
    """(author to credit, outlet to print after it); either may be ""."""
    author = (article.get("author") or "").strip()
    source = _source(article)
    same = author.lower() == source.lower()
    if source and is_independent(article):
        if not author or same:
            return source, ""
        return author, source
    if not author or same:
        return "", source
    return author, source


def byline_author(article) -> str:
    return byline_parts(article)[0]


def byline_outlet(article) -> str:
    return byline_parts(article)[1]


def register_filters(env) -> None:
    """The Jinja filters the page templates use (every Environment that loads
    template.html, archive_template.html or digest_template.html needs them)."""
    env.filters["byline_author"] = byline_author
    env.filters["byline_outlet"] = byline_outlet
