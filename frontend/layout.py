"""
layout.py: homepage v2 section selection (P1 Wave 2, 2026-10-30).

One function, build_homepage_layout(), decides which article goes where on the
front page so render_html(), the daily email and main.py (history logging) all
see the same picks:

  lead + subleads   4 picks, one per source, ordered by the Pulse and by
                    content kind (curator/editorial.py, 2026-11-12): what the
                    Pulse drew on first, then ideas, commentary, news filler;
                    scandal never, unless it is the dominant story; a
                    highlighted source's new post (Burge) takes a reserved
                    sublead (curator/highlight.py, S5 Nov 23 2026)
  debate            point/counterpoint pairs, else scorer opposing pairs;
                    paired after the lead block is chosen, so a pair may
                    take a sublead (the next pick fills the slot) but never
                    the Lead
  worth_your_time   depth lane, via curator.lanes.select_worth_your_time
  watch_listen      video/podcast lane from the media feeds, via
                    curator.lanes.select_watch_and_listen (Wave 3)
  board             three columns of headlines by importance, Church &
                    Theology first and News last; non-dominant scandal stories
                    sink to the bottom of their column
  research          Research & Data strip (docs/research_articles.json)
  siblings          multi-outlet stories (P2.2): representative URL ->
                    "also:" links; the other outlets' copies are not placed

Cross-day repeats (2026-11-01): articles flagged shown_yesterday (shown on the
latest publish date before today) never take the lead, a sublead, a debate
side or any email slot; older repeats carry only the scorer's soft
PREVIOUSLY_SHOWN_PENALTY and may still fill the board. Claimless short labels
("Tyranny of Preferences") are board/lane fill only, and allow-listed dated
briefings (WORLD, Mohler) never take the lead.

Dated column titles (2026-11-03): an item whose shown headline is only a dated
label ("The World and Everything in It: November 3, 2026") is not a headline.
Unless rewritten_title states a real claim, it is dropped from every article
lane (lead block, board, debate, Worth Your Time) and every email slot; only
the Watch and Listen media lane, fed by media_items, may carry it.

No API clients here, so render-only scripts can import it.
"""

import re
from datetime import datetime
from urllib.parse import urlsplit

from curator.clusters import build_story_clusters
from curator.dedup import canonical_url
from curator.editorial import board_sort_key, content_kind, is_news_report, rank_lead_pool
from curator.headline_voice import (headline_has_claim, is_claimless_short, is_dated_briefing,
                                    shown_headline)
from curator.highlight import age_days, needs_featured_slot
from curator.lanes import (drop_pinned_duplicates, pinned_video, select_watch_and_listen,
                           select_worth_your_time)
from curator.media_kind import looks_like_audio_video
from curator.mission import is_off_mission
from curator.title_health import lead_title_problem
from frontend.text import clean_copy, first_sentence

SUBLEAD_COUNT = 3
BOARD_PER_COLUMN = 22
# The homepage displays only the first HOMEPAGE_PER_SECTION headlines of each
# board column (calm redesign, Dec 2026), each with a More link. Selection and
# history logging still use BOARD_PER_COLUMN.
HOMEPAGE_PER_SECTION = 5
BOARD_PER_SOURCE = 3  # per column, so one prolific feed can't stack a column
DEBATE_MAX_PAIRS = 2
RESEARCH_MAX = 4
# Editorial rule: at most two podcast or video items in the importance lane
# (lead block + board). Audio and video belong in Watch and Listen.
MAIN_LANE_MAX_AUDIO_VIDEO = 2
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com")

# Compact topic row under the board and the footer topic links (calm
# redesign, Dec 2026). Every slug must exist in frontend/topics_data.py.
HOMEPAGE_TOPIC_SLUGS = [
    "biblical-literacy",
    "eschatology",
    "artificial-intelligence",
    "christian-nationalism",
    "complementarianism-egalitarianism",
    "faith-deconstruction",
    "apologetics",
    "baptism",
]
FOOTER_TOPIC_SLUGS = [
    "biblical-literacy",
    "eschatology",
    "artificial-intelligence",
    "christian-nationalism",
    "apologetics",
    "prayer",
]
YOUTUBE_SUBSCRIBE_URL = "https://www.youtube.com/@ChristianCurator?sub_confirmation=1"


