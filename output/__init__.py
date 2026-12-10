"""
output package — writes articles.json and index.html.
"""

import json
import os
from pathlib import Path
from datetime import date

from curator.dedup import canonical_url
from curator.original_titles import article_original_title

OUTPUT_DIR = Path(__file__).parent
OUTPUT_JSON_PATH = OUTPUT_DIR / "articles.json"
YESTERDAY_JSON_PATH = Path(__file__).parent.parent / "docs" / "yesterday.json"
HISTORY_JSON_PATH = Path(__file__).parent.parent / "docs" / "article_history.json"


def save_yesterday(articles: list[dict]):
    """Save today's top 10 non-world-news articles to docs/yesterday.json for tomorrow's digest."""
    top10 = [
        {
            "title": a.get("rewritten_title") or a.get("title", ""),
            # Publisher headline: the digest's Yesterday list shows this one.
            "original_title": article_original_title(a),
            "url": a.get("url", ""),
            "source_name": a.get("source_name", ""),
            "author": a.get("author", ""),
            "final_score": a.get("final_score", a.get("score", 0)),
            "importance": a.get("importance", a.get("final_score")),
            "depth": a.get("depth"),
            "tags": a.get("tags", []),
        }
        for a in articles
        if a.get("source_type") != "world_news"
    ][:10]
    with open(YESTERDAY_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(top10, f, indent=2, ensure_ascii=False)
    print(f"  Saved top 10 to {YESTERDAY_JSON_PATH}")


def load_yesterday() -> list[dict]:
    """Load yesterday's top 10 articles if available."""
    try:
        with open(YESTERDAY_JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _load_history() -> list[dict]:
    try:
        with open(HISTORY_JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _row_urls(entry: dict) -> set:
    return {u for u in (entry.get("url"), entry.get("canonical_url")) if u}


def load_shown_urls() -> set:
    """Load URLs (and canonical URLs) of articles shown on previous days only.

    Articles shown today are excluded so re-running the pipeline on the same
    day doesn't penalise freshly published stories.
    """
    today = date.today().isoformat()
    urls = set()
    for entry in _load_history():
        if entry.get("date_shown") != today:
            urls |= _row_urls(entry)
    return urls


def load_yesterday_shown(today: str | None = None) -> tuple[str, set]:
    """(date, urls) for the latest publish date before today.

    "Yesterday" is the last day anything was published, not the calendar day,
    so a skipped run doesn't let the previous edition repeat. Urls include
    canonical URLs. Returns ("", set()) with no history.
    """
    today = today or date.today().isoformat()
    history = _load_history()
    dates = {e.get("date_shown") for e in history if e.get("date_shown") and e["date_shown"] < today}
    if not dates:
        return "", set()
    latest = max(dates)
    urls = set()
    for entry in history:
        if entry.get("date_shown") == latest:
            urls |= _row_urls(entry)
    return latest, urls


def history_row(a: dict, day: str) -> dict:
    return {
        "url": a.get("url", ""),
        "title": a.get("rewritten_title") or a.get("title", ""),
        # Publisher headline (Nov 12 2026). `title` is what the front page
        # showed; anything under a byline uses this one.
        "original_title": article_original_title(a),
        "source_name": a.get("source_name", ""),
        "date_shown": day,
        "final_score": a.get("final_score", 0),
        "tags": a.get("tags", []),
        # topic_cluster — added April 2026 to power the trending detector.
        # Older entries lack this field; trending logic handles missing values.
        "topic_cluster": a.get("topic_cluster", ""),
        # Scoring provenance, added 2026-10-30 so tuning can separate the
        # editorial score from mechanical boosts and skip fallback rows.
        "base_score": a.get("base_score"),
        # Two-axis scoring, added 2026-10-30 (P1). importance == final_score.
        "importance": a.get("importance", a.get("final_score")),
        "depth": a.get("depth"),
        "base_importance": a.get("base_importance", a.get("base_score")),
        "base_depth": a.get("base_depth"),
        "canonical_url": a.get("canonical_url") or canonical_url(a.get("url", "")),
        # Stance fields (Nov 22 2026) so The Debate can be tuned from history.
        "perspective": a.get("perspective"),
        **({"opposing_pair": True} if a.get("opposing_pair") else {}),
        # Why the front page shows the publisher's title and not a rewrite
        # (Dec 5 2026): a fact or voice guard reason from title_rewriter.
        **({"rewrite_rejected": a["rewrite_rejected"]} if a.get("rewrite_rejected") else {}),
        # How the shown title came about (Dec 10 2026): accepted, unchanged,
        # kept, rejected, error or no_summary (curator/title_health.py).
        **({"rewrite_status": a["rewrite_status"]} if a.get("rewrite_status") else {}),
        "boosts": a.get("boosts", {}),
        "scored_by": a.get("scored_by", "unknown"),
        "clicks": 0,  # filled from GA4 by scripts/fetch_click_counts.py
    }


def save_article_history(articles: list[dict], day: str | None = None):
    """Append today's shown articles to the persistent history file.

    main.py passes every article the rendered layout links to (lead, subleads,
    board, debate, lanes, research), so the email is covered too. One row per
    article per day: an older article shown again today gets a new row, which
    is what makes it "shown yesterday" tomorrow.
    """
    history = _load_history()
    day = day or date.today().isoformat()
    existing = {(u, e.get("date_shown")) for e in history for u in _row_urls(e)}

    added = 0
    for a in articles:
        url = a.get("url", "")
        if not url:
            continue
        canon = a.get("canonical_url") or canonical_url(url)
        if (url, day) in existing or (canon, day) in existing:
            continue
        history.append(history_row(a, day))
        existing |= {(url, day), (canon, day)}
        added += 1

    with open(HISTORY_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
    print(f"  Article history updated: +{added} rows for {day}, {len(history)} total.")


def write_output(articles: list[dict], pairings: list[dict], media_items: list[dict] | None = None,
                 daily_summary: dict | None = None):
    """Write articles, pairings, media-feed items and the Daily Pulse to articles.json.

    send_email.py resends from this file, so it needs the Pulse and the
    Debate theses as well as the articles.
    """
    payload = {
        "articles": articles,
        "daily_summary": daily_summary,
        # Watch and Listen candidates, so same-day re-renders keep the lane.
        "media": media_items or [],
        "pairings": [
            {
                "topic": p["topic"],
                "point_title": p["point"].get("rewritten_title") or p["point"]["title"],
                "point_url": p["point"]["url"],
                "counterpoint_title": p["counterpoint"].get("rewritten_title") or p["counterpoint"]["title"],
                "counterpoint_url": p["counterpoint"]["url"],
                "thesis_a": p.get("thesis_a", ""),
                "thesis_b": p.get("thesis_b", ""),
            }
            for p in pairings
        ],
    }
    with open(OUTPUT_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"  Wrote {len(articles)} articles to {OUTPUT_JSON_PATH}")
