"""The top of the front page must look rewritten, and the run must say when it does not.

Tom, Dec 10 2026: title rewriting "broke again". The rewriter had accepted 81%
of the titles it was sent. The Lead was the raw publisher label "On Passing
Through" (its rewrite was rejected as a claimless label and the fallback still
won the Lead) and the first sublead was a sentence case question. The earlier
fixes measured the rewriter; nothing measured the slots the reader sees.

Covered here:
  - the Dec 10 pool: the fallback label stays out of the lead block, the next
    article with a rewrite leads, and the kept question is shown in Title Case
  - the retry for a claimless rewrite, serial number stripping, a headline
    once mistaken for a refusal, and "unchanged" counted apart from "accepted"
  - the visible counts written to the health file
  - scripts/check_title_health.py: what fails the job and what only warns

No network: the Anthropic client is always a stand-in.

Run: .venv/bin/python -m pytest tests/test_visible_title_health.py
"""
import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from curator import title_health as th  # noqa: E402
from curator import title_rewriter as tr  # noqa: E402
from curator.headline_voice import (  # noqa: E402
    display_title, headline_case, is_sentence_case, strip_leading_serial,
)
from frontend.layout import (  # noqa: E402
    HOMEPAGE_PER_SECTION, build_homepage_layout, lead_block_eligible,
)

