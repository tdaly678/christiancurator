"""
email_sender.py: builds and sends the daily email via Brevo API.

Email structure follows homepage v2 (frontend/layout.py, P1 Wave 2), trimmed
for the inbox:
  Subject       (from the Daily Pulse's theme or opening line, see build_subject)
  Preheader     (invisible inbox preview: second Pulse sentence, else lead + sublead)
  Top bar       (date · Forwarded? Subscribe)
  Masthead      (Christian Curator wordmark + tagline)
  A note        (one-day editor's note, only on EDITOR_NOTE_DATE in New York)
  The Lead      (lead story + three subleads, by importance)
  Daily Pulse   (plain lead + subleads fallback when the Claude summary failed)
  The Debate    (Claude point/counterpoint pairs only, omitted when none)
  Board         (News / Commentary & Debate / Church & Theology, 3 each)
  CTA box       (see all of today's headlines on the site)
  Worth Your Time (depth lane, 3 picks)
  Watch and Listen (2 picks: a video and a podcast when both exist)
  Go Deeper (rotating topic spotlight), forward nudge, footer

Every headline links straight to the article URL. Links to christiancurator.com
carry UTM parameters (utm_content = section; add_email_utm() is the final pass
that covers every site link); publisher links stay clean.
"""

import html
import os
import json
import re
import requests
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

from curator.email_skip_dates import EMAIL_SKIP_DATES
from frontend.pulse_block import PULSE_ANCHOR, retarget_pulse_links

load_dotenv()

BREVO_API_KEY        = os.environ.get("BREVO_API_KEY", "")
BREVO_LIST_ID        = 2
BREVO_SENDER_EMAIL   = os.environ.get("BREVO_SENDER_EMAIL", "")
BREVO_SENDER_NAME    = "Christian Curator"
BREVO_API_URL        = "https://api.brevo.com/v3/emailCampaigns"

DOCS_DIR           = Path(__file__).parent.parent / "docs"
SPOTLIGHT_LOG_PATH = DOCS_DIR / "spotlight_topic_log.json"


# ── Spotlight topic rotation ───────────────────────────────────────────────────