def homepage_topics(slugs: list[str]) -> list[dict]:
    """[{slug, name}] for each slug that is a live topic, in the given order."""
    from frontend.topics_data import TOPICS_BY_SLUG
    return [{"slug": s, "name": TOPICS_BY_SLUG[s]["name"]} for s in slugs if s in TOPICS_BY_SLUG]


# Column keys, labels and the tags that route an article to each column.
# Display order (Tom, 2026-11-12): ideas first, news second.
BOARD_COLUMNS = [
    ("church", "Church & Theology"),
    ("commentary", "Commentary & Debate"),
    ("news", "News"),
]
CHURCH_TAGS = {"theology", "church life", "missions", "devotional", "prayer", "apologetics"}
CHURCH_SOURCE_CATEGORIES = {"theology", "devotional"}
# Opinion sections of news outlets (WORLD /opinions/, Christian Post /voices/).
_OPINION_PATH_RE = re.compile(r"/(?:opinions?|voices|columns?|commentary|analysis|podcasts?)/",
                              re.IGNORECASE)


def _score(a: dict) -> float:
    return a.get("final_score", a.get("score", 0)) or 0


def board_column(a: dict) -> str:
    """Route an article to a board column from fields the scorer already sets.

    News (since Nov 22 2026, S1 3.6): a news report (curator.editorial
    is_news_report(): world-news source, perspective "news" or a "news" tag),
    or a neutral piece from a news outlet outside its opinion section. A
    politics or data tag alone no longer makes an essay news, and podcasts
    and videos never go to News. Church & Theology: a theology/church/
    missions/devotional tag, or a theology/devotional source. Everything else
    is commentary.
    """
    tags = set(a.get("tags") or [])
    audio_video = is_audio_video(a)
    if not audio_video:
        if is_news_report(a):
            return "news"
        if (a.get("source_category") == "news"
                and a.get("perspective") not in ("supportive", "critical")
                and not _OPINION_PATH_RE.search(urlsplit(a.get("url") or "").path or "")):
            return "news"
    if tags & CHURCH_TAGS or a.get("source_category") in CHURCH_SOURCE_CATEGORIES:
        return "church"
    return "commentary"


def is_audio_video(a: dict) -> bool:
    """True for podcast episodes and videos, whatever feed they came from
    (curator.media_kind: media feeds, video hosts, podcast and episode URL
    paths such as /erlc-podcast/ or /p/ep205, and "Ep." or "Join me as I
    talk with" openers)."""
    return looks_like_audio_video(a)


def _cap_audio_video(ranked: list[dict], limit: int = MAIN_LANE_MAX_AUDIO_VIDEO) -> list[dict]:
    """Drop audio/video items beyond the top `limit` from an importance-ranked list."""
    kept, n = [], 0
    for a in ranked:
        if is_audio_video(a):
            if n >= limit:
                continue
            n += 1
        kept.append(a)
    return kept


def format_duration(seconds) -> str:
    """'15 min', '1 hr 33 min', or '' when unknown."""
    try:
        minutes = round(int(seconds) / 60)
    except (TypeError, ValueError):
        return ""
    if minutes <= 0:
        return ""
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} hr {rest} min" if rest else f"{hours} hr"


def is_claimless(a: dict) -> bool:
    """A claimless label, judged on the title the reader sees (Dec 10 2026).

    Until then this read the publisher title, checked before the rewrite: a
    label that Claude turned into a claim stayed barred, and a fallback label
    the rule did not catch on its own ("On Passing Through") took the Lead.
    """
    return is_claimless_short(shown_headline(a))


def lead_block_eligible(a: dict) -> bool:
    """May sit in the lead or a sublead (and so in the email's Lead section).

    The shown title must hold up: a rejected rewrite's fallback label, a
    numbered, dated or newsletter title is board fill only
    (curator.title_health.lead_title_problem)."""
    return (not a.get("shown_yesterday") and not is_claimless(a) and headline_has_claim(a)
            and not lead_title_problem(a))


def email_eligible(a: dict) -> bool:
    """May appear anywhere in the email: not shown yesterday, not a claimless
    label, and not a bare dated column title (media lane picks excepted)."""
    return (not a.get("shown_yesterday") and not is_claimless(a)
            and (a.get("role") == "media" or headline_has_claim(a)))