_spec = importlib.util.spec_from_file_location(
    "check_title_health", ROOT / "scripts" / "check_title_health.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def _client(monkeypatch, replies):
    """A stand-in client. `replies` is a list (one per call, in order) or a
    function of the prompt. Returns the list of prompts it was sent."""
    prompts = []
    queue = list(replies) if not callable(replies) else None

    def create(**kw):
        prompt = kw["messages"][0]["content"]
        prompts.append(prompt)
        text = replies(prompt) if queue is None else queue.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(text=text)])

    monkeypatch.setattr(tr, "client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(tr.time, "sleep", lambda s: None)
    return prompts


def _art(title, summary, source, score, tags=("theology",), **kw):
    slug = "".join(c if c.isalnum() else "-" for c in title.lower())[:40]
    return {"title": title, "original_title": title, "summary": summary,
            "url": f"https://{source.lower().replace(' ', '')}.example/{slug}",
            "source_name": source, "author": "", "final_score": score, "depth": 6.0,
            "tags": list(tags), **kw}


# ── The Dec 10 pool ──────────────────────────────────────────────────────────

PASSING = "On Passing Through"
QUESTION = "Assisted suicide: Why aren't pro-lifers fighting it too?"
QUESTION_SHOWN = "Assisted Suicide: Why Aren't Pro-Lifers Fighting It Too?"
HAZARDS = "800. The Hazards of Moral Wakefulness"

# Claude's reply by publisher title. The first two are bare labels on the
# first call and on the retry, as in the Dec 10 log.
REPLIES = {
    PASSING: "Christian Responsibility in Exile",
    HAZARDS: "The Hazards of Moral Wakefulness",
    "Read Well to Live Well": "Good Stories Shape Moral Character",
    "Pastor, Take Your Sabbath Rest": "Pastors Weigh Sabbath Rest",
    "The Generosity Habit": "Why Generosity Grows With Practice",
    "Church Attendance Notes": "Church Attendance Holds Steady in Small Towns",
}


def _dec10_pool():
    return [
        _art(PASSING, "Christians live as exiles and carry responsibility where they are.",
             "caseymccall.com", 9.5),
        _art(QUESTION, "Pro-life groups say little about assisted suicide laws.",
             "World Magazine", 9.2, tags=("culture",)),
        _art(HAZARDS, "Moral wakefulness has hazards for the church.", "Mere Fidelity Notes", 9.0),
        _art("Read Well to Live Well", "Good stories shape moral character.", "Example One", 8.5),
        _art("Pastor, Take Your Sabbath Rest", "Pastors weigh sabbath rest and burnout.",
             "Example Two", 8.0),
        _art("The Generosity Habit", "Generosity grows with practice, week by week.",
             "Example Three", 7.5),
        _art("Church Attendance Notes", "Church attendance holds steady in small towns.",
             "Example Four", 7.0),
    ]


def _reply(prompt):
    title = prompt.split("Original title: ", 1)[1].split("\n", 1)[0]
    return REPLIES[title]


@pytest.fixture
def dec10(monkeypatch, tmp_path):
    prompts = _client(monkeypatch, _reply)
    path = tmp_path / "title_rewrite_health.json"
    articles = tr.rewrite_titles(_dec10_pool(), enabled=True, health_path=path)
    layout = build_homepage_layout(articles)
    return SimpleNamespace(articles=articles, layout=layout, path=path, prompts=prompts,
                           by_title={a["title"]: a for a in articles})


def _lead_block(layout):
    return [layout["lead"], *layout["subleads"]]


def test_fallback_label_does_not_take_the_lead(dec10):
    passing = dec10.by_title[PASSING]
    # The rewrite was a label on both calls, so the publisher label is shown.
    assert passing["rewrite_rejected"] == "DEMOTE_CLAIMLESS_SHORT"
    assert passing["rewritten_title"] == PASSING
    assert passing["final_score"] == max(a["final_score"] for a in dec10.articles)
    # It is the top scored article and it is not in the lead block.
    assert not lead_block_eligible(passing)
    assert th.lead_title_problem(passing) == "FALLBACK_NO_CLAIM"
    assert PASSING not in [a["title"] for a in _lead_block(dec10.layout)]


def test_the_lead_goes_to_the_next_article_with_a_rewrite(dec10):
    lead = dec10.layout["lead"]
    assert lead["title"] == "Read Well to Live Well"
    assert lead["rewritten_title"] == "Good Stories Shape Moral Character"
    assert th.title_status(lead) == "rewritten"
    for a in _lead_block(dec10.layout):
        assert th.title_status(a) in ("rewritten", "kept"), a["title"]
        assert th.lead_title_problem(a) is None


def test_demoted_articles_stay_on_the_page(dec10):
    board = [a["title"] for col in dec10.layout["board"] for a in col["articles"]]
    assert PASSING in board and HAZARDS in board


def test_kept_question_is_shown_in_title_case(dec10):
    q = dec10.by_title[QUESTION]
    assert q["rewrite_skipped"] == "KEEP_QUESTION" and q["rewrite_status"] == "kept"
    assert q["rewritten_title"] == QUESTION_SHOWN
    assert q["original_title"] == QUESTION          # bylined pages keep the publisher's casing
    assert not any(QUESTION in p for p in dec10.prompts)   # never sent


def test_numbered_fallback_loses_the_number_and_the_lead_block(dec10):
    hazards = dec10.by_title[HAZARDS]
    assert hazards["rewrite_rejected"] == "DEMOTE_CLAIMLESS_SHORT"
    assert hazards["rewritten_title"] == "The Hazards of Moral Wakefulness"
    assert not lead_block_eligible(hazards)
    assert HAZARDS not in [a["title"] for a in _lead_block(dec10.layout)]


def test_weak_titles_sit_below_the_rest_of_their_column(dec10):
    for col in dec10.layout["board"]:
        weak = [th.lead_title_problem(a) is not None for a in col["articles"]]
        assert weak == sorted(weak), [a["title"] for a in col["articles"]]


def test_a_label_that_claude_turned_into_a_claim_may_lead(monkeypatch):
    _client(monkeypatch, ["Why Personal Taste Is Reshaping Church Membership"])
    a = tr.rewrite_title(_art("Tyranny of Preferences",
                              "Personal taste is reshaping church membership.", "Example", 9.0))
    assert a["rewrite_status"] == "accepted"
    assert lead_block_eligible(a)
    # With no rewrite the same label is still board fill only.
    assert not lead_block_eligible(_art("Tyranny of Preferences", "", "Example", 9.0))


@pytest.mark.parametrize("article,problem", [
    ({"title": "Hey Readers: Ask Me Anything", "rewrite_rejected": "META_REPLY"},
     "FALLBACK_NO_CLAIM"),
    ({"title": "750: AI Tim Keller and the Future of Preaching",
      "rewritten_title": "AI Tim Keller and the Future of Preaching",
      "rewrite_skipped": "KEEP_PODCAST"}, "NUMBERED"),
    ({"title": "Episode 839: Why the Reformation Still Divides Christians",
      "rewrite_skipped": "KEEP_PODCAST"}, "NUMBERED"),
    ({"title": "Sword Drill is LIVE!!", "rewrite_rejected": "REWRITE_UNKNOWN_ENTITY"},
     "FALLBACK_FAILS_VOICE"),
    ({"title": "The Monthly Newsletter for Pastors", "rewrite_skipped": "KEEP_NEWSLETTER"},
     "NEWSLETTER_LABEL"),
    ({"title": "The Tyranny of Preferences", "rewrite_status": "unchanged"}, "CLAIMLESS"),
    ({"title": "Why Pastors Need Rest", "rewrite_rejected": "REWRITE_UNKNOWN_ENTITY"}, None),
    ({"title": "Is Jesus God?", "rewrite_skipped": "KEEP_QUESTION"}, None),
    ({"title": "SBC Votes to Study Women Pastors Amendment"}, None),
])
def test_lead_title_problem(article, problem):
    assert th.lead_title_problem(article) == problem


# ── Better fallbacks ─────────────────────────────────────────────────────────

def test_claimless_rewrite_is_retried_with_plain_feedback(monkeypatch):
    prompts = _client(monkeypatch, ["Christian Responsibility in Exile",
                                    "Why Christians Carry Responsibility as Exiles"])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art(PASSING, "Christians live as exiles and carry responsibility "
                              "where they are.", "caseymccall.com", 9.5), stats=stats)
    assert "DEMOTE_CLAIMLESS_SHORT" in tr.RETRY_REASONS
    assert len(prompts) == 2
    assert "State what the piece claims, with a verb" in prompts[1]
    assert "Christian Responsibility in Exile" in prompts[1]
    assert a["rewritten_title"] == "Why Christians Carry Responsibility as Exiles"
    assert a["rewrite_retried"] == "DEMOTE_CLAIMLESS_SHORT" and "rewrite_rejected" not in a
    assert stats["retried"] == 1 and stats["retry_accepted"] == 1 and stats["accepted"] == 1