def _load_spotlight_log() -> dict:
    if SPOTLIGHT_LOG_PATH.exists():
        try:
            return json.loads(SPOTLIGHT_LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_spotlight_log(data: dict):
    SPOTLIGHT_LOG_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _get_spotlight_topic() -> dict | None:
    """
    Return the next topic to spotlight, cycling through all topics without
    repeating until every topic has been shown. Records today's pick in
    spotlight_topic_log.json.
    """
    try:
        from frontend.topics_data import TOPICS
    except ImportError:
        return None

    today_iso = date.today().isoformat()
    log = _load_spotlight_log()

    # Already picked today — return same topic
    if today_iso in log:
        slug = log[today_iso]
        return next((t for t in TOPICS if t["slug"] == slug), None)

    # Find slugs already used in last 70 days so the cycle can reset naturally
    cutoff = (date.today() - timedelta(days=70)).isoformat()
    recent_slugs = {v for k, v in log.items() if k >= cutoff}

    # Pick first topic not recently spotlighted; fall back to full list if all used
    candidates = [t for t in TOPICS if t["slug"] not in recent_slugs] or list(TOPICS)
    chosen = candidates[0]

    log[today_iso] = chosen["slug"]
    # Prune log to last 90 days
    log = {k: v for k, v in log.items()
           if k >= (date.today() - timedelta(days=90)).isoformat()}
    _save_spotlight_log(log)
    return chosen


# ── Helpers ────────────────────────────────────────────────────────────────────

SITE_URL = "https://www.christiancurator.com"
EDITION_TZ = ZoneInfo("America/New_York")


def _now_et() -> datetime:
    return datetime.now(EDITION_TZ)


def edition_date() -> date:
    """The edition's calendar date in New York, whatever the runner's clock says."""
    return _now_et().date()


def email_skip_notice() -> str | None:
    """A notice when today's Eastern edition is a no-email date, else None.

    Dates live in curator/email_skip_dates.py. force_email never overrides this.
    """
    day = edition_date().isoformat()
    if day not in EMAIL_SKIP_DATES:
        return None
    return (f"::notice::{day} is a no-email date (curator/email_skip_dates.py): "
            "no daily email is built or sent. The site still publishes.")


SITE_HOSTS = ("christiancurator.com", "www.christiancurator.com")
# One campaign name for every daily email, so GA4 groups all newsletter visits
# under it (the send date is already a GA4 dimension). utm_content, where a
# link has one, names the email section.
EMAIL_UTM = "utm_source=cc_email&utm_medium=email&utm_campaign=daily"


def _site_link(url: str, section: str = "") -> str:
    """Add email UTM parameters to a christiancurator.com URL.

    Publisher URLs are returned unchanged: Brevo's click tracking covers
    those, and their owners should see a clean link. A URL that already has
    a utm_source is returned unchanged, so tagging twice changes nothing.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or host not in SITE_HOSTS:
        return url
    if re.search(r"(?:^|&)utm_source=", parts.query):
        return url
    utm = f"{EMAIL_UTM}&utm_content={section}" if section else EMAIL_UTM
    query = f"{parts.query}&{utm}" if parts.query else utm
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _tag_site_hrefs(fragment: str, section: str) -> str:
    """Apply _site_link() to every href inside a block of HTML (Pulse paragraphs)."""
    def _tag(m):
        url = html.unescape(m.group(1))
        tagged = _site_link(url, section)
        return m.group(0) if tagged == url else f'href="{tagged}"'
    return re.sub(r'href="([^"]+)"', _tag, fragment)


_HREF_RE = re.compile(r"""\bhref=(["'])(.*?)\1""", re.S)


def add_email_utm(html_doc: str) -> str:
    """Final pass over the finished email: every christiancurator.com link
    carries the email UTM parameters, whatever part of the builder wrote it.

    A link a section already tagged keeps its utm_content and is not tagged
    again. An existing query string and a #fragment are kept in place.
    Publisher links, mailto links and Brevo merge tags (unsubscribe, mirror
    and update-profile links, written as {{ ... }} or {% ... %}) are left
    exactly as written.
    """
    def _tag(m):
        raw = m.group(2)
        if "{{" in raw or "{%" in raw or "unsubscribe" in raw.lower():
            return m.group(0)
        url = html.unescape(raw)
        tagged = _site_link(url)
        if tagged == url:
            return m.group(0)
        if "&amp;" in raw:
            tagged = tagged.replace("&", "&amp;")
        return f"href={m.group(1)}{tagged}{m.group(1)}"
    return _HREF_RE.sub(_tag, html_doc)


def _article_link(url: str) -> str:
    """Link straight to the article.

    Emails used to link to homepage anchors (/#a<hash>), but the next morning's
    re-render removes those anchors, so late or forwarded opens landed on a
    different day's page. If an article has no URL, fall back to today's
    dated archive page, which never changes.
    """
    if url:
        return url
    return _site_link(f"{SITE_URL}/archive/{date.today().isoformat()}/", "archive")


def _clip(text: str, limit: int) -> str:
    """Collapse whitespace and cut to `limit` characters on a word boundary."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


SUBJECT_MAX = 80    # never cut with an ellipsis; a candidate over this is skipped
SUBJECT_MIN = 25
PREHEADER_MAX = 90

# Words a subject line never leads with, on top of headline_voice.SCANDAL_RE.
_SUBJECT_AVOID_RE = re.compile(
    r"\b(predators?|exploitation|sex(?:ual)? abuse|convict(?:ed|ion)s?|"
    r"guilty|charges?|killed|deaths?|disaster|outrage|shocking|slams?)\b", re.I)
# Time fillers and hedges dropped to save characters ("is talking today about").
_SUBJECT_FILLER_RE = re.compile(r"\s*\b(?:today|this week|this morning|actually|again)\b", re.I)
# A later clause that leans on the one before it ("whether that trade ...").
_DEPENDENT_RE = re.compile(r"^(?:whether|that|this|these|those|it|its|they|who|which|"
                           r"what|where|when|how|why|so|because|while)\b", re.I)
# Clause breaks inside the first Pulse sentence.
_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:[,;:]\s+(?:and|but|or)\s+|[;:]\s+|,\s+)")
# "Evangelical writers are pressing on ...", "The church is asking whether ..."
_LEAD_IN_RE = re.compile(
    r"^(?:(?:evangelical |christian |reformed )?(?:writers|pastors|scholars|thinkers|"
    r"theologians|voices|evangelicals|christians)|the church|the conversation)\s+"
    r"(?:is|are)\s+(?:being\s+)?\w+(?:ing|ed)(?:\s+(?:about|on|over|with))?\s+",
    re.I)


def _subject_text(text: str) -> str:
    """Plain, dash-free, single-line copy with no closing period or ellipsis."""
    from frontend.text import clean_copy
    s = clean_copy(text).replace("!", "")
    s = re.sub(r"[\s.…]+$", "", s).strip(" ,;:")
    return s[:1].upper() + s[1:] if s else ""


def _subject_ok(s: str) -> bool:
    """RealClear voice check: fits whole, no emoji or promo, never scandal-led."""
    from curator.headline_voice import SCANDAL_RE, hard_reject
    return (SUBJECT_MIN <= len(s) <= SUBJECT_MAX
            and "…" not in s and "..." not in s
            and hard_reject(s) is None
            and not SCANDAL_RE.search(s)
            and not _SUBJECT_AVOID_RE.search(s))


def _defill(s: str) -> str:
    s = _SUBJECT_FILLER_RE.sub("", s)
    s = re.sub(r"^\s*[,;:]\s*", "", s)
    s = re.sub(r",\s*,", ",", s)
    return re.sub(r"\s+([,;:])", r"\1", " ".join(s.split())).strip(" ,;:")


def subject_candidates(sentence: str) -> list[str]:
    """Subject lines derived from the Pulse's first sentence, best first.

    The whole sentence, then its leading clauses, each with time fillers
    dropped; then the same with the "writers are arguing about" lead-in
    removed; last, any later clause that stands on its own. Nothing is ever
    cut mid-clause.
    """
    sentence = _subject_text(sentence)
    if not sentence:
        return []
    clauses = [c for c in _CLAUSE_SPLIT_RE.split(sentence) if c]
    plain = [sentence, _defill(sentence)]
    plain += [_defill(", ".join(clauses[:k])) for k in range(len(clauses) - 1, 0, -1)]
    later = [_defill(re.sub(r"^(?:and|but|or)\s+", "", c, flags=re.I)) for c in clauses[1:]]
    later = [c for c in later if not _DEPENDENT_RE.match(c)]
    out = []
    for c in plain + [_LEAD_IN_RE.sub("", c) for c in plain] + later:
        c = _subject_text(c)
        if c and c not in out:
            out.append(c)
    return out


def build_subject(daily_summary: dict | None, today: date | None = None) -> str:
    """Email subject from the Daily Pulse, not the lead headline (Tom, 2026-11-09).

    1. The Pulse's own `subject` (Claude writes it with the paragraphs).
    2. The Pulse's first sentence, shortened by whole clauses (subject_candidates).
    3. The day's first Pulse theme: "Today's conversation: church membership".
    4. "Christian Curator · November 9, 2026" when there is no Pulse.
    Every line must pass _subject_ok(): 25 to 80 characters with no ellipsis,
    no emoji, promo or "!", no em dashes, and no scandal or crime word.
    """
    from frontend.layout import pulse_line
    today = today or date.today()
    fallback = f"Christian Curator · {today.strftime('%B %-d, %Y')}"
    if not daily_summary or daily_summary.get("fallback"):
        return fallback
    candidates = [_subject_text(daily_summary.get("subject") or "")]
    candidates += subject_candidates(pulse_line(daily_summary))
    for theme in (daily_summary.get("themes") or [])[:1]:
        candidates.append(_subject_text(f"Today's conversation: {theme}"))
    return next((c for c in candidates if c and _subject_ok(c)), fallback)


def build_preheader(layout: dict, daily_summary: dict | None,
                    today: date | None = None) -> str:
    """Inbox preview line (plain text). The subject comes from the Pulse's
    opening, so this is the Pulse's next sentence that is not scandal-led (or
    none). With no Pulse it is the lead and first sublead headlines. On the
    editor's note day it is the note's first sentence.
    """
    from curator.headline_voice import SCANDAL_RE
    from frontend.text import clean_copy, split_sentences
    if (today or edition_date()) == EDITOR_NOTE_DATE:
        return EDITOR_NOTE_PREHEADER
    if daily_summary and not daily_summary.get("fallback"):
        plain = (daily_summary.get("paragraphs_plain") or [""])[0] or ""
        for sentence in split_sentences(clean_copy(plain))[1:]:
            if not (SCANDAL_RE.search(sentence) or _SUBJECT_AVOID_RE.search(sentence)):
                return _clip(sentence, PREHEADER_MAX)
        return ""
    heads = [_clip(a.get("rewritten_title") or a.get("title") or "", 60)
             for a in [layout.get("lead") or {}] + layout.get("subleads", [])[:1]]
    heads = [t for t in heads if t]
    return f"Leading: {' | '.join(heads)}" if heads else ""


def fallback_pulse(layout: dict) -> dict | None:
    """A plain Pulse built from the lead block, for days the Claude summary
    failed, so the email never opens straight into headlines."""
    lead = layout.get("lead")
    if not lead:
        return None
    def _t(a):
        return html.escape(a.get("rewritten_title") or a.get("title") or "", quote=False)
    text = f"Today&rsquo;s lead: {_t(lead)}"
    if lead.get("source_name"):
        text += f" ({html.escape(lead['source_name'], quote=False)})"
    text += "."
    subs = [_t(a) for a in layout.get("subleads", [])[:2] if _t(a)]
    if subs:
        text += f" Also leading: {' and '.join(subs)}."
    return {"paragraphs_html": [text], "fallback": True}


# Email-only caps; the homepage layout keeps its own sizes.
EMAIL_BOARD_PER_COLUMN = 3  # headlines per board section
EMAIL_WYT_MAX          = 3  # Worth Your Time picks
EMAIL_WATCH_LISTEN_MAX = 2  # Watch and Listen picks


def _email_watch_listen(picks: list[dict]) -> list[dict]:
    """First pick, plus the first pick of the other format when there is one."""
    if len(picks) <= EMAIL_WATCH_LISTEN_MAX:
        return picks
    first = picks[0]
    other = next((a for a in picks[1:] if a.get("media_format") != first.get("media_format")),
                 picks[1])
    return [first, other]


def _email_debate(debates: list[dict]) -> list[dict]:
    """Only Claude point/counterpoint pairs (validated in build_homepage_layout),
    and only with both theses when the pairing recorded them. The scorer's
    Pro/Con fallback is fine on the page but costs trust in an inbox."""
    keep = []
    for d in debates:
        if d.get("kind") != "claude":
            continue
        if ("thesis_a" in d or "thesis_b" in d) and not (
                (d.get("thesis_a") or "").strip() and (d.get("thesis_b") or "").strip()):
            continue
        keep.append(d)
    return keep


def _email_layout(articles: list[dict], research_articles: list[dict] = None,
                  layout: dict = None, daily_summary: dict = None) -> dict:
    """The homepage v2 layout, trimmed for email.

    main.py passes the layout render_html() returned so the email matches the
    page exactly; send_email.py (cached run) rebuilds it from the cached
    pairings and media items in output/articles.json.
    """
    from frontend.layout import build_homepage_layout, email_eligible
    if layout is None:
        layout = build_homepage_layout(articles, None, research_articles,
                                       daily_summary=daily_summary)
    # Every email slot skips yesterday's picks, claimless labels and bare
    # dated column titles; the layout already keeps all three out of the lead
    # and subleads (and dated titles off the board).
    ok = lambda items: [a for a in items or [] if email_eligible(a)]
    return {
        **layout,
        "board": [{**col, "articles": ok(col["articles"])[:EMAIL_BOARD_PER_COLUMN]}
                  for col in layout.get("board", [])],
        "debate": _email_debate([d for d in layout.get("debate") or []
                                 if email_eligible(d["a"]) and email_eligible(d["b"])]),
        "worth_your_time": ok(layout.get("worth_your_time"))[:EMAIL_WYT_MAX],
        "watch_listen": _email_watch_listen(ok(layout.get("watch_listen"))),
    }


# ── Section renderers ──────────────────────────────────────────────────────────

_LABEL_STYLE = ("font-size:9px;font-weight:700;text-transform:uppercase;"
                "letter-spacing:0.18em;color:#888;border-bottom:2.5px solid #1a1a1a;"
                "padding-bottom:8px;margin-bottom:0;")


def _byline(a: dict, show_author: bool = True) -> str:
    author = (a.get("author") or "").strip()
    source = (a.get("source_name") or "").strip()
    if show_author and author and author.lower() != source.lower():
        return f"{author} &nbsp;·&nbsp; {source}"
    return source


def _headline_row(a: dict, size: int, last: bool, show_author: bool = True) -> str:
    title  = a.get("rewritten_title") or a.get("title") or ""
    href   = _article_link(a.get("url") or "")
    border = "" if last else "border-bottom:1px solid #eceae6;"
    pad    = 14 if size >= 16 else 9
    return f"""
      <div style="padding:{pad}px 0;{border}">
        <a href="{href}" target="_blank"
           style="font-family:Georgia,'Times New Roman',serif;font-size:{size}px;
                  font-weight:600;line-height:1.35;color:#1a1a1a;text-decoration:none;
                  display:block;margin-bottom:3px;">
          {title}
        </a>
        <div style="font-size:10.5px;color:#aaa;letter-spacing:0.03em;font-variant:small-caps;">{_byline(a, show_author)}</div>
      </div>"""


def _render_lead(layout: dict) -> str:
    """Lead story large, then the three subleads."""
    lead = layout.get("lead")
    if not lead:
        return ""
    title = lead.get("rewritten_title") or lead.get("title") or ""
    href  = _article_link(lead.get("url") or "")
    subs  = layout.get("subleads", [])
    rows  = "".join(_headline_row(a, 16, last=(i == len(subs) - 1)) for i, a in enumerate(subs))
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}">The Lead</div>
      <div style="padding:16px 0 12px;border-bottom:1px solid #d8d4cd;">
        <a href="{href}" target="_blank"
           style="font-family:Georgia,'Times New Roman',serif;font-size:24px;
                  font-weight:600;line-height:1.2;color:#1a1a1a;text-decoration:none;
                  display:block;margin-bottom:6px;">
          {title}
        </a>
        <div style="font-size:11px;color:#999;letter-spacing:0.03em;font-variant:small-caps;">{_byline(lead)}</div>
      </div>
      {rows}
    </div>"""


def _render_board(layout: dict) -> str:
    """The three board columns, stacked: Church & Theology, Commentary & Debate, News."""
    sections = ""
    for col in layout.get("board", []):
        arts = col["articles"]
        if not arts:
            continue
        rows = "".join(_headline_row(a, 14, last=(i == len(arts) - 1), show_author=False)
                       for i, a in enumerate(arts))
        sections += f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}">{col['label'].replace('&', '&amp;')}</div>
      {rows}
    </div>"""
    return sections


def _render_debate(layout: dict) -> str:
    """Point / counterpoint pairs, side by side; omitted when nothing pairs."""
    debates = layout.get("debate") or []
    if not debates:
        return ""

    def _cell(a: dict, label: str, color: str) -> str:
        title = a.get("rewritten_title") or a.get("title") or ""
        return f"""
          <td width="50%" valign="top" style="padding:10px 12px;background:#fff;border:1px solid #e0ddd8;border-top:3px solid {color};">
            <div style="font-size:9px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;color:{color};margin-bottom:4px;">{label}</div>
            <a href="{_article_link(a.get('url') or '')}" target="_blank"
               style="font-family:Georgia,'Times New Roman',serif;font-size:14px;font-weight:600;
                      line-height:1.35;color:#1a1a1a;text-decoration:none;display:block;margin-bottom:3px;">{title}</a>
            <div style="font-size:10.5px;color:#aaa;font-variant:small-caps;">{_byline(a, False)}</div>
          </td>"""

    pairs = ""
    for d in debates:
        topic = f'<div style="font-family:Georgia,serif;font-style:italic;font-size:14px;color:#555;margin:14px 0 6px;">{d["topic"]}</div>' if d.get("topic") else '<div style="height:14px;"></div>'
        pairs += f"""
      {topic}
      <table width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate;border-spacing:6px 0;">
        <tr>{_cell(d['a'], d['label_a'], '#2C4A2E')}{_cell(d['b'], d['label_b'], '#8B4513')}</tr>
      </table>"""
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}color:#8B1A1A;border-bottom-color:#8B1A1A;">The Debate</div>
      {pairs}
    </div>"""


