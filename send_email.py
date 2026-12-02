"""
send_email.py — send the daily email using cached pipeline output.

Use this when you ran main.py --no-email and are ready to send,
or to re-send after making edits to the site.

Usage:
    python send_email.py          # refuses if Brevo shows today's email already sent
    python send_email.py --force  # send again anyway (a deliberate resend)
"""

import json
import sys
from pathlib import Path
from curator.email_sender import email_skip_notice, send_email
from frontend import load_research_articles
from frontend.layout import build_homepage_layout
from output import load_yesterday

OUTPUT_JSON = Path("output/articles.json")


def main():
    skip = email_skip_notice()
    if skip:
        # No-email dates (curator/email_skip_dates.py) win over --force.
        print(skip)
        return
    if not OUTPUT_JSON.exists():
        print("Error: output/articles.json not found. Run main.py first.")
        return

    with open(OUTPUT_JSON) as f:
        data = json.load(f)

    articles = data.get("articles", data) if isinstance(data, dict) else data
    fetched_at = (articles[0].get("fetched_at", "unknown")[:10]
                  if articles else "unknown")
    print(f"=== Sending Daily Email ===")
    print(f"  Using articles from: {fetched_at}")
    print(f"  Article count: {len(articles)}")

    yesterday_articles = load_yesterday()
    research_articles = load_research_articles()

    # Reconstruct daily_summary from articles.json if stored there
    daily_summary = data.get("daily_summary") if isinstance(data, dict) else None

    # Rebuild the homepage layout with the cached Debate pairings and media
    # items so a resend matches the page (without them The Debate and Watch
    # and Listen were silently empty).
    raw_pairings = data.get("pairings", []) if isinstance(data, dict) else []
    pairings = [
        {"topic": p.get("topic", ""),
         "point": {"title": p.get("point_title", ""), "url": p.get("point_url")},
         "counterpoint": {"title": p.get("counterpoint_title", ""), "url": p.get("counterpoint_url")},
         **{k: p[k] for k in ("thesis_a", "thesis_b") if k in p}}
        for p in raw_pairings
    ]
    media_items = data.get("media", []) if isinstance(data, dict) else []
    layout = build_homepage_layout(articles, pairings, research_articles,
                                   media_items=media_items, daily_summary=daily_summary)

    sent = send_email(articles, yesterday_articles, daily_summary=daily_summary,
                      research_articles=research_articles, layout=layout,
                      force="--force" in sys.argv)
    print("=== Email Sent ===" if sent else "=== Email Not Sent ===")


if __name__ == "__main__":
    main()
