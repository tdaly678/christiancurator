"""
main.py — orchestrates the full ChristianCurator pipeline.

Usage:
    python main.py              # full run including email
    python main.py --no-email   # full run, skip email (use send_email.py to send later)
    python main.py --force-email  # send email even if pipeline already ran today
    python main.py --defer-email  # build the email but hold it in
                                  # output/email_pending.json; the daily workflow
                                  # sends it with scripts/send_daily_email.py
                                  # only after the site is committed and pushed

Steps:
    1. Fetch articles from RSS sources (fetcher layer)
    2. Score (importance + depth) and tag (curator layer). Titles are then
       rewritten in RealClear voice when CC_REWRITE_TITLES=1 (set by the daily
       workflow); rewrites that fail the voice gate keep the cleaned original.
    3. Generate point/counterpoint pairs (curator layer)
    4. Write output JSON and regenerate HTML (output layer)
    5. Generate daily summary
    6. Update Research & Data section
       (role "media" video/podcast items skip steps 2-5 and only feed the
       Watch and Listen lane picked in frontend/layout.py)
    7. Send email (skipped with --no-email, or if already sent today: the
       local archive exists, or Brevo already shows today's campaign)
"""

import json
import os
import sys
from datetime import date
from fetcher.rss_fetcher import fetch_all
from curator.headline_voice import apply_display_title
from curator.scorer import score_articles
from curator.title_rewriter import (
    rewrite_titles, REWRITE_TITLES_ENABLED, HEALTH_PATH as REWRITE_HEALTH_PATH)
from curator.point_counterpoint import build_point_counterpoint, write_debate_summary
from curator.daily_summary import generate_daily_summary, save_theme_history
from curator.email_sender import (send_email, prepare_email, save_pending_email,
                                   email_skip_notice,
                                   PENDING_EMAIL_PATH)
from curator.voice_generator import generate_new_voice_pages
from curator.ai_health import write_report as write_ai_health_report
from output import (OUTPUT_JSON_PATH, write_output, save_yesterday, load_yesterday, load_shown_urls,
                    load_yesterday_shown, save_article_history)
from frontend import render_html, update_research_articles
from frontend.layout import outbound_articles, HOMEPAGE_PER_SECTION
from curator.title_health import add_visible, visible_summary_line, visible_title_health


def already_ran_today() -> bool:
    """Check if the pipeline already ran today by looking for today's archive page."""
    today = date.today().isoformat()
    archive_path = os.path.join(
        os.path.dirname(__file__), "docs", "archive", today, "index.html"
    )
    return os.path.exists(archive_path)