def _render_worth_your_time(layout: dict) -> str:
    """Depth lane: slower formative reads."""
    picks = layout.get("worth_your_time") or []
    if not picks:
        return ""
    rows = "".join(_headline_row(a, 15, last=(i == len(picks) - 1)) for i, a in enumerate(picks))
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}">Worth Your Time</div>
      {rows}
    </div>"""


def _render_watch_listen(layout: dict) -> str:
    """Media lane: a few videos and podcast episodes, format and length up front."""
    picks = layout.get("watch_listen") or []
    if not picks:
        return ""
    rows = []
    for i, a in enumerate(picks):
        fmt = "Video" if a.get("media_format") == "video" else "Podcast"
        if a.get("duration_display"):
            fmt += f" &nbsp;·&nbsp; {a['duration_display']}"
        border = "" if i == len(picks) - 1 else "border-bottom:1px solid #eceae6;"
        rows.append(f"""
      <div style="padding:9px 0;{border}">
        <div style="font-size:9.5px;font-weight:700;text-transform:uppercase;letter-spacing:0.14em;
                    color:#2C4A2E;margin-bottom:3px;">{fmt}</div>
        <a href="{_article_link(a.get("url") or "")}" target="_blank"
           style="font-family:Georgia,'Times New Roman',serif;font-size:15px;
                  font-weight:600;line-height:1.35;color:#1a1a1a;text-decoration:none;
                  display:block;margin-bottom:3px;">
          {html.escape(a.get("title") or "", quote=False)}
        </a>
        <div style="font-size:10.5px;color:#aaa;letter-spacing:0.03em;font-variant:small-caps;">{_byline(a, False)}</div>
      </div>""")
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}">Watch and Listen</div>
      {"".join(rows)}
    </div>"""


