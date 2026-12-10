"""
title_health.py: what the reader sees at the top of the front page (Dec 10 2026).

Tom, Dec 10 2026: title rewriting "broke again". It had not. The rewriter
accepted 81% of the titles it was sent that morning. But the Lead was the raw
publisher label "On Passing Through" and the first sublead was a sentence case
question, so the top of the page looked unrewritten. The earlier fixes (Dec 5,
Dec 6) measured the rewriter's accepted share of SENT titles. Nothing measured
or protected the slots the reader judges by, so whether the top looked
rewritten depended on which kind of article won the Lead that day.

This module has no API client, so the layout, main.py and the check script
can all import it:

  title_status(article)        rewritten / kept / unchanged / fallback / raw
  lead_title_problem(article)  why the shown title may not sit in the lead
                               block (or at the top of a board column), or None
  visible_title_health(layout) counts for the lead, subleads and the first
                               headlines of each board column
  evaluate(report, ...)        the failures and warnings
                               scripts/check_title_health.py reports

curator.title_rewriter sets article["rewrite_status"] for every article it
handles: "accepted" (a rewrite that changed the title), "unchanged" (the reply
equals the publisher title), "kept" (never sent by design: question, podcast,
highlight, roundup, newsletter), "rejected" (a guard refused the reply),
"error" (the API call failed) or "no_summary" (nothing to ground a rewrite on).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from curator.headline_voice import (
    ISSUE_NUMBER_RE, has_leading_serial, is_claimless_short, is_dated_column_title,
    normalize_title, rewrite_rejection, shown_headline, voice_adjustments,
)

# The job fails (GitHub emails Tom) below this accepted share of sent titles.
FAIL_ACCEPTED_RATE = 0.60
# A warning when fewer than this share of the visible slots show a rewrite or
# a title kept by design.
WARN_VISIBLE_OK_SHARE = 0.50
# The health file must come from this run. The pipeline job is capped at 60
# minutes and the check runs at its end.
MAX_HEALTH_AGE_HOURS = 3
# Headlines per board column that the homepage prints
# (frontend.layout.HOMEPAGE_PER_SECTION; a test keeps the two equal).
VISIBLE_PER_COLUMN = 5

STATUSES = ("rewritten", "kept", "unchanged", "fallback", "raw")
_STATUS_BY_REWRITE = {
    "accepted": "rewritten", "kept": "kept", "unchanged": "unchanged",
    "rejected": "fallback", "error": "fallback", "no_summary": "raw",
}

# Rejections that mean Claude found no claim to state. The publisher title
# that is shown in its place is a label too, so it stays out of the lead block.
NO_CLAIM_REJECTIONS = frozenset((
    "META_REPLY", "DEMOTE_CLAIMLESS_SHORT", "EMPTY", "HARD_REJECT_DATED_COLUMN",
    "REWRITE_KEEPS_COLUMN_NAME",
))
_LABEL_KEEPS = frozenset(("KEEP_ROUNDUP", "KEEP_NEWSLETTER"))


def title_status(article: dict) -> str:
    """How the shown title came about, from the fields title_rewriter sets."""
    status = _STATUS_BY_REWRITE.get(article.get("rewrite_status") or "")
    if status:
        return status
    if article.get("rewrite_rejected"):          # rows and caches from before Dec 10 2026
        return "fallback"
    if article.get("rewrite_skipped"):
        return "kept"
    return "raw"


def lead_title_problem(article: dict) -> str | None:
    """Why the title a reader would see may not sit in the lead block, or None.

    Judged on the DISPLAYED title (rewritten_title or title), after the
    rewrite has run. The article stays on the page; the layout only keeps it
    out of the Lead and subleads and below the stronger headlines of its
    board column.

      FALLBACK_NO_CLAIM     the rewrite was refused because Claude found no
                            claim (a label or a refusal), so the publisher
                            label is showing ("On Passing Through")
      FALLBACK_FAILS_VOICE  a rewrite was rejected and the publisher title
                            showing in its place fails the voice gate itself
      NUMBERED              the publisher title opens with a serial number or
                            carries an episode or issue number
      NEWSLETTER_LABEL      a roundup or newsletter title, or newsletter voice
      CLAIMLESS             a 2 to 5 word label with no verb
      DATED                 a dated column or show title
    """
    shown = shown_headline(article)
    publisher = article.get("original_title") or article.get("title") or ""
    rejected = article.get("rewrite_rejected")
    if rejected in NO_CLAIM_REJECTIONS:
        return "FALLBACK_NO_CLAIM"
    if rejected and rewrite_rejection(shown):
        return "FALLBACK_FAILS_VOICE"
    if has_leading_serial(publisher) or ISSUE_NUMBER_RE.search(normalize_title(publisher)):
        return "NUMBERED"
    if (article.get("rewrite_skipped") in _LABEL_KEEPS
            or "DEMOTE_FIRST_PERSON_META" in voice_adjustments(shown)):
        return "NEWSLETTER_LABEL"
    if is_claimless_short(shown):
        return "CLAIMLESS"
    if is_dated_column_title(shown):
        return "DATED"
    return None


def visible_slots(layout: dict, per_column: int = VISIBLE_PER_COLUMN) -> list[tuple[str, dict]]:
    """(slot name, article) for the lead, the subleads and the first
    `per_column` headlines of each board column, in page order."""
    slots = []
    if layout.get("lead"):
        slots.append(("lead", layout["lead"]))
    slots += [(f"sublead-{i}", a) for i, a in enumerate(layout.get("subleads") or [], 1)]
    for col in layout.get("board") or []:
        slots += [(f"{col.get('key', 'board')}-{i}", a)
                  for i, a in enumerate((col.get("articles") or [])[:per_column], 1)]
    return slots


def visible_title_health(layout: dict | None, per_column: int = VISIBLE_PER_COLUMN) -> dict:
    """Counts for the slots the reader sees first.

    `ok_share` is the share showing a rewrite or a title kept by design.
    `lead_block` holds the same counts for the lead and subleads alone, and
    `not_rewritten` lists every visible slot that shows a fallback, unchanged
    or raw title, with the reason when there is one.
    """
    slots = visible_slots(layout or {}, per_column)
    counts = {s: 0 for s in STATUSES}
    block = {s: 0 for s in STATUSES}
    listed = []
    lead_status = None
    for name, a in slots:
        status = title_status(a)
        counts[status] += 1
        if name == "lead":
            lead_status = status
        if name == "lead" or name.startswith("sublead"):
            block[status] += 1
        if status in ("fallback", "unchanged", "raw"):
            entry = {"slot": name, "status": status, "title": shown_headline(a)}
            if a.get("rewrite_rejected"):
                entry["reason"] = a["rewrite_rejected"]
            listed.append(entry)
    total = len(slots)
    ok = counts["rewritten"] + counts["kept"]
    return {
        "slots": total,
        **counts,
        "ok_share": round(ok / total, 3) if total else None,
        "lead_status": lead_status,
        "lead_is_fallback": lead_status in ("fallback", "raw"),
        "lead_block": block,
        "per_column": per_column,
        "not_rewritten": listed,
    }


def visible_summary_line(visible: dict) -> str:
    """One log line for main.py."""
    share = visible.get("ok_share")
    return ("  Visible headlines (lead, subleads, first {per_column} of each column): "
            "{slots} slots, {rewritten} rewritten, {kept} kept by design, "
            "{unchanged} unchanged, {fallback} fallback, {raw} raw; lead is {lead}; "
            "rewritten or kept share {share}".format(
                lead=visible.get("lead_status") or "missing",
                share="n/a" if share is None else f"{share:.0%}",
                **{k: visible.get(k, 0) for k in ("per_column", "slots") + STATUSES}))


def visible_warnings(visible: dict | None) -> list[str]:
    """Plain sentences for each visible problem (the check script warns on them)."""
    if not visible or not visible.get("slots"):
        return ["No visible headline counts were recorded for this run."]
    out = []
    if visible.get("lead_is_fallback"):
        out.append("The Lead shows a raw publisher title, not a rewrite.")
    share = visible.get("ok_share")
    if share is not None and share < WARN_VISIBLE_OK_SHARE:
        out.append("Only {n} of {slots} visible headlines ({share:.0%}) show a rewrite or a title "
                   "kept by design (warning below {floor:.0%}).".format(
                       n=visible.get("rewritten", 0) + visible.get("kept", 0),
                       slots=visible["slots"], share=share, floor=WARN_VISIBLE_OK_SHARE))
    return out


def add_visible(path: Path, visible: dict) -> bool:
    """Store the visible counts under "visible" in the run's health file.

    Returns False (and writes nothing) when the file is missing or unreadable:
    the rewriter writes it first, and a stale file must not be made to look new.
    """
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        report["visible"] = visible
        Path(path).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return True
    except (OSError, ValueError) as e:
        print(f"  (visible headline health not written: {e})")
        return False


def _age_hours(run_at: str, now: datetime) -> float | None:
    try:
        then = datetime.strptime(run_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return (now - then).total_seconds() / 3600


def evaluate(report: dict | None, now: datetime | None = None) -> tuple[list[str], list[str]]:
    """(failures, warnings) for a run with title rewriting on.

    `report` is docs/title_rewrite_health.json, or None when it is missing.
    Failures mean rewriting stalled: no file from this run, nothing sent, an
    accepted share under FAIL_ACCEPTED_RATE, or errors with nothing accepted.
    Warnings are about the visible slots (visible_warnings()).
    """
    now = now or datetime.now(timezone.utc)
    if report is None:
        return ["docs/title_rewrite_health.json is missing, so the rewriter did not run."], []
    failures = []
    age = _age_hours(report.get("run_at"), now)
    if age is None:
        failures.append("The health file has no readable run_at time.")
    elif age > MAX_HEALTH_AGE_HOURS or age < -1:
        failures.append(f"The health file is from {report.get('run_at')}, not from this run, "
                        "so the rewriter did not run today.")
    sent = int(report.get("sent") or 0)
    accepted = int(report.get("accepted") or 0)
    errors = int(report.get("errors") or 0)
    if sent == 0:
        failures.append("No titles were sent to the rewriter.")
    else:
        rate = accepted / sent
        if rate < FAIL_ACCEPTED_RATE:
            failures.append(f"Only {accepted} of {sent} rewrites were accepted ({rate:.0%}, "
                            f"the floor is {FAIL_ACCEPTED_RATE:.0%}).")
        if errors and not accepted:
            failures.append(f"{errors} rewrite calls failed and none was accepted.")
    return failures, visible_warnings(report.get("visible"))