def main():
    send_email_flag = "--no-email" not in sys.argv
    force_email = "--force-email" in sys.argv
    defer_email = "--defer-email" in sys.argv
    print("=== ChristianCurator Pipeline Starting ===\n")
    if defer_email:
        # Never let a held email from an earlier run go out with this one.
        PENDING_EMAIL_PATH.unlink(missing_ok=True)

    # --- Duplicate-run guard: skip email if pipeline already ran today ---
    if send_email_flag and not force_email and already_ran_today():
        print(f"  ⚠️  Pipeline already ran today ({date.today().isoformat()}).")
        print("      Email will be skipped to avoid duplicates.")
        print("      To send anyway, re-run with: python main.py --force-email\n")
        send_email_flag = False

    # --- No-email dates (curator/email_skip_dates.py): the site still
    #     publishes; no email is built, held or sent, even with --force-email.
    email_skip = email_skip_notice()
    if email_skip:
        print(email_skip)
        send_email_flag = False

    # --- Load yesterday's top 3 for the digest ---
    yesterday_articles = load_yesterday()
    print(f"      Loaded {len(yesterday_articles)} articles from yesterday.")

    # --- Load previously shown article URLs ---
    shown_urls = load_shown_urls()
    yesterday_date, yesterday_urls = load_yesterday_shown()
    print(f"      Tracking {len(shown_urls)} previously shown URLs "
          f"({len(yesterday_urls)} from {yesterday_date or 'no prior day'}).\n")

    # --- Layer 1: Fetch ---
    print("[1/4] Fetching articles from RSS sources...")
    articles = fetch_all()
    # Video/podcast feeds (role "media") skip scoring and the board; they only
    # feed the Watch and Listen lane. Mark repeats so the lane rotates.
    media_items = [a for a in articles if a.get("role") == "media"]
    articles = [a for a in articles if a.get("role") != "media"]
    for a in media_items:
        a["previously_shown"] = a.get("url") in shown_urls
        a["scored_by"] = "media"  # history rows from the lane are never Claude-scored
        apply_display_title(a)
    print(f"      Fetched {len(articles)} articles and {len(media_items)} media items.\n")

    # --- Discovery queue (P2.3): links harvested from roundups (Challies'
    #     A La Carte) are fetched and join the scoring pool as ordinary
    #     candidates. A failure here never blocks the run. ---
    try:
        from fetcher.discovery import run_discovery_queue
        articles.extend(run_discovery_queue(articles, shown_urls))
    except Exception as e:
        print(f"  (discovery queue skipped: {type(e).__name__}: {e})")

    # --- Layer 2: Score & Tag ---
    print("[2/4] Scoring and tagging articles...")
    articles = score_articles(articles, shown_urls=shown_urls,
                              yesterday_urls=yesterday_urls, yesterday_date=yesterday_date)
    boosted = sum(1 for a in articles if a.get("recency_boost", 0) > 0)
    print(f"      Scoring complete. ({boosted} articles received a recency boost)\n")

    # --- Layer 3: Headlines. RealClear-voice rewrites when CC_REWRITE_TITLES=1
    #     (on in .github/workflows/daily_run.yml); otherwise cleaned publisher titles. ---
    if REWRITE_TITLES_ENABLED:
        print("[3/4] Rewriting titles (CC_REWRITE_TITLES=1)...")
        articles = rewrite_titles(articles, enabled=True, health_path=REWRITE_HEALTH_PATH)
        print("      Title rewriting complete.\n")
    else:
        print("[3/4] Keeping original publisher headlines (title rewriting off).\n")

    # --- Layer 4: Point / Counterpoint ---
    print("[4/4] Building point/counterpoint pairs...")
    pairings = build_point_counterpoint(articles)
    print(f"      Built {len(pairings)} pairings.\n")

    # --- Layer 5: Daily Summary ---
    print("[5/5] Generating daily summary...")
    daily_summary = generate_daily_summary(articles)
    if daily_summary:
        print(f"      Daily summary generated for {daily_summary['date']}.")
        save_theme_history(daily_summary)
    else:
        print("      Daily summary skipped.\n")

    # --- Output ---
    write_output(articles, pairings, media_items=media_items, daily_summary=daily_summary)
    save_yesterday(articles)

    # --- Research & Data section (persistent) ---
    print("\n[6/7] Updating Research & Data section...")
    research_articles = update_research_articles(articles)

    # --- Voices: auto-generate pages for new authors (must run BEFORE render_html
    #     so voices_data.json is up-to-date when the homepage builds author links) ---
    print("\n[7/8] Checking for new Voices...")
    generate_new_voice_pages(articles)

    layout = render_html(articles, pairings, yesterday_articles, daily_summary=daily_summary,
                         research_articles=research_articles, media_items=media_items)
    # Log every article the page links to (lead, subleads, board, debate,
    # lanes, research). The email reuses this layout, so it is covered too.
    # Tomorrow these are "shown yesterday" and barred from the lead block and
    # email; after that they carry the soft previously-shown penalty.
    if layout:
        save_article_history(outbound_articles(layout))
    else:
        print("  (no layout returned; article history not updated)")
    # What the reader sees first: how many of the lead, subleads and top board
    # headlines show a rewrite. Stored under "visible" in the rewrite health
    # file; scripts/check_title_health.py warns on it after the commit.
    if REWRITE_TITLES_ENABLED and layout:
        try:
            visible = visible_title_health(layout, HOMEPAGE_PER_SECTION)
            print(visible_summary_line(visible))
            add_visible(REWRITE_HEALTH_PATH, visible)
        except Exception as e:
            print(f"  (visible headline health skipped: {type(e).__name__}: {e})")
    # The Debate: candidates, proposals and every rejection with its reason,
    # in the log and the job summary. Never blocks the run.
    try:
        write_debate_summary(layout)
    except Exception as e:
        print(f"  (debate summary skipped: {type(e).__name__}: {e})")

    # --- Voice ↔ Topic cross-links: refresh "Featured in Deep-Dive Topics" block
    #     on each voice page from the latest featured_topic_log + current digest.
    #     Must run AFTER render_html so today's co-occurrences are visible. Wrapped
    #     in try/except so a failure here never breaks the daily run. ---
    try:
        import subprocess
        subprocess.run(
            [sys.executable, "scripts/update_voice_backlinks.py"],
            check=False, timeout=60,
        )
    except Exception as e:
        print(f"  (voice backlinks refresh skipped: {e})")

    # --- Send Email ---
    if send_email_flag and defer_email:
        print("\n[8/8] Building daily email; it is sent after the commit step...")
        subject, html_content = prepare_email(articles, yesterday_articles,
                                              daily_summary=daily_summary,
                                              research_articles=research_articles,
                                              layout=layout)
        pending = save_pending_email(subject, html_content, force=force_email)
        print(f"  Email held for send: {pending}")
    elif send_email_flag:
        print("\n[8/8] Sending daily email via Brevo...")
        send_email(articles, yesterday_articles, daily_summary=daily_summary,
                   research_articles=research_articles, layout=layout,
                   force=force_email)
    elif email_skip:
        print("\n[8/8] Email skipped: no-email date. The site still publishes.")
    else:
        print("\n[8/8] Email skipped (--no-email). Run send_email.py when ready to send.")

    # --- AI health: AI steps swallow their own errors so the site still
    #     publishes; record what degraded so the workflow can fail loudly. ---
    write_ai_health_report(daily_summary_ok=bool(daily_summary))

    print("=== Pipeline Complete ===")
    print(f"Output written to {OUTPUT_JSON_PATH}")


if __name__ == "__main__":
    main()