def _render_pulse(daily_summary: dict | None) -> str:
    """The Daily Pulse paragraphs, or "" when the summary is missing/empty."""
    if not daily_summary:
        return ""
    paragraphs = [p for p in (daily_summary.get("paragraphs_html") or []) if p and p.strip()]
    if not paragraphs:
        return ""
    slug = daily_summary.get("slug") or date.today().isoformat()
    body = "".join(
        f'<p style="margin:0 0 12px;font-family:Georgia,\'Times New Roman\',serif;'
        f'font-size:15px;line-height:1.6;color:#333;">{_tag_site_hrefs(retarget_pulse_links(p), "pulse")}</p>'
        for p in paragraphs
    )
    # The full Pulse sits at the top of the day's edition page. The fallback
    # Pulse is email only, so it gets no link.
    more = "" if daily_summary.get("fallback") else f"""
      <a href="{_site_link(f"{SITE_URL}/archive/{slug}/#{PULSE_ANCHOR}", "pulse")}"
         style="font-size:12px;color:#2C4A2E;font-weight:700;text-decoration:none;">
        Read today&rsquo;s Pulse on the site &rarr;
      </a>"""
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="font-size:9px;font-weight:700;text-transform:uppercase;
                  letter-spacing:0.18em;color:#888;border-bottom:2.5px solid #1a1a1a;
                  padding-bottom:8px;margin-bottom:14px;">
        The Daily Pulse
      </div>
      {body}{more}
    </div>"""


def _render_cta() -> str:
    """Primary CTA, right below the board: the email shows a few headlines per
    section, the front page has the rest."""
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="background:#f3f1ed;border:1px solid #e0ddd8;border-radius:6px;
                  padding:22px 20px;text-align:center;">
        <div style="font-size:12px;color:#888;margin-bottom:6px;letter-spacing:0.04em;
                    text-transform:uppercase;font-weight:600;">
          The email has the top few
        </div>
        <div style="font-family:Georgia,'Times New Roman',serif;font-size:18px;
                    font-weight:600;color:#1a1a1a;line-height:1.3;margin-bottom:18px;">
          Theology &nbsp;·&nbsp; Church Life &nbsp;·&nbsp; Culture &nbsp;·&nbsp; World News
        </div>
        <a href="{_site_link(f"{SITE_URL}/", "cta")}"
           style="display:inline-block;background:#2C4A2E;color:#fff;
                  font-size:14px;font-weight:700;padding:13px 32px;
                  border-radius:4px;text-decoration:none;letter-spacing:0.03em;">
          See all of today&rsquo;s headlines on the front page &rarr;
        </a>
      </div>
    </div>"""