def _pick_lead(pool: list[dict], n: int) -> list[dict]:
    """The first `n` of an ordered pool, one per source. The first pick (the
    lead) is never an allow-listed dated briefing; those can still be subleads."""
    lead = next((a for a in pool
                 if not is_dated_briefing(a.get("title") or "", a.get("source_name", ""))), None)
    if lead is None:
        return []
    picks, sources = [lead], {lead.get("source_name", "")}
    for a in pool:
        if len(picks) >= n:
            break
        src = a.get("source_name", "")
        if a is lead or src in sources:
            continue
        picks.append(a)
        sources.add(src)
    return picks


def _pick_top(ordered: list[dict], dominant: dict | None) -> list[dict]:
    """Lead + subleads from the ranked lead pool. The dominant story's one
    reserved slot is the first sublead; it takes the Lead only when nothing
    else qualifies."""
    top = _pick_lead(ordered, 1 + SUBLEAD_COUNT - (1 if dominant else 0))
    if dominant:
        top = [a for a in top if a.get("source_name") != dominant.get("source_name")]
        top.insert(1 if top else 0, dominant)
    return top


def highlight_pick(pool: list[dict], now: datetime | None = None) -> dict | None:
    """The newest post from a highlighted source (curator/highlight.py) on its
    first showing, or None. Scandal never takes the reserved slot."""
    picks = [a for a in pool if needs_featured_slot(a, now) and content_kind(a) != "scandal"]
    return min(picks, key=lambda a: age_days(a, now), default=None)


def reserve_highlight(top: list[dict], pick: dict | None, dominant: dict | None) -> list[dict]:
    """Give a highlighted source's new post a sublead (S5, Nov 23 2026).

    It goes right after the Lead (after the dominant story's reserved slot,
    when there is one), the last sublead drops off, and any other pick from
    the same source gives way. It never displaces the Lead; with no Lead it
    takes the Lead itself."""
    if pick is None or any(a["url"] == pick["url"] for a in top):
        return top
    top = [a for a in top if a.get("source_name") != pick.get("source_name")]
    if not top:
        return [pick]
    at = 2 if dominant is not None and len(top) > 1 and top[1] is dominant else 1
    top.insert(at, pick)
    return top[:1 + SUBLEAD_COUNT]


def _build_debate(articles: list[dict], pairings: list[dict],
                  exclude_urls: set | frozenset = frozenset(),
                  notes: list | None = None) -> list[dict]:
    """Side-by-side pairs. Claude's point/counterpoint pairings first; if there
    are none, fall back to the scorer's supportive vs. critical opposing pairs
    (same topic_cluster). Every pair, including cached ones, must pass
    point_counterpoint.validate_pair(). A pair touching `exclude_urls` (the
    Lead) is skipped. Rejections are appended to `notes` for the job
    summary. Returns [] when nothing pairs, so the module is omitted.
    """
    from curator.point_counterpoint import rejection_note, validate_pair
    notes = notes if notes is not None else []
    by_url = {a.get("url"): a for a in articles}
    debates, used = [], set()
    for p in pairings or []:
        # Cached pairings (regenerate_daily.py) carry only title + url, so use
        # the full article dict when we have it.
        point, counter = p.get("point"), p.get("counterpoint")
        point = by_url.get((point or {}).get("url"), point)
        counter = by_url.get((counter or {}).get("url"), counter)
        if not point or not counter:
            continue
        reason = None
        if point.get("shown_yesterday") or counter.get("shown_yesterday"):
            reason = "shown yesterday"
        elif point.get("url") in exclude_urls or counter.get("url") in exclude_urls:
            reason = "a side is the Lead"
        elif point.get("url") in used or counter.get("url") in used:
            reason = "article already paired"
        else:
            # Theses ride along on fresh and newer cached pairings; the
            # shared-name rule relaxes only when both are stated.
            stated = p if ("thesis_a" in p or "thesis_b" in p) else None
            reason = validate_pair(point, counter, stated)
        if reason:
            print(f"  Debate pair dropped by layout ({reason}): "
                  f"{(point.get('title') or '')[:50]} | {(counter.get('title') or '')[:50]}")
            notes.append(rejection_note(point, counter, reason))
            continue
        d = {"topic": p.get("topic", ""), "label_a": "Point", "label_b": "Counterpoint",
             "a": point, "b": counter, "kind": "claude"}
        # Theses ride along when the pairing (fresh or cached) recorded them;
        # the email only shows Claude pairs that state both.
        for key in ("thesis_a", "thesis_b"):
            if key in p:
                d[key] = p.get(key) or ""
        debates.append(d)
        used |= {point.get("url"), counter.get("url")}
        if len(debates) >= DEBATE_MAX_PAIRS:
            return debates

    clusters: dict = {}
    for a in articles:
        if (a.get("opposing_pair") and a.get("url") not in used and not a.get("shown_yesterday")
                and a.get("url") not in exclude_urls):
            clusters.setdefault(a.get("topic_cluster") or "", []).append(a)
    for cluster, group in clusters.items():
        pro = next((a for a in group if a.get("perspective") == "supportive"), None)
        con = next((a for a in group if a.get("perspective") == "critical"), None)
        if not cluster or not pro or not con:
            continue
        reason = validate_pair(pro, con)
        if reason:
            notes.append(rejection_note(pro, con, f"scorer pair: {reason}"))
            continue
        debates.append({"topic": cluster.replace("_", " ").capitalize(),
                        "label_a": "Pro", "label_b": "Con", "a": pro, "b": con,
                        "kind": "scorer"})
        if len(debates) >= DEBATE_MAX_PAIRS:
            break
    return debates