def test_retry_feedback_for_a_label_never_asks_for_a_credit():
    text = tr.retry_feedback("DEMOTE_CLAIMLESS_SHORT", "Christian Responsibility in Exile", [])
    assert "with a verb" in text
    assert "Do not add should or must" in text and "do not credit" in text
    assert chr(0x2014) not in text and chr(0x2013) not in text


@pytest.mark.parametrize("title,shown", [
    ("800. The Hazards of Moral Wakefulness", "The Hazards of Moral Wakefulness"),
    ("750: AI Tim Keller and the Future", "AI Tim Keller and the Future"),
    ("#12. Grace for the Weary", "Grace for the Weary"),
    ("1984: A Warning for the Church", "1984: A Warning for the Church"),     # may be a year
    ("3 Reasons Churches Close", "3 Reasons Churches Close"),
    ("9.5 Theses on Preaching", "9.5 Theses on Preaching"),
    ("1 Corinthians 13: Love Never Fails", "1 Corinthians 13: Love Never Fails"),
    ("800. Grace", "800. Grace"),                                              # too little left
])
def test_leading_serial_number(title, shown):
    assert strip_leading_serial(title) == shown
    assert display_title(title) == shown


@pytest.mark.parametrize("title,shown", [
    (QUESTION, QUESTION_SHOWN),
    ("Dr. Lenow's takeaways from the 2026 Baptist state conventions",
     "Dr. Lenow's Takeaways From the 2026 Baptist State Conventions"),
    ("Why the SBC is losing members in the South", "Why the SBC Is Losing Members in the South"),
    ("The 10th anniversary of a quiet split", "The 10th Anniversary of a Quiet Split"),
])
def test_sentence_case_becomes_title_case(title, shown):
    assert is_sentence_case(title)
    assert headline_case(title) == shown
    assert headline_case(shown) == shown                       # idempotent
    assert headline_case(title).lower() == title.lower()       # no word changed


@pytest.mark.parametrize("title", [
    "What Sins Permanently Disqualify a Pastor from Ministry?",
    "Is Jesus God?",
    "Notes on de Tocqueville",            # one lowercase word is not sentence case
    "Why the iPhone Changed Church",
    "On tithing",
])
def test_title_case_and_short_titles_are_left_alone(title):
    assert headline_case(title) == title


def test_headline_once_mistaken_for_a_refusal_is_accepted(monkeypatch):
    # "AI Cannot ..." contains the letters of the refusal phrase "i cannot".
    _client(monkeypatch, ["AI Cannot Replace the Historian's Interpretive Work\n\n"
                          "(I kept the claim from the summary.)"])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art("The Historian as (More Than) Detective",
                              "AI cannot replace the historian's interpretive work.",
                              "Example", 7.0), stats=stats)
    assert a["rewritten_title"] == "AI Cannot Replace the Historian's Interpretive Work"
    assert a["rewrite_status"] == "accepted" and stats["accepted"] == 1


@pytest.mark.parametrize("reply", [
    "I need more information to write this headline.",
    "I cannot write a headline without the article summary.",
    "I'd need the article's content to rewrite this title.",
    "Could you share more context about this piece?",
    "I don’t have enough detail to state a claim here.",
])
def test_refusal_text_is_never_shown(monkeypatch, reply):
    prompts = _client(monkeypatch, [reply, "should not be asked"])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art("Fogbound", "A short note.", "Example", 7.0), stats=stats)
    assert a["rewrite_rejected"] == "META_REPLY" and a["rewrite_status"] == "rejected"
    assert a["rewritten_title"] == "Fogbound"
    assert len(prompts) == 1 and stats["rejected_by_reason"] == {"META_REPLY": 1}
    assert not lead_block_eligible({**a, "final_score": 9.0})