# One-day editor's note (Tom approved this copy for the Nov 11, 2026 email only).
EDITOR_NOTE_DATE = date(2026, 11, 11)
EDITOR_NOTE_TOPIC = "biblical-literacy"   # Go Deeper skips this topic that day
EDITOR_NOTE_PREHEADER = ("We added charts and a survey tracker to our page on "
                         "biblical literacy.")
_NOTE_PAGE = f"{SITE_URL}/topics/biblical-literacy/"
_NOTE_P1 = (
    "We added charts and a survey tracker to our page on biblical literacy. It now "
    "places the latest studies next to each other: how many people say the Bible "
    "matters, how often they read it, and what churchgoers knew on Lifeway "
    "Research's recent quiz. Each survey keeps its own question and sample, so a "
    "rise in one measure is not treated as a contradiction of a decline in another.")
_NOTE_P2 = (
    "The daily edition itself has been tightened as well. Stories are ranked and "
    "titled more carefully, the email subject now follows the day's conversation "
    "rather than a single headline, and more of the sources we already follow now "
    "reach the digest each morning. Today's headlines are below, and the rest of "
    "the board is on the front page.")


def _render_editor_note(today: date) -> str:
    """The one-day note under the masthead, or "" on every other date."""
    if today != EDITOR_NOTE_DATE:
        return ""
    para = ("margin:0 0 10px;font-family:Georgia,'Times New Roman',serif;"
            "font-size:15px;line-height:1.6;color:#333;")
    link = "font-size:12px;color:#2C4A2E;font-weight:700;text-decoration:none;"
    page = _site_link(_NOTE_PAGE, "note")
    tracker = _site_link(f"{_NOTE_PAGE}#survey-tracker", "note")
    front = _site_link(f"{SITE_URL}/", "note")
    cta = _site_link(_NOTE_PAGE, "note_cta")
    return f"""
    <div style="padding:24px 28px 0;">
      <div style="{_LABEL_STYLE}margin-bottom:14px;">A note</div>
      <div style="font-family:Georgia,'Times New Roman',serif;font-size:21px;
                  font-weight:600;line-height:1.25;color:#1a1a1a;margin-bottom:10px;">
        Bible reading surveys, set side by side
      </div>
      <p style="{para}">{html.escape(_NOTE_P1, quote=False)}</p>
      <div style="margin:0 0 16px;">
        <a href="{page}" style="{link}">Read the biblical literacy page</a>
        <span style="font-size:12px;color:#bbb;">&nbsp;&middot;&nbsp;</span>
        <a href="{tracker}" style="{link}">Survey tracker</a>
      </div>
      <p style="{para}">{html.escape(_NOTE_P2, quote=False)}</p>
      <div style="margin:0 0 18px;">
        <a href="{front}" style="{link}">Front page</a>
      </div>
      <div style="text-align:center;padding-bottom:4px;">
        <a href="{cta}"
           style="display:inline-block;background:#2C4A2E;color:#fff;
                  font-size:14px;font-weight:700;padding:13px 32px;
                  border-radius:4px;text-decoration:none;letter-spacing:0.03em;">
          Read the biblical literacy page
        </a>
      </div>
    </div>"""


def _render_go_deeper(topic: dict) -> str:
    """Rotating topic spotlight card."""
    if not topic:
        return ""

    name     = topic.get("name", "")
    slug     = topic.get("slug", "")
    category = topic.get("category", "")
    question = topic.get("hook", "")
    summary  = topic.get("summary") or topic.get("hook", "")
    url      = _site_link(f"{SITE_URL}/topics/{slug}/", "go_deeper")

    return f"""
    <div style="padding:28px 28px 0;">
      <div style="border:1px solid #e0ddd8;border-radius:6px;overflow:hidden;">

        <div style="background:#2C4A2E;padding:10px 18px;">
          <div style="font-size:9px;font-weight:700;text-transform:uppercase;
                      letter-spacing:0.2em;color:#b5ccb8;">
            Go Deeper &nbsp;·&nbsp; Topic Spotlight
          </div>
        </div>

        <div style="padding:18px 18px 20px;background:#faf9f7;">
          <div style="font-size:9.5px;font-weight:700;text-transform:uppercase;
                      letter-spacing:0.14em;color:#2C4A2E;margin-bottom:7px;">
            {category}
          </div>
          <div style="font-family:Georgia,'Times New Roman',serif;font-size:21px;
                      font-weight:600;line-height:1.2;color:#1a1a1a;margin-bottom:10px;">
            {name}
          </div>
          <div style="font-size:13.5px;color:#555;font-style:italic;line-height:1.65;
                      border-left:2px solid #b5ccb8;padding-left:12px;margin-bottom:16px;">
            {question}
          </div>
          <div style="font-size:13px;color:#444;line-height:1.65;margin-bottom:18px;">
            {summary}
          </div>
          <a href="{url}"
             style="display:inline-block;background:#faf9f7;color:#2C4A2E;
                    font-size:12.5px;font-weight:700;padding:9px 20px;
                    border-radius:4px;text-decoration:none;letter-spacing:0.02em;
                    border:1.5px solid #2C4A2E;">
            Explore this topic &rarr;
          </a>
        </div>

      </div>
    </div>"""


# ── Main builder ───────────────────────────────────────────────────────────────