def pulse_line(daily_summary: dict | None) -> str:
    """The complete first sentence of the Daily Pulse, or "".

    No word cap: a cap bisected clauses ("...the PCA's vote on…"). The masthead
    strip wraps, so a long first sentence still reads cleanly.
    """
    if not daily_summary:
        return ""
    plain = (daily_summary.get("paragraphs_plain") or [""])[0] or ""
    if not plain:
        plain = (daily_summary.get("paragraphs_html") or [""])[0] or ""
    return first_sentence(clean_copy(plain))


def updated_label(now: datetime | None = None) -> str:
    """'Updated 2:14 AM ET' from the actual render time."""
    try:
        from zoneinfo import ZoneInfo
        now = now or datetime.now(ZoneInfo("America/New_York"))
        return f"Updated {now.strftime('%-I:%M %p')} ET"
    except Exception:
        return "Updated daily"


def build_homepage_layout(articles: list[dict], pairings: list[dict] | None = None,
                          research_articles: list[dict] | None = None,
                          per_column: int = BOARD_PER_COLUMN,
                          media_items: list[dict] | None = None,
                          daily_summary: dict | None = None) -> dict:
    """Assign articles to homepage v2 sections. Each URL appears at most once.

    `media_items` are the role "media" feed items (main.py splits them off
    before scoring); they only ever reach the Watch and Listen lane.
    `daily_summary` is the Daily Pulse; the lead block follows the stories it
    draws on (curator.editorial.rank_lead_pool).
    """
    # General world news with no faith hook never reaches any lane, even from
    # cached articles scored before the mission gate existed.
    # A bare dated column title ("...: November 3, 2026") is not a headline;
    # it may only reach the page through the media lane.
    articles = [a for a in articles if not is_off_mission(a) and headline_has_claim(a)]
    ranked = sorted((a for a in articles if a.get("url") and a.get("role") != "media"),
                    key=_score, reverse=True)
    # Older repeats stay in the pool with the scorer's soft penalty; only
    # yesterday's picks are barred, and only from the lead block and email.
    fresh = _cap_audio_video(
        [a for a in ranked if not a.get("catholic_capped") and not a.get("mainline_capped")])
    # One story, one slot: same-story copies from other outlets collapse into
    # an "also:" line under the best-ranked one.
    siblings, clustered_away = build_story_clusters(fresh)
    unclustered = fresh  # outlet counts for the dominant-story bar need every copy
    fresh = [a for a in fresh if a["url"] not in clustered_away]

    lead_pool = [a for a in fresh if a.get("source_type") != "world_news" and lead_block_eligible(a)]
    ordered, dominant = rank_lead_pool(lead_pool, daily_summary, unclustered)
    highlighted = highlight_pick(lead_pool)
    top = reserve_highlight(_pick_top(ordered, dominant), highlighted, dominant)

    # The Debate is paired after the lead block is chosen. A pair may take a
    # sublead (that article moves to The Debate and the next pick fills its
    # slot); only a pair touching the Lead itself is dropped (S2, Nov 22 2026).
    debate_notes: list = []
    debate = _build_debate(articles, pairings,
                           exclude_urls={top[0]["url"]} if top else set(),
                           notes=debate_notes)
    debate_urls = {u for d in debate for u in (d["a"]["url"], d["b"]["url"])}
    if any(a["url"] in debate_urls for a in top):
        dominant = dominant if dominant and dominant["url"] not in debate_urls else None
        top = reserve_highlight(
            _pick_top([a for a in ordered if a["url"] not in debate_urls], dominant),
            highlighted if highlighted and highlighted["url"] not in debate_urls else None,
            dominant)
    lead, subleads = (top[0] if top else None), top[1:]
    placed = {a["url"] for a in top} | debate_urls

    research = []
    for r in research_articles or []:
        if r.get("url") and r["url"] not in placed:
            research.append(r)
            placed.add(r["url"])
        if len(research) >= RESEARCH_MAX:
            break

    # Worth Your Time excludes the top of the importance lane: lead block plus
    # the first rows of each board column, so depth picks aren't repeats.
    board_preview = {a["url"] for a in fresh[:1 + SUBLEAD_COUNT + 3 * 6]}
    worth_your_time = select_worth_your_time(articles, exclude_urls=placed | board_preview | clustered_away)
    placed |= {a["url"] for a in worth_your_time}

    # Our own topic video is pinned first in Watch and Listen on the page; a
    # feed copy of the same video is dropped. The feed picks are unchanged (the
    # email shows them all); the page shows HOMEPAGE_PER_SECTION items in total.
    pinned = pinned_video()
    if pinned:
        from frontend.topics_data import TOPICS_BY_SLUG
        pinned["topic_name"] = TOPICS_BY_SLUG.get(pinned["topic_slug"], {}).get("name", "")
    watch_listen = select_watch_and_listen(drop_pinned_duplicates(media_items or [], pinned),
                                           exclude_urls=placed)
    for a in watch_listen:
        a["duration_display"] = format_duration(a.get("duration_seconds"))
    placed |= {a["url"] for a in watch_listen}
    if pinned:
        placed.add(pinned["url"])
    # Podcast feeds and publisher feeds can link one episode with different
    # tracking params, so the board also compares canonical URLs to the lane.
    media_canon = {canonical_url(a["url"]) for a in watch_listen}
    pinned_id = pinned["youtube_id"] if pinned else ""

    columns = {key: [] for key, _ in BOARD_COLUMNS}
    per_source: dict = {}
    for a in sorted(fresh, key=lambda a: board_sort_key(a, unclustered)):
        if a["url"] in placed or canonical_url(a["url"]) in media_canon:
            continue
        if pinned_id and pinned_id in a["url"]:
            continue
        key = board_column(a)
        src_key = (key, a.get("source_name", ""))
        if len(columns[key]) < per_column and per_source.get(src_key, 0) < BOARD_PER_SOURCE:
            columns[key].append(a)
            per_source[src_key] = per_source.get(src_key, 0) + 1
            placed.add(a["url"])

    # The homepage prints only the first HOMEPAGE_PER_SECTION of each column.
    # A title that could not sit in the lead block (a fallback label, a
    # numbered or newsletter title) moves below the column's other headlines,
    # still above sunk scandal and off-mission items. Nothing is removed.
    for key in columns:
        columns[key].sort(key=lambda a: board_sort_key(a, unclustered)[:2]
                          + (lead_title_problem(a) is not None,))
    board = [{"key": key, "label": label, "articles": columns[key]} for key, label in BOARD_COLUMNS]
    # Keep sibling lines only on placed stories, and never repeat a URL that
    # has its own slot (a debate side, say).
    siblings = {
        url: kept for url, sibs in siblings.items()
        if url in placed and (kept := [s for s in sibs if s["url"] not in placed])
    }
    return {
        "lead": lead,
        "subleads": subleads,
        "debate": debate,
        "worth_your_time": worth_your_time,
        "watch_listen": watch_listen,
        # Pinned first Watch and Listen item (page only; not in the email or history).
        "pinned_video": pinned,
        "board": board,
        "research": research,
        "siblings": siblings,
        # Pairs the layout dropped, with the reason (job summary only).
        "debate_notes": debate_notes,
    }


def outbound_articles(layout: dict) -> list[dict]:
    """Every article dict the layout links to, in page order."""
    items = []
    if layout.get("lead"):
        items.append(layout["lead"])
    items += layout.get("subleads", [])
    for col in layout.get("board", []):
        items += col["articles"]
    for d in layout.get("debate", []):
        items += [d["a"], d["b"]]
    items += layout.get("worth_your_time", [])
    items += layout.get("watch_listen", [])
    items += layout.get("research", [])
    return items


def outbound_urls(layout: dict) -> list[str]:
    """Every article URL the layout links to, in page order."""
    return [a["url"] for a in outbound_articles(layout)]