def test_reply_equal_to_the_publisher_title_is_unchanged_not_accepted(monkeypatch, tmp_path):
    _client(monkeypatch, ["Dealing With Doubt", "Pastors Weigh Sabbath Rest"])
    path = tmp_path / "health.json"
    arts = tr.rewrite_titles([
        _art("Dealing with Doubt", "Doubt is part of faith for many believers.", "Example", 7.0),
        _art("Pastor, Take Your Sabbath Rest", "Pastors weigh sabbath rest and burnout.",
             "Example Two", 7.0),
    ], enabled=True, health_path=path)
    report = json.loads(path.read_text())
    assert report["sent"] == 2 and report["accepted"] == 1 and report["unchanged"] == 1
    assert report["accepted_rate"] == 0.5
    assert [a["rewrite_status"] for a in arts] == ["unchanged", "accepted"]
    assert th.title_status(arts[0]) == "unchanged"


# ── The visible counts ───────────────────────────────────────────────────────

def test_visible_counts_cover_lead_subleads_and_top_of_each_column(dec10):
    visible = th.visible_title_health(dec10.layout, HOMEPAGE_PER_SECTION)
    slots = th.visible_slots(dec10.layout, HOMEPAGE_PER_SECTION)
    assert [name for name, _ in slots][:1] == ["lead"]
    assert visible["slots"] == len(slots) == len(dec10.articles)
    assert sum(visible[s] for s in th.STATUSES) == visible["slots"]
    assert visible["rewritten"] == 4 and visible["kept"] == 1 and visible["fallback"] == 2
    assert visible["lead_status"] == "rewritten" and visible["lead_is_fallback"] is False
    assert visible["lead_block"]["fallback"] == 0
    assert visible["ok_share"] == round(5 / 7, 3)
    assert {r["title"] for r in visible["not_rewritten"]} == {
        PASSING, "The Hazards of Moral Wakefulness"}
    assert all(r["reason"] == "DEMOTE_CLAIMLESS_SHORT" for r in visible["not_rewritten"])
    assert "lead is rewritten" in th.visible_summary_line(visible)
    assert th.visible_warnings(visible) == []


def test_visible_counts_are_added_to_the_health_file(dec10):
    visible = th.visible_title_health(dec10.layout)
    assert th.add_visible(dec10.path, visible)
    report = json.loads(dec10.path.read_text())
    assert report["visible"] == visible
    assert report["sent"] == 6 and report["unchanged"] == 0      # the rewriter's counts stay


def test_add_visible_never_creates_a_health_file(tmp_path, capsys):
    path = tmp_path / "missing.json"
    assert th.add_visible(path, {"slots": 1}) is False
    assert not path.exists()


def test_per_column_matches_the_homepage():
    assert th.VISIBLE_PER_COLUMN == HOMEPAGE_PER_SECTION


def test_a_raw_lead_and_a_low_share_are_reported():
    layout = {
        "lead": {"title": PASSING, "rewrite_status": "rejected", "rewrite_rejected": "META_REPLY"},
        "subleads": [{"title": "Is Jesus God?", "rewrite_status": "kept"}],
        "board": [{"key": "church", "articles": [
            {"title": "Dealing with Doubt", "rewrite_status": "unchanged"},
            {"title": "No Summary Here", "rewrite_status": "no_summary"},
        ]}],
    }
    visible = th.visible_title_health(layout)
    assert visible["lead_is_fallback"] and visible["ok_share"] == 0.25
    warnings = th.visible_warnings(visible)
    assert len(warnings) == 2
    assert "The Lead shows a raw publisher title" in warnings[0]
    assert "Only 1 of 4 visible headlines" in warnings[1]


# ── scripts/check_title_health.py ────────────────────────────────────────────

def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _healthy(**over):
    """A Dec 9 2026 like file: 119 sent, 99 accepted, the lead block all rewritten."""
    report = {
        "run_at": _now(), "sent": 119, "skipped": 21, "accepted": 93, "unchanged": 6,
        "rejected": 20, "errors": 0, "retried": 12, "retry_accepted": 10,
        "rejected_by_reason": {"META_REPLY": 12, "DEMOTE_CLAIMLESS_SHORT": 8},
        "accepted_rate": 0.782, "warn_below": 0.6,
        "visible": {"slots": 19, "rewritten": 14, "kept": 2, "unchanged": 1, "fallback": 2,
                    "raw": 0, "ok_share": 0.842, "lead_status": "rewritten",
                    "lead_is_fallback": False, "per_column": 5, "not_rewritten": []},
    }
    report.update(over)
    return report