def build_email_html(articles: list[dict], yesterday_articles: list[dict] = None,
                     daily_summary: dict = None, research_articles: list[dict] = None,
                     layout: dict = None) -> str:

    if isinstance(articles, dict):
        articles = articles.get("articles", [])

    today_long = date.today().strftime("%A, %B %-d, %Y")
    edition    = edition_date()

    spotlight_topic  = _get_spotlight_topic()
    # The editor's note already features this page; skip a duplicate Go Deeper.
    if (edition == EDITOR_NOTE_DATE and spotlight_topic
            and spotlight_topic.get("slug") == EDITOR_NOTE_TOPIC):
        spotlight_topic = None

    # Same picks as the homepage (frontend/layout.py), trimmed for email.
    layout = _email_layout(articles, research_articles, layout, daily_summary)

    preheader = html.escape(build_preheader(layout, daily_summary, edition), quote=False)

    # Never open straight into headlines: if the Claude Pulse is missing,
    # use the plain lead + subleads version.
    if not _render_pulse(daily_summary):
        daily_summary = fallback_pulse(layout)

    note_html           = _render_editor_note(edition)
    lead_html           = _render_lead(layout)
    pulse_html          = _render_pulse(daily_summary)
    board_html          = _render_board(layout)
    debate_html         = _render_debate(layout)
    wyt_html            = _render_worth_your_time(layout)
    watch_listen_html   = _render_watch_listen(layout)
    cta_html            = _render_cta()
    go_deeper_html      = _render_go_deeper(spotlight_topic)

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
</head>
<body style="margin:0;padding:0;background:#e8e5e0;font-family:'Helvetica Neue',Arial,sans-serif;color:#1a1a1a;">

  <div style="display:none;max-height:0;overflow:hidden;font-size:1px;color:#e8e5e0;">
    {preheader}&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;&nbsp;&#8204;
  </div>

  <div style="max-width:600px;margin:0 auto;background:#faf9f7;padding:0 0 40px;">

    <div style="padding:14px 28px 12px;display:table;width:100%;box-sizing:border-box;">
      <div style="display:table-cell;font-size:11px;color:#999;letter-spacing:0.05em;
                  vertical-align:middle;text-transform:uppercase;">
        {today_long}
      </div>
      <div style="display:table-cell;text-align:right;vertical-align:middle;">
        <span style="font-size:11px;color:#aaa;">Forwarded to you?&nbsp;</span>
        <a href="{_site_link(f"{SITE_URL}/#cc-email-box", "subscribe")}"
           style="background:#2C4A2E;color:#fff;font-size:11px;font-weight:700;
                  padding:4px 12px;border-radius:3px;text-decoration:none;
                  display:inline-block;letter-spacing:0.04em;">
          Subscribe Free
        </a>
      </div>
    </div>

    <div style="text-align:center;padding:8px 28px 18px;border-bottom:2.5px solid #1a1a1a;margin:0 28px;">
      <a href="{_site_link(f"{SITE_URL}/", "masthead")}" style="text-decoration:none;">
        <div style="font-family:Georgia,'Times New Roman',serif;font-size:42px;font-weight:600;
                    letter-spacing:-0.02em;color:#1a1a1a;line-height:1;">
          Christian Curator
        </div>
      </a>
      <div style="font-size:10.5px;letter-spacing:0.2em;text-transform:uppercase;
                  color:#aaa;margin-top:9px;font-weight:400;">
        Christian debates from every side
      </div>
      <div style="font-family:Georgia,'Times New Roman',serif;font-size:13px;font-style:italic;
                  color:#888;margin-top:6px;">
        The range of views, fairly told. Curated every day.
      </div>
    </div>

    {note_html}
    {lead_html}
    {pulse_html}
    {debate_html}
    {board_html}
    {cta_html}
    {wyt_html}
    {watch_listen_html}
    {go_deeper_html}

    <div style="padding:20px 28px 0;text-align:center;">
      <div style="font-size:12px;color:#bbb;line-height:1.7;">
        Know a curious Christian who&rsquo;d enjoy this?&nbsp;
        <a href="mailto:?subject=Christian%20Curator%20%E2%80%94%20Daily%20Digest&body=Thought%20you%27d%20enjoy%20this%3A%20https%3A%2F%2Fwww.christiancurator.com%2F"
           style="color:#2C4A2E;font-weight:700;text-decoration:none;">
          Forward this email.
        </a>
      </div>
    </div>

    <div style="margin:24px 28px 0;padding-top:14px;border-top:2.5px solid #1a1a1a;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td style="font-family:Georgia,'Times New Roman',serif;font-size:14px;
                     font-weight:600;color:#1a1a1a;vertical-align:middle;">
            Christian Curator
          </td>
          <td style="text-align:right;vertical-align:middle;">
            <a href="{_site_link(f"{SITE_URL}/", "footer")}"
               style="font-size:11px;color:#aaa;text-decoration:none;font-weight:600;
                      letter-spacing:0.04em;text-transform:uppercase;">
              Visit Site
            </a>
          </td>
        </tr>
      </table>
      <div style="font-size:11px;color:#ccc;margin-top:8px;line-height:1.6;">
        Christian debates from every side.
      </div>
    </div>

  </div>
</body>
</html>"""
    return add_email_utm(html_doc)


# ── File save ──────────────────────────────────────────────────────────────────

def save_email_html(html_content: str) -> str:
    path = DOCS_DIR / "email_draft.html"
    path.write_text(html_content, encoding="utf-8")
    return str(path.resolve())


# ── Send ───────────────────────────────────────────────────────────────────────

# Brevo campaign statuses that mean the list already got (or is getting) the
# email. "draft" (creation worked, sendNow failed) and "suspended" do not count.
SENT_STATUSES = {"sent", "queued", "in_process", "inprocess", "archive"}
PENDING_EMAIL_PATH = Path(__file__).parent.parent / "output" / "email_pending.json"


BREVO_CHECK_RETRY_DELAYS = (5, 20)


class BrevoCheckError(RuntimeError):
    """Brevo could not tell us whether today's email already went out."""


def _campaign_day(campaign: dict) -> date | None:
    """Eastern calendar date a campaign was sent (or scheduled, or created)."""
    for key in ("sentDate", "scheduledAt", "createdAt"):
        value = campaign.get(key)
        if not value:
            continue
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=ZoneInfo("UTC"))
        return stamp.astimezone(EDITION_TZ).date()
    return None


