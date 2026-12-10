"""Title rewrites: false rejections, the retry, and run health (Dec 5 2026).

Tom, Dec 5 2026: "It looks like we're no longer rewriting titles." Rewriting
was on, but the Nov 22 fact guards threw away about half of Claude's rewrites
(accepted share of sent fell from about 78% to about 43%), and nothing said so.

Covered here:
  - the entity guard no longer takes ordinary Title Case words for names
    (the Dec 5 log's false positives), and still rejects invented names
  - one retry with the reason in plain words for a fixable rejection
  - every rejection is logged, the run's counts are written as JSON, and a
    low accepted share prints a ::warning annotation
  - the daily workflow still turns rewriting on

No network: the Anthropic client is always a stand-in.

Run: .venv/bin/python -m pytest tests/test_title_rewrite_health.py
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import re  # noqa: E402

import pytest  # noqa: E402

from curator import common_vocab  # noqa: E402
from curator import title_rewriter as tr  # noqa: E402


def _art(title, summary, source="Example", author=""):
    return {"title": title, "original_title": title, "summary": summary,
            "url": "https://example.org/2026/12/piece", "source_name": source, "author": author}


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


# ── The shipped vocabulary ──────────────────────────────────────────────────

def test_word_list_is_shipped_and_small():
    assert common_vocab.WORDS_PATH.exists()
    assert common_vocab.WORDS_PATH.stat().st_size < 800 * 1024
    assert len(common_vocab.load_common_words()) > 50_000


@pytest.mark.parametrize("word", [
    "Felonies", "Filing", "Revenue", "Surpass", "Vulnerability", "Americans", "Can't",
    "Misplaced", "Reshape", "Originality", "Artificiality", "Libraries", "Applies",
    "Priorities", "Maximize", "Muslims", "Catholics", "Protestants",
])
def test_ordinary_words_are_common(word):
    assert common_vocab.is_common_word(word)


@pytest.mark.parametrize("word", [
    "Bram", "Stoker", "Stoker's", "Dracula", "Piper", "Keller", "Mohler", "Challies",
    "Moody", "Bethel", "Hillsong", "Trump", "Pew", "Barna", "Lifeway", "Lewis",
    "Brooks", "Jenkins", "Nashville", "Vatican", "Tozer", "Graham",
])
def test_names_are_not_common(word):
    assert not common_vocab.is_common_word(word)


# ── Dec 5 2026 false positives now pass ─────────────────────────────────────
# (rewrite as logged, word the guard flagged, a source that does not use it)

DEC5_FALSE_POSITIVES = [
    ("Former Southeastern Seminary Board Chair Arrested on Sex Felonies",
     _art("Former SEBTS trustee chair arrested",
          "A former chair of the board at Southeastern Seminary was arrested on sex charges.")),
    ("Arkansas Supreme Court Upholds Extended Filing Window for Abuse Claims",
     _art("Arkansas high court sides with abuse survivors",
          "The Arkansas Supreme Court upheld a law that extended the window for abuse claims.")),
    ("Sarah Jakes Roberts Says Injury Cost Her Millions in Revenue",
     _art("Sarah Jakes Roberts opens up about her injury",
          "Sarah Jakes Roberts says an injury cost her millions.")),
    ("Islam to Surpass Christianity in Global Population by 2035",
     _art("Islam will be the largest religion by 2035",
          "Islam is on track to pass Christianity in global population by 2035.")),
    ("Vatican Report Warns Religious Order Members Face Abuse Vulnerability",
     _art("Vatican report on abuse in religious orders",
          "A Vatican report warns that members of religious orders are vulnerable to abuse.")),
    ("Americans Are Shaped to Maximize Value, Not Self-Govern, Writer Argues",
     _art("Formed to maximize, not to govern ourselves",
          "We are shaped to maximize value and not to self-govern.")),
    ("Young Adults Celebrate Christmas But Can't Explain Biblical Nativity Story",
     _art("Young adults love Christmas but miss the story",
          "Young adults celebrate Christmas but cannot explain the biblical nativity story.")),
    ("Nigel Biggar Argues Reparations Demands Rest on Misplaced Guilt",
     _art("Nigel Biggar on reparations",
          "Nigel Biggar argues that demands for reparations rest on guilt that is not ours.")),
    ("Busy Families Reshape Sabbath Practice Around Rest Priorities",
     _art("Sabbath for busy families",
          "Busy families are changing sabbath practice to put rest first.")),
    ("Christian Creator Struggles With Originality Amid Cultural Noise, Writer Argues",
     _art("Making things in a noisy age",
          "A Christian creator struggles to make something new amid cultural noise.")),
    ("AI Sermons Reflect Modern Preaching's Artificiality, Writer Argues",
     _art("AI sermons and the state of preaching",
          "AI sermons reflect how artificial modern preaching has become.")),
    ("Suggested Books for Church Libraries Serving Teens and Young Adults",
     _art("Books for the church library",
          "Suggested books for a church library that serves teens and young adults.")),
    ("C.S. Lewis's Critique Applies to Grand Theft Auto, Writer Argues",
     _art("C.S. Lewis and Grand Theft Auto",
          "A critique from C.S. Lewis fits Grand Theft Auto.")),
]


@pytest.mark.parametrize("candidate,article", DEC5_FALSE_POSITIVES)
def test_dec5_false_positives_now_pass(candidate, article):
    # No day vocabulary is passed: the shipped list alone must be enough.
    assert tr.unknown_entities(candidate, article) == []
    assert tr.fact_rejection(candidate, article) is None


@pytest.mark.parametrize("source_title,summary", [
    ("What C.S. Lewis would say about Grand Theft Auto", "A critique of the game."),
    ("What C. S. Lewis would say about Grand Theft Auto", "A critique of the game."),
    ("What CS Lewis would say about Grand Theft Auto", "A critique of the game."),
    ("What Lewis would say about Grand Theft Auto", "A critique of the game."),
    ("The Abolition of Man and Grand Theft Auto", "Lewis’s critique fits the game."),
])
def test_initials_and_possessive_follow_the_source(source_title, summary):
    art = _art(source_title, summary)
    cand = "C.S. Lewis's Critique Applies to Grand Theft Auto, Writer Argues"
    assert tr.unknown_entities(cand, art) == []


def test_initials_before_an_unknown_surname_are_still_flagged():
    art = _art("A critique of Grand Theft Auto", "A writer's critique of the game.")
    cand = "C.S. Lewis's Critique Applies to Grand Theft Auto, Writer Argues"
    assert tr.unknown_entities(cand, art) == ["C.S", "Lewis"]
    # Initials are a name by themselves when no known surname follows.
    art = _art("Churches and the vote", "Churches weigh the vote.")
    assert tr.unknown_entities("U.S. Churches Weigh the Vote", art) == ["U.S"]


# ── True positives still rejected ───────────────────────────────────────────

TRUE_POSITIVES = [
    # (rewrite, source, words that must be flagged)
    ("Bram Stoker's Dracula Is an Advent Novel, Writer Argues",
     _art("'Dracula' is an Advent Novel", "The vampire story is a tale of waiting and light.",
          source="Mere Orthodoxy"), ["Bram", "Stoker"]),
    ("Tim Keller Says Churches Rethink Membership",
     _art("Rethinking Church Membership", "Membership matters more than many churches think."),
     ["Tim", "Keller"]),
    ("John Piper Warns Pastors Against Burnout",
     _art("Pastors and burnout", "Pastors are burning out faster than before."),
     ["John", "Piper"]),
    ("Bethel Church Elders Defend Worship Practices",
     _art("Elders defend worship practices", "The elders of a church defended its worship."),
     ["Bethel"]),
    ("Saddleback Pastor Resigns After Elders Meet",
     _art("Pastor resigns after elders meet", "A megachurch pastor resigned on Sunday."),
     ["Saddleback"]),
    ("ERLC Urges Congress to Protect Religious Liberty",
     _art("Protecting religious liberty", "Baptists asked Congress to protect religious liberty."),
     ["ERLC"]),
    ("SBC Messengers Debate Abuse Reform",
     _art("Messengers debate abuse reform", "Baptist messengers debated abuse reform."),
     ["SBC"]),
    ("Lifeway Finds Pastors Feel Lonely",
     _art("Pastors and loneliness", "Many pastors feel lonely, and few say so."),
     ["Lifeway"]),
    ("Pew Finds Young Adults Leaving Church",
     _art("Young adults are leaving church", "Fewer young adults attend church each year."),
     ["Pew"]),
    ("Christianity Today Editor Defends Evangelical Label",
     _art("In defense of the evangelical label", "An editor defends the word evangelical."),
     ["Today"]),
    ("J.D. Vance Praises Catholic Converts",
     _art("The new Catholic converts", "A wave of converts is changing Catholic parishes."),
     ["J.D", "Vance"]),
    ("Wheaton College Trustees Review Hiring Policy",
     _art("Trustees review hiring policy", "A college's trustees are reviewing its hiring policy."),
     ["Wheaton"]),
    ("Texas Pastor Sues Over Zoning Rule",
     _art("Pastor sues over zoning rule", "A pastor is suing his city over a zoning rule."),
     ["Texas"]),
    ("McDonald Resigns From Megachurch Pulpit",
     _art("A megachurch pastor resigns", "The pastor resigned from the pulpit on Sunday."),
     ["McDonald"]),
]


@pytest.mark.parametrize("candidate,article,flagged", TRUE_POSITIVES)
def test_invented_names_are_still_rejected(candidate, article, flagged):
    found = tr.unknown_entities(candidate, article)
    for word in flagged:
        assert word in found, (word, found)
    assert tr.fact_rejection(candidate, article) == "REWRITE_UNKNOWN_ENTITY"


def test_other_fact_guards_unchanged():
    how = _art("How to Think About Generosity and Charitable Giving as a Christian",
               "A guide to generosity and charitable giving for Christians.")
    assert tr.fact_rejection("Christians Are Called to Generous Giving", how) == "REWRITE_CHANGES_MODALITY"
    art = _art("On tithing", "A pastor reflects on tithing and generosity.")
    assert tr.fact_rejection("Christians Must Tithe Ten Percent", art) == "REWRITE_UNCREDITED_OPINION"
    assert tr.fact_rejection("New Report Details Tithing and Generosity", art) == "REWRITE_INVENTED_NOUN"
    assert tr.invented_nouns("New Report Details Tithing and Generosity", art) == ["report"]


# ── The retry ───────────────────────────────────────────────────────────────

HOW = ("How to Think About Generosity and Charitable Giving as a Christian",
       "A guide to generosity and charitable giving for Christians.")


def test_retry_fixes_a_question_turned_statement(monkeypatch, capsys):
    prompts = _client(monkeypatch, [
        "Christians Are Called to Generous Giving",
        "How Christians Can Think About Generosity and Giving",
    ])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art(*HOW), stats=stats)
    assert a["rewritten_title"] == "How Christians Can Think About Generosity and Giving"
    assert "rewrite_rejected" not in a
    assert a["rewrite_retried"] == "REWRITE_CHANGES_MODALITY"
    assert len(prompts) == 2
    assert "turned a question into a statement" in prompts[1]
    assert "Christians Are Called to Generous Giving" in prompts[1]
    assert prompts[1].startswith(prompts[0])          # same rules, plus the reason
    assert stats == {"sent": 1, "skipped": 0, "accepted": 1, "unchanged": 0, "rejected": 0, "errors": 0,
                     "retried": 1, "retry_accepted": 1, "rejected_by_reason": {}}
    out = capsys.readouterr().out
    assert "Rewrite rejected, retrying (REWRITE_CHANGES_MODALITY)" in out


def test_second_rejection_falls_back_to_cleaned_original(monkeypatch, capsys):
    prompts = _client(monkeypatch, [
        "Christians Are Called to Generous Giving",
        "Generosity Is the Christian's Calling",
    ])
    stats = tr.new_stats()
    article = _art(HOW[0] + " | Example", HOW[1])
    a = tr.rewrite_title(article, stats=stats)
    assert len(prompts) == 2
    assert a["rewritten_title"] == HOW[0]            # cleaned publisher title
    assert a["rewrite_rejected"] == "REWRITE_CHANGES_MODALITY"
    assert stats["sent"] == 1 and stats["accepted"] == 0 and stats["rejected"] == 1
    assert stats["retried"] == 1 and stats["retry_accepted"] == 0
    assert stats["rejected_by_reason"] == {"REWRITE_CHANGES_MODALITY": 1}


@pytest.mark.parametrize("first,reason,needle", [
    ("Christians Must Tithe Ten Percent", "REWRITE_UNCREDITED_OPINION", "Leave the word out"),
    ("New Report Details Tithing and Generosity", "REWRITE_INVENTED_NOUN",
     "Do not use the word 'report'"),
    ("Tim Keller Reflects on Tithing and Generosity", "REWRITE_UNKNOWN_ENTITY",
     "Do not name Tim, Keller; the piece does not."),
])
def test_retry_feedback_names_the_fault(monkeypatch, first, reason, needle):
    prompts = _client(monkeypatch, [first, "Pastor Reflects on Tithing and Generosity"])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art("On tithing", "A pastor reflects on tithing and generosity."),
                         stats=stats)
    assert a["rewrite_retried"] == reason
    assert needle in prompts[1]
    assert a["rewritten_title"] == "Pastor Reflects on Tithing and Generosity"
    assert stats["retry_accepted"] == 1


@pytest.mark.parametrize("reply,reason", [
    ("I need to see the article summary before I can write a headline.", "META_REPLY"),
    ("Tithing 101: Giving #432 Is HERE", None),                 # hard reject
    ("5 Ways Pastors Can Teach Tithing", "REWRITE_LISTICLE"),
])
def test_no_retry_for_unfixable_rejections(monkeypatch, capsys, reply, reason):
    prompts = _client(monkeypatch, [reply, "Pastor Reflects on Tithing and Generosity"])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art("On tithing", "A pastor reflects on tithing and generosity."),
                         stats=stats)
    assert len(prompts) == 1
    assert stats["retried"] == 0 and stats["rejected"] == 1
    assert a["rewritten_title"] == "On tithing"
    assert a["rewrite_rejected"] not in tr.RETRY_REASONS
    if reason:
        assert a["rewrite_rejected"] == reason
    # Every rejection is logged with its reason, META_REPLY included.
    out = capsys.readouterr().out
    assert f"Rewrite rejected ({a['rewrite_rejected']}" in out


def test_retry_call_error_keeps_first_rejection(monkeypatch):
    calls = []

    def create(**kw):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return SimpleNamespace(content=[SimpleNamespace(text="Christians Are Called to Generous Giving")])

    monkeypatch.setattr(tr, "client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    failures = []
    monkeypatch.setattr(tr, "record_failure", lambda step, e: failures.append(step))
    stats = tr.new_stats()
    a = tr.rewrite_title(_art(*HOW), stats=stats)
    assert a["rewritten_title"] == HOW[0]
    assert stats["rejected"] == 1 and stats["errors"] == 0 and stats["retried"] == 1
    assert failures == ["title_rewriter"]


def test_first_call_error_counts_as_error(monkeypatch):
    def boom(**kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(tr, "client", SimpleNamespace(messages=SimpleNamespace(create=boom)))
    monkeypatch.setattr(tr, "record_failure", lambda step, e: None)
    stats = tr.new_stats()
    a = tr.rewrite_title(_art(*HOW), stats=stats)
    assert a["rewritten_title"] == HOW[0]
    assert stats["errors"] == 1 and stats["rejected"] == 0 and stats["retried"] == 0


# ── Replies that carry more than the headline ───────────────────────────────

def test_note_under_the_headline_is_not_a_meta_reply(monkeypatch):
    reply = ("Pastor Reflects on Tithing and Generosity\n\n"
             "Note: I kept the headline close to the original because the summary gives "
             "few details about what the pastor argues.")
    assert len(reply) > 120
    _client(monkeypatch, [reply])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art("On tithing", "A pastor reflects on tithing and generosity."),
                         stats=stats)
    assert a["rewritten_title"] == "Pastor Reflects on Tithing and Generosity"
    assert stats["accepted"] == 1


def test_lead_in_line_is_skipped_and_gates_still_apply(monkeypatch):
    art = _art("On tithing", "A pastor reflects on tithing and generosity.")
    assert tr.check_rewrite(art, "Here is the headline:\n**Pastor Reflects on Tithing and Generosity**")[:2] == (
        "Pastor Reflects on Tithing and Generosity", None)
    # The first line is still checked like any headline.
    cleaned, reason, words = tr.check_rewrite(
        art, "Tim Keller Reflects on Tithing\n\nNote: Keller is not in the summary.")
    assert reason == "REWRITE_UNKNOWN_ENTITY" and words == ["Tim", "Keller"]


# ── Run health: a silent fallback is visible ────────────────────────────────

def _realclear(candidate):
    """A Dec 5 log headline without its credit. The Dec 5 list keeps the
    replies as logged (they test the entity guard); since Dec 6 2026 a
    ", Writer Argues" tag or "Name Argues" is itself rejected, so the run
    fixture uses the same claims in RealClear form."""
    return re.sub(r", (?:Writer|Pastor) Argues$", "", candidate).replace(" Argues ", " Says ")


FIXTURE = [(_realclear(c), a) for c, a in DEC5_FALSE_POSITIVES] + [
    ("Pastors Weigh Sabbath Rest Against Burnout",
     _art("Pastor, Take Your Sabbath Rest", "Pastors weigh sabbath rest and burnout.")),
    ("Supreme Court Weighs Faith-Based Charter School Case",
     _art("The court and the charter school",
          "The Supreme Court heard arguments on a faith-based charter school.")),
    ("Churches Are Losing Their Civic Role",
     _art("Reflections on the Role of the Church in Modern Society",
          "A pastor argues that churches are losing their civic role.")),
    ("Seminary Enrollment Falls for a Third Year",
     _art("Seminary enrollment keeps falling",
          "Enrollment at seminaries fell for a third year, new figures show.")),
    ("Why Elders Share the Pulpit",
     _art("Sharing the pulpit", "A pastor explains why the elders of his church share the pulpit.")),
    ("How Small Churches Keep Their Pastors",
     _art("How small churches keep their pastors",
          "Small churches keep pastors by sharing the load.")),
    ("Missionaries Return to Haiti as Violence Eases",
     _art("Back to Haiti", "Missionaries are returning to Haiti as the violence eases.")),
]


def _fixture_articles():
    return [dict(a) for _, a in FIXTURE]


def test_fixture_is_twenty_articles():
    assert len(FIXTURE) == 20


def test_plausible_rewrites_stay_above_the_warning_line(monkeypatch, capsys, tmp_path):
    by_title = {a["title"]: c for c, a in FIXTURE}

    def reply(prompt):
        title = prompt.split("Original title: ", 1)[1].split("\n", 1)[0]
        return by_title[title]

    _client(monkeypatch, reply)
    path = tmp_path / "title_rewrite_health.json"
    out_articles = tr.rewrite_titles(_fixture_articles(), enabled=True, health_path=path)
    out = capsys.readouterr().out

    report = json.loads(path.read_text())
    assert set(report) == {"run_at", "sent", "skipped", "accepted", "unchanged", "rejected", "errors",
                           "retried", "retry_accepted", "rejected_by_reason",
                           "accepted_rate", "warn_below"}
    assert report["sent"] == 20 and report["errors"] == 0
    assert (report["accepted"] + report["unchanged"] + report["rejected"] + report["errors"]
            == report["sent"])
    assert report["accepted_rate"] == report["accepted"] / report["sent"]
    assert report["accepted_rate"] > tr.WARN_ACCEPTED_RATE
    # Stronger than the warning line: every plausible rewrite here passes. One
    # reply repeats the publisher title, which counts as unchanged, not as a
    # rewrite (Dec 10 2026).
    assert report["accepted"] == 19 and report["unchanged"] == 1, report
    assert report["warn_below"] == tr.WARN_ACCEPTED_RATE == 0.60
    assert "::warning" not in out
    assert "Title rewrites: 20 sent, 0 skipped, 19 accepted, 1 unchanged, 0 rejected, 0 errors, 0 retried" in out
    assert [a["rewritten_title"] for a in out_articles] == [c for c, _ in FIXTURE]


def test_collapse_emits_a_warning_and_is_recorded(monkeypatch, capsys, tmp_path):
    # Every reply names a person no piece mentions, on the first call and the retry.
    prompts = _client(monkeypatch, lambda prompt: "Tim Keller Says Churches Rethink Membership")
    path = tmp_path / "title_rewrite_health.json"
    arts = tr.rewrite_titles(_fixture_articles(), enabled=True, health_path=path)
    out = capsys.readouterr().out

    report = json.loads(path.read_text())
    assert report["sent"] == 20 and report["accepted"] == 0 and report["rejected"] == 20
    assert report["retried"] == 20 and report["retry_accepted"] == 0
    assert report["accepted_rate"] == 0
    assert sum(report["rejected_by_reason"].values()) == 20
    assert len(prompts) == 40
    warnings = [line for line in out.splitlines() if line.startswith("::warning")]
    assert len(warnings) == 1
    assert "Only 0 of 20 title rewrites were accepted" in warnings[0]
    # The fallback is the cleaned publisher title (in Title Case when the
    # publisher used sentence case, Dec 10 2026), and each row says why.
    assert all(a["rewritten_title"].lower() == a["title"].lower() and a["rewrite_rejected"]
               for a in arts)
    # Every final rejection is logged: one line each, plus one per retry.
    assert out.count("Rewrite rejected (") == 20
    assert out.count("Rewrite rejected, retrying (") == 20


def test_warning_threshold_and_small_runs():
    def report(sent, accepted):
        return tr.health_report({"sent": sent, "accepted": accepted, "rejected": sent - accepted})

    assert tr.health_warning(report(100, 59)).startswith("::warning title=Title rewrites::")
    assert tr.health_warning(report(100, 60)) is None
    assert tr.health_warning(report(113, 57)) is not None      # the Dec 5 2026 run
    assert tr.health_warning(report(tr.WARN_MIN_SENT - 1, 0)) is None
    assert tr.health_warning(report(0, 0)) is None
    assert report(0, 0)["accepted_rate"] is None


def test_health_file_is_not_written_unless_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(tr, "HEALTH_PATH", tmp_path / "never.json")
    _client(monkeypatch, lambda prompt: "Pastors Weigh Sabbath Rest Against Burnout")
    tr.rewrite_titles([_art("Pastor, Take Your Sabbath Rest", "Pastors weigh sabbath rest and burnout.")],
                      enabled=True)
    assert not (tmp_path / "never.json").exists()


def test_history_row_records_the_rejection_reason():
    from output import history_row
    row = history_row({"url": "https://example.org/a", "title": "On tithing",
                       "rewrite_rejected": "REWRITE_UNKNOWN_ENTITY"}, "2026-12-05")
    assert row["rewrite_rejected"] == "REWRITE_UNKNOWN_ENTITY"
    assert "rewrite_rejected" not in history_row({"url": "https://example.org/b", "title": "T"},
                                                 "2026-12-05")


# ── The switch is still on ──────────────────────────────────────────────────

WORKFLOW = ROOT / ".github" / "workflows" / "daily_run.yml"


def _workflow_steps() -> dict:
    """{step name: {"env": {...}, "run": "..."}} for the daily workflow.

    Parsed with PyYAML when it is installed. It is not in requirements.txt,
    so otherwise the steps are read from the file's own layout: a step opens
    with "- name:", and its env block is the indented "KEY: value" lines.
    """
    text = WORKFLOW.read_text()
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml is not None:
        wf = yaml.safe_load(text)
        return {s["name"]: {"env": {k: str(v) for k, v in (s.get("env") or {}).items()},
                            "run": s.get("run") or ""}
                for job in wf["jobs"].values() for s in job.get("steps", []) if s.get("name")}
    steps = {}
    blocks = re.split(r"(?m)^\s*- name:\s*", text)[1:]
    for block in blocks:
        name, _, body = block.partition("\n")
        env = {}
        m = re.search(r"(?m)^(\s+)env:\s*\n((?:\1\s+.*\n|\s*\n)+)", body)
        if m:
            for line in m.group(2).splitlines():
                line = line.strip()
                if line and not line.startswith("#") and ":" in line:
                    key, _, value = line.partition(":")
                    env[key.strip()] = value.strip().strip("'\"")
        run = body.split("run:", 1)[1] if "run:" in body else ""
        steps[name.strip().strip("'\"")] = {"env": env, "run": run}
    return steps


def test_daily_workflow_turns_rewriting_on():
    step = _workflow_steps()["Run pipeline"]
    assert step["env"]["CC_REWRITE_TITLES"] == "1"
    assert "ANTHROPIC_API_KEY" in step["env"]
    assert "main.py" in step["run"]


def test_daily_workflow_commits_the_health_file():
    commit = _workflow_steps()["Commit output files"]
    assert "docs/title_rewrite_health.json" in commit["run"]
    assert "docs/feed_health.json" in commit["run"]


def test_enabled_flag_is_read_from_the_variable(monkeypatch):
    import importlib

    try:
        monkeypatch.setenv("CC_REWRITE_TITLES", "1")
        assert importlib.reload(tr).REWRITE_TITLES_ENABLED is True
        monkeypatch.setenv("CC_REWRITE_TITLES", "0")
        assert importlib.reload(tr).REWRITE_TITLES_ENABLED is False
        monkeypatch.delenv("CC_REWRITE_TITLES")
        assert importlib.reload(tr).REWRITE_TITLES_ENABLED is False
    finally:
        monkeypatch.undo()
        importlib.reload(tr)


def test_main_passes_the_health_path():
    src = (ROOT / "main.py").read_text()
    assert "rewrite_titles(articles, enabled=True, health_path=REWRITE_HEALTH_PATH)" in src
    assert "if REWRITE_TITLES_ENABLED:" in src