def _run(monkeypatch, capsys, tmp_path, report, flag="1"):
    path = tmp_path / "title_rewrite_health.json"
    if report is not None:
        path.write_text(json.dumps(report))
    if flag is None:
        monkeypatch.delenv("CC_REWRITE_TITLES", raising=False)
    else:
        monkeypatch.setenv("CC_REWRITE_TITLES", flag)
    code = check.main(["--path", str(path)])
    return code, capsys.readouterr().out


def test_check_passes_on_a_healthy_run(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, tmp_path, _healthy())
    assert code == 0
    assert "Title health OK." in out
    assert "::error" not in out and "::warning" not in out


def test_check_fails_when_the_health_file_is_missing(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, tmp_path, None)
    assert code == 1 and "::error title=Title rewrites::" in out and "missing" in out


def test_check_fails_on_a_stale_health_file(monkeypatch, capsys, tmp_path):
    stale = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    code, out = _run(monkeypatch, capsys, tmp_path, _healthy(run_at=stale))
    assert code == 1 and "not from this run" in out
    assert th.MAX_HEALTH_AGE_HOURS < 24


def test_check_fails_when_nothing_was_sent(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, tmp_path,
                     _healthy(sent=0, accepted=0, rejected=0, accepted_rate=None))
    assert code == 1 and "No titles were sent" in out


def test_check_fails_below_the_accepted_floor(monkeypatch, capsys, tmp_path):
    # Dec 5 2026: 113 sent, 57 accepted (50%).
    code, out = _run(monkeypatch, capsys, tmp_path,
                     _healthy(sent=113, accepted=57, unchanged=0, rejected=56))
    assert code == 1
    assert "Only 57 of 113 rewrites were accepted (50%, the floor is 60%)" in out
    assert th.FAIL_ACCEPTED_RATE == 0.60


def test_check_fails_when_calls_failed_and_none_was_accepted(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, tmp_path,
                     _healthy(sent=117, accepted=0, unchanged=0, rejected=0, errors=117))
    assert code == 1 and "117 rewrite calls failed and none was accepted" in out


def test_check_warns_but_passes_when_the_lead_is_a_raw_fallback(monkeypatch, capsys, tmp_path):
    visible = dict(_healthy()["visible"], lead_status="fallback", lead_is_fallback=True,
                   not_rewritten=[{"slot": "lead", "status": "fallback", "title": PASSING,
                                   "reason": "DEMOTE_CLAIMLESS_SHORT"}])
    code, out = _run(monkeypatch, capsys, tmp_path, _healthy(visible=visible))
    assert code == 0
    assert "::warning title=Visible headlines::The Lead shows a raw publisher title" in out
    assert "lead: fallback (DEMOTE_CLAIMLESS_SHORT): On Passing Through" in out
    assert "::error" not in out


def test_check_warns_but_passes_when_few_visible_titles_are_rewritten(monkeypatch, capsys,
                                                                     tmp_path):
    visible = dict(_healthy()["visible"], rewritten=6, kept=2, fallback=8, unchanged=3,
                   ok_share=0.421)
    code, out = _run(monkeypatch, capsys, tmp_path, _healthy(visible=visible))
    assert code == 0
    assert "Only 8 of 19 visible headlines (42%)" in out and "::warning" in out
    assert th.WARN_VISIBLE_OK_SHARE == 0.50


def test_check_warns_when_the_visible_counts_are_absent(monkeypatch, capsys, tmp_path):
    report = _healthy()
    del report["visible"]
    code, out = _run(monkeypatch, capsys, tmp_path, report)
    assert code == 0 and "No visible headline counts were recorded" in out


def test_check_does_nothing_when_rewriting_is_off(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, tmp_path, None, flag=None)
    assert code == 0 and "nothing to check" in out


def test_workflow_runs_the_check_after_the_commit_with_the_flag_set():
    text = (ROOT / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
    step = text.split("- name: Fail run if title rewriting stalled", 1)
    assert len(step) == 2
    body = step[1].split("- name:", 1)[0]
    assert "python3 scripts/check_title_health.py" in body
    assert "CC_REWRITE_TITLES: '1'" in body and "if: always()" in body
    assert text.index("- name: Commit output files") < text.index(
        "- name: Fail run if title rewriting stalled")


def test_new_files_have_no_long_dashes():
    for rel in ("curator/title_health.py", "scripts/check_title_health.py",
                "tests/test_visible_title_health.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, rel