def _campaign_targets_list(campaign: dict, list_id: int) -> bool:
    lists = (campaign.get("recipients") or {}).get("lists") or []
    if lists:
        return list_id in {int(x) for x in lists if str(x).isdigit()}
    # No recipient detail: fall back to our own campaign name.
    return str(campaign.get("name", "")).startswith(BREVO_SENDER_NAME)


def find_sent_campaign(campaigns: list[dict], day: date,
                       list_id: int = BREVO_LIST_ID) -> dict | None:
    """The first campaign already sent to `list_id` on Eastern date `day`."""
    for c in campaigns:
        status = str(c.get("status", "")).replace("-", "_").lower()
        if status not in SENT_STATUSES:
            continue
        if _campaign_day(c) != day:
            continue
        if _campaign_targets_list(c, list_id):
            return c
    return None


def prepare_email(articles: list[dict], yesterday_articles: list[dict] = None,
                  daily_summary: dict = None, research_articles: list[dict] = None,
                  layout: dict = None) -> tuple[str, str]:
    """Build the email, save docs/email_draft.html, return (subject, html)."""
    if isinstance(articles, dict):
        articles = articles.get("articles", [])
    subject      = build_subject(daily_summary)
    html_content = build_email_html(articles, yesterday_articles,
                                    daily_summary=daily_summary,
                                    research_articles=research_articles,
                                    layout=layout)
    path = save_email_html(html_content)
    print(f"  Email HTML saved to: {path}")
    return subject, html_content


def save_pending_email(subject: str, html_content: str, *, force: bool = False,
                       path: Path = PENDING_EMAIL_PATH) -> Path:
    """Hold the built email for scripts/send_daily_email.py (after the commit)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "edition": edition_date().isoformat(),
        "subject": subject,
        "html": html_content,
        "force": bool(force),
    }, ensure_ascii=False), encoding="utf-8")
    return path


# Write calls (create campaign, sendNow). Dec 11 2026: creating the campaign
# got no answer within 30s and the uncaught ReadTimeout failed the step, with
# no way to tell whether Brevo had created the campaign. Writes now wait
# longer, and after a timeout, dropped connection or 5xx they ask Brevo what
# happened before deciding anything, so a retry can never send twice.
BREVO_WRITE_TIMEOUT = (10, 90)  # (connect, read) seconds
BREVO_WRITE_RETRY_DELAYS = (10, 30)
BREVO_STATUS_SETTLE_SECONDS = 5
# Brevo statuses that mean a campaign has not gone to the list yet.
UNSENT_STATUSES = {"draft", "suspended"}


def campaign_name(day: date | None = None) -> str:
    """The Brevo name of the daily campaign, e.g. 'Christian Curator | December 11, 2026'."""
    day = day or edition_date()
    return f"{BREVO_SENDER_NAME} | {day.strftime('%B %-d, %Y')}"


def _status(campaign: dict) -> str:
    return str(campaign.get("status", "")).replace("-", "_").lower()


def _brevo_campaigns() -> list[dict]:
    """List Brevo campaigns (read-only, retried). Raises BrevoCheckError."""
    # The list call is read-only, so a timeout, 429 or 5xx is retried after a
    # pause: a blip here would otherwise hold a published day's email.
    headers = {"accept": "application/json", "api-key": BREVO_API_KEY}
    params = {"type": "classic", "limit": 50, "offset": 0, "sort": "desc",
              "excludeHtmlContent": "true"}
    for delay in (*BREVO_CHECK_RETRY_DELAYS, None):
        try:
            response = requests.get(BREVO_API_URL, params=params, headers=headers, timeout=30)
            response.raise_for_status()
            return response.json().get("campaigns") or []
        except (requests.exceptions.RequestException, ValueError) as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            transient = status is None or status == 429 or status >= 500
            if delay is None or not transient or isinstance(e, ValueError):
                raise BrevoCheckError(f"could not list Brevo campaigns: {e}") from e
            print(f"  Brevo campaign check failed ({e}); retrying in {delay}s.")
            time.sleep(delay)
    return []  # unreachable


def brevo_sent_campaign(day: date | None = None) -> dict | None:
    """Ask Brevo whether today's email already went to the list.

    Brevo is the record of what was sent, so this does not depend on git or on
    any later workflow step having committed. Raises BrevoCheckError when the
    answer is unknown.
    """
    day = day or edition_date()
    return find_sent_campaign(_brevo_campaigns(), day)


def _todays_named_campaigns(campaigns: list[dict], day: date) -> list[dict]:
    """Campaigns carrying today's daily name (drafts included), newest first."""
    name = campaign_name(day)
    return [c for c in campaigns if str(c.get("name", "")).strip() == name]


def _transient(exc: Exception) -> bool:
    """A failure where Brevo may or may not have carried out the request."""
    if isinstance(exc, requests.exceptions.HTTPError):
        status = getattr(exc.response, "status_code", None)
        return status is not None and (status >= 500 or status == 429)
    # Timeouts, dropped or refused connections, TLS errors: no usable answer.
    return isinstance(exc, requests.exceptions.RequestException)


def _create_campaign(payload: dict, headers: dict, day: date) -> tuple[int | None, bool]:
    """Create today's campaign. Returns (campaign_id, already_sent).

    campaign_id is None when nothing could be created safely. already_sent is
    True when Brevo shows today's campaign already went out (a create that
    timed out on our side but that Brevo finished and something then sent, or
    another run).
    """
    delays = list(BREVO_WRITE_RETRY_DELAYS)
    attempt = 0
    while True:
        attempt += 1
        try:
            response = requests.post(BREVO_API_URL, json=payload, headers=headers,
                                     timeout=BREVO_WRITE_TIMEOUT)
            response.raise_for_status()
            campaign_id = response.json().get("id")
            print(f"  Campaign created: ID {campaign_id}")
            return campaign_id, False
        except requests.exceptions.HTTPError as e:
            if not _transient(e):
                print(f"  Brevo campaign creation error: {e}")
                print(f"  Brevo response: {e.response.text}")
                return None, False
            problem = e
        except requests.exceptions.RequestException as e:
            problem = e
        except ValueError as e:
            problem = e  # 2xx with an unreadable body: the campaign may exist

        # The outcome is unknown. Ask Brevo before doing anything else.
        print(f"  Brevo campaign creation got no clear answer ({problem}). "
              "Checking Brevo for today's campaign before retrying.")
        try:
            campaigns = _brevo_campaigns()
        except BrevoCheckError as e:
            print(f"::error::Email not sent: campaign creation outcome unknown and {e}. "
                  "Not retrying, so no duplicate is possible. Check Brevo by hand.")
            return None, False
        todays = _todays_named_campaigns(campaigns, day)
        if any(_status(c) in SENT_STATUSES for c in todays):
            # Includes the odd case where the create call also sent it.
            print("  Brevo shows today's campaign already sent. Not sending again.")
            return None, True
        # Any unsent draft with today's name is today's email (an earlier
        # attempt that created it but never sent it), so reuse it.
        new_drafts = [c for c in todays if _status(c) in UNSENT_STATUSES]
        if new_drafts:
            campaign_id = new_drafts[0].get("id")
            print(f"  Brevo did create the campaign (draft ID {campaign_id}). Using it.")
            return campaign_id, False
        if not delays:
            print(f"::error::Email not sent: Brevo campaign creation failed {attempt} times "
                  f"({problem}) and no campaign was created.")
            return None, False
        delay = delays.pop(0)
        print(f"  No campaign was created. Retrying in {delay}s.")
        time.sleep(delay)


def _send_now(campaign_id: int, headers: dict, subject: str) -> bool:
    """Send a created campaign. After an unclear answer, checks its status."""
    send_url = f"{BREVO_API_URL}/{campaign_id}/sendNow"
    delays = list(BREVO_WRITE_RETRY_DELAYS)
    while True:
        try:
            response = requests.post(send_url, headers=headers, timeout=BREVO_WRITE_TIMEOUT)
            response.raise_for_status()
            print(f"  Email sent successfully via Brevo: '{subject}'")
            return True
        except requests.exceptions.HTTPError as e:
            status = getattr(e.response, "status_code", None)
            if not _transient(e) and status != 429:
                print(f"  Brevo send error: {e}")
                print(f"  Brevo response: {e.response.text}")
                print(f"  Campaign was created (ID {campaign_id}). Log into Brevo to send manually.")
                return False
            problem = e
        except requests.exceptions.RequestException as e:
            problem = e

        print(f"  Brevo sendNow got no clear answer ({problem}). Checking the campaign status.")
        # Give Brevo a moment to move the campaign out of draft before looking.
        time.sleep(BREVO_STATUS_SETTLE_SECONDS)
        try:
            campaigns = _brevo_campaigns()
        except BrevoCheckError as e:
            print(f"::error::Send outcome unknown for campaign {campaign_id}: {e}. "
                  "Not retrying, so no duplicate is possible. Check Brevo by hand.")
            return False
        match = next((c for c in campaigns if str(c.get("id")) == str(campaign_id)), None)
        state = _status(match) if match else ""
        if state in SENT_STATUSES:
            print(f"  Campaign {campaign_id} is {state}: the email went out.")
            return True
        if state not in UNSENT_STATUSES:
            print(f"::error::Send outcome unknown for campaign {campaign_id} "
                  f"(status {state or 'not listed'}). Not retrying. Check Brevo by hand.")
            return False
        if not delays:
            print(f"::error::Email not sent: campaign {campaign_id} is still {state} after "
                  "retries. Log into Brevo to send it manually.")
            return False
        delay = delays.pop(0)
        print(f"  Campaign {campaign_id} is still {state}. Retrying sendNow in {delay}s.")
        time.sleep(delay)


def send_campaign(subject: str, html_content: str, *, force: bool = False) -> bool:
    """Create and send the Brevo campaign. True only when Brevo accepted the send.

    Unless `force`, refuses when Brevo already shows a campaign sent to the list
    on today's Eastern date, and refuses when Brevo cannot be asked (fails
    closed: a missed email can be sent by hand, a duplicate cannot be unsent).
    On a date in curator/email_skip_dates.py it never calls Brevo, even with
    `force`, and returns False (nothing was sent).

    Timeouts, dropped connections and 5xx on the create or sendNow call are
    reconciled against Brevo's campaign list (Dec 11 2026). A retry happens
    only when Brevo shows the earlier call did not take effect.
    """
    skip = email_skip_notice()
    if skip:
        print(skip)
        return False
    if not BREVO_API_KEY:
        print("  Warning: BREVO_API_KEY not set. Skipping email send.")
        return False
    if not BREVO_SENDER_EMAIL:
        print("  Warning: BREVO_SENDER_EMAIL not set. Skipping email send.")
        return False

    day = edition_date()
    if not force:
        try:
            already = brevo_sent_campaign(day)
        except BrevoCheckError as e:
            print(f"::error::Email not sent: {e}. Nothing was sent, so no duplicate is "
                  "possible. Rerun the workflow with force_email once Brevo answers, "
                  "after checking Brevo by hand.")
            return False
        if already:
            print(f"  Email already sent today (Brevo campaign {already.get('id')}, "
                  f"'{already.get('name', '')}', status {already.get('status')}). "
                  "Not sending again. Use force_email to send anyway.")
            return False

    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json",
    }
    payload = {
        "name": campaign_name(day),
        "subject": subject,
        "sender": {"name": BREVO_SENDER_NAME, "email": BREVO_SENDER_EMAIL},
        "type": "classic",
        "htmlContent": html_content,
        "recipients": {"listIds": [BREVO_LIST_ID]},
    }

    campaign_id, already_sent = _create_campaign(payload, headers, day)
    if already_sent:
        # The list already has today's email, which is the outcome we want.
        return True
    if campaign_id is None:
        return False
    return _send_now(campaign_id, headers, subject)


def send_email(articles: list[dict], yesterday_articles: list[dict] = None,
               daily_summary: dict = None, research_articles: list[dict] = None,
               layout: dict = None, force: bool = False) -> bool:
    subject, html_content = prepare_email(articles, yesterday_articles,
                                          daily_summary=daily_summary,
                                          research_articles=research_articles,
                                          layout=layout)
    return send_campaign(subject, html_content, force=force)
