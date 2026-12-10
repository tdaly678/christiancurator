"""Title rewrites: no "Writer Argues" scaffolding (Dec 6 2026).

Tom, Dec 6 2026: a lot of front page titles had "writer argues" in them, which
is not the voice of RealClear. 12 of the day's 41 rewrites ended in "Writer
Argues", "Author Argues" or "Pastor Argues" because the prompt asked for that
credit. The study in curator/data/realclear_voice.md (599 RealClear headlines)
found no such headline.

Covered here:
  - attribution_scaffold_rejection() rejects the Dec 6 rewrites and passes
    RealClear's own forms, including news attribution of a named newsmaker
  - a scaffolded first reply gets the one retry; a second one falls back
  - the reason is counted in the run's health JSON
  - the prompt is built from the guide and never teaches the scaffolding
  - the fact guards still reject what they rejected before

No network: the Anthropic client is always a stand-in.

Run: .venv/bin/python -m pytest tests/test_title_rewriter_attribution.py
"""
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from curator import title_rewriter as tr  # noqa: E402

SCAFFOLD = "REWRITE_ATTRIBUTION_SCAFFOLD"
GUIDE = ROOT / "curator" / "data" / "realclear_voice.md"
SAMPLE = ROOT / "curator" / "data" / "realclear_headlines_sample.json"


def _art(title, summary, source="Example", author=""):
    return {"title": title, "original_title": title, "summary": summary,
            "url": "https://example.org/2026/12/piece", "source_name": source, "author": author}


def _client(monkeypatch, replies):
    prompts = []
    queue = list(replies)

    def create(**kw):
        prompts.append(kw["messages"][0]["content"])
        return SimpleNamespace(content=[SimpleNamespace(text=queue.pop(0))])

    monkeypatch.setattr(tr, "client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(tr.time, "sleep", lambda s: None)
    return prompts


# ── The validator ───────────────────────────────────────────────────────────

# Rewrites shown on Dec 6 2026 (docs/article_history.json).
DEC6_SCAFFOLDED = [
    "Believers Should Engage Scripture Beyond Personal Quiet Time, Writer Argues",
    "Honoring Others Serves as Powerful Ministry in Competitive Culture, Writer Argues",
    "Advent and Alien Movies Both Explore Divine Arrival, Writer Argues",
    "The Difficulty of Sustaining Moral Alertness, Writer Argues",
    "Gen-Z Faces Historic Rates of Permanent Singlehood, Writer Argues",
    "Good Stories Shape Moral Character, Writer Argues",
    "Praise Surpasses Thanksgiving in Focusing on God's Character, Pastor Argues",
    "Teens Should Limit Social Media Influencer Consumption, Author Argues",
    "Ben Shapiro's Confession Falls Short as Conservative Art, Writer Argues",
    "The Oracle's Life Reflects Protestant Virtues, Writer Argues",
    "Gratitude Strengthens the Soul, Writer Argues",
    # A name in the tag, or "Argues" after a name, is the same scaffolding.
    "Pixar Movies Reveal Truths About Human Nature, Docter Argues",
    "Christian Smith Argues Traditional American Faith Is in Demise",
]


@pytest.mark.parametrize("title", DEC6_SCAFFOLDED)
def test_dec6_scaffolded_rewrites_are_rejected(title):
    assert tr.attribution_scaffold_rejection(title) == SCAFFOLD


@pytest.mark.parametrize("title", [
    "Writer Argues", "Author Argues", "Pastor Argues",
    "Churches Are Losing Their Civic Role, Pastor Argues",
    "Pastors Should Treat AI Sermon Tools With Caution, Writer Argues",
    "writer argues the church needs fewer programs",
    "Author Says the Church Needs Fewer Programs",
    "Columnist Contends Mainline Giving Has Collapsed",
    "Pastor Warns Against Program Overload",
    "Essay Argues for Fewer Church Programs",
    "Op-ed Claims Mainline Giving Has Collapsed",
    "Op-Ed Claims Mainline Giving Has Collapsed",
    "Editor Insists the Church Needs Fewer Programs",
    "Reviewer Suggests the Book Falls Short",
    "Theologian Writes That Heaven Keeps Our Memories",
    "Commentator Urges Churches to Cut Programs",
    "Analyst Says Giving Will Keep Falling",
    "Scholar Maintains the Letter Is Authentic",
    "Critic Says the Film Misreads Grace",
    "Critics Say the Film Misreads Grace",
    "Observers Say the Vote Changes Little",
    "Mainline Giving Has Collapsed, Writer Says",
    "Mainline Giving Has Collapsed, Russell Moore Says",
    "Churches Need Fewer Programs, Author Contends.",
    "Tim Keller Contends Churches Need Fewer Programs",
    "Mohler Insists Seminaries Hold the Line",
])
def test_scaffolding_is_rejected(title):
    assert tr.attribution_scaffold_rejection(title) == SCAFFOLD


@pytest.mark.parametrize("title", [
    "Why the Church Needs Fewer Programs",
    "The Quiet Collapse of Mainline Giving",
    "Churches Are Losing Their Civic Role",
    "Scripture Belongs Beyond the Quiet Time",
    "Why Good Stories Shape Moral Character",
    "Hope for Gen-Z's Dating Crisis",
    "Thanksgiving Is Just the Start",
    "Don't Let Influencers Make a Fool of You",
    "Gratitude Strengthens the Soul",
    "What Pixar Movies Teach Us About Being Human",
    "Mainline Giving: The Quiet Collapse",
    # Real RealClear opinion headlines from the Dec 6 2026 sample.
    "Aaron Rodgers Violated the Code",
    "Feasting Without Fasting Makes You Sick",
    "The Slow Death of MAHA",
    "Congress Must Pass the Fix Our Forests Act",
])
def test_realclear_claims_pass(title):
    assert tr.attribution_scaffold_rejection(title) is None


@pytest.mark.parametrize("title", [
    # News attribution: a named newsmaker or body first, then a news verb.
    "Bernanke Says Crisis Damage Likely To Be Long Lasting",
    "GAO Warns Pentagon Acquisition Reforms Moving Too Slow",
    "Trudeau Claims India Was Involved in Killing of Sikh Leader in Canada",
    "Saudi Arabia Says This Year's Hajj Pilgrimage Will Return to Pre-COVID Levels",
    "Trump Warns Iran: 'Nice Doesn't Usually Work'",
    "Amber Shana Williams Says Actors Must Advocate for Character Authenticity",
    "Christian Smith: Traditional American Faith Is in Demise",
    "Study: School Cellphone Bans Help Plug the Leak",
    # Acts, which are not saying verbs.
    "Ohio State Likely Violated Free Speech, Judge Rules",
    "Supreme Court Rules for Faith-Based Charter School",
    "Pastor Fired After Sermon on Giving",
    "Pastor Reflects on Tithing and Generosity",
    "After the Fire, Church Says It Will Rebuild",
    # A group in the news, as in a survey story.
    "Pastors Say Burnout Is Rising",
    "Teachers Using AI Say It Frees Up Time",
])
def test_news_attribution_passes(title):
    assert tr.attribution_scaffold_rejection(title) is None


def test_publishers_own_opinion_verb_may_stay():
    original = "Why N. T. Wright Argues for a Later Date"
    assert tr.attribution_scaffold_rejection("Why Wright Argues for a Later Date", original) is None
    assert tr.attribution_scaffold_rejection("Why Wright Argues for a Later Date",
                                             "Wright on dating the letter") == SCAFFOLD
    # The generic figure and the trailing tag are rejected whatever the original says.
    assert tr.attribution_scaffold_rejection("A Later Date Fits Best, Wright Argues", original) == SCAFFOLD


def test_no_headline_in_the_realclear_sample_is_rejected():
    rows = json.loads(SAMPLE.read_text())["headlines"]
    assert len(rows) >= 150
    hits = [r["title"] for r in rows if tr.attribution_scaffold_rejection(r["title"])]
    assert hits == []


def test_check_rewrite_names_the_reason():
    art = _art("Read Well to Live Well", "Good stories shape moral character.")
    cleaned, reason, words = tr.check_rewrite(art, "Good Stories Shape Moral Character, Writer Argues")
    assert reason == SCAFFOLD and words == []
    assert tr.check_rewrite(art, "Why Good Stories Shape Moral Character")[1] is None
    assert SCAFFOLD in tr.RETRY_REASONS


# ── The retry ───────────────────────────────────────────────────────────────

READ = ("Read Well to Live Well", "Good stories shape moral character.")


def test_scaffolded_reply_is_retried_and_the_clean_claim_is_accepted(monkeypatch, capsys):
    prompts = _client(monkeypatch, [
        "Good Stories Shape Moral Character, Writer Argues",
        "Good Stories Shape Moral Character",
    ])
    stats = tr.new_stats()
    a = tr.rewrite_title(_art(*READ), stats=stats)
    assert a["rewritten_title"] == "Good Stories Shape Moral Character"
    assert a["rewrite_retried"] == SCAFFOLD
    assert "rewrite_rejected" not in a
    assert stats == {"sent": 1, "skipped": 0, "accepted": 1, "unchanged": 0, "rejected": 0, "errors": 0,
                     "retried": 1, "retry_accepted": 1, "rejected_by_reason": {}}
    assert len(prompts) == 2 and prompts[1].startswith(prompts[0])
    feedback = prompts[1][len(prompts[0]):]
    assert "Good Stories Shape Moral Character, Writer Argues" in feedback
    assert "RealClear never does this" in feedback
    assert "State the claim or the news directly" in feedback
    assert f"Rewrite rejected, retrying ({SCAFFOLD})" in capsys.readouterr().out


def test_second_scaffolded_reply_falls_back_to_the_publisher_title(monkeypatch, capsys, tmp_path):
    prompts = _client(monkeypatch, [
        "Good Stories Shape Moral Character, Writer Argues",
        "Good Stories Shape Moral Character, Author Says",
    ])
    path = tmp_path / "title_rewrite_health.json"
    out = tr.rewrite_titles([_art(READ[0] + " | Example", READ[1])], enabled=True, health_path=path)
    a = out[0]
    assert len(prompts) == 2
    assert a["rewritten_title"] == READ[0]            # cleaned publisher title
    assert a["rewrite_rejected"] == SCAFFOLD
    report = json.loads(path.read_text())
    assert report["sent"] == 1 and report["accepted"] == 0 and report["rejected"] == 1
    assert report["retried"] == 1 and report["retry_accepted"] == 0
    assert report["rejected_by_reason"] == {SCAFFOLD: 1}
    printed = capsys.readouterr().out
    assert f"Rewrite rejected ({SCAFFOLD})" in printed
    assert f"rejected by reason: {SCAFFOLD} 1" in printed


def test_uncredited_should_retry_does_not_ask_for_a_credit(monkeypatch):
    prompts = _client(monkeypatch, ["Christians Must Tithe Ten Percent",
                                    "Why Tithing Still Shapes Generosity"])
    a = tr.rewrite_title(_art("On tithing", "A pastor reflects on tithing and generosity."),
                         stats=tr.new_stats())
    assert a["rewrite_retried"] == "REWRITE_UNCREDITED_OPINION"
    feedback = prompts[1][len(prompts[0]):]
    assert "Leave the word out" in feedback
    assert "Do not credit the claim to a writer, author or pastor" in feedback
    for reason in tr.RETRY_REASONS:
        assert not tr.attribution_scaffold_rejection(
            tr.retry_feedback(reason, "Headline", ["word"]).split('". ', 1)[1].split(" (")[0])


def test_crediting_a_should_to_the_writer_is_no_longer_a_way_out(monkeypatch):
    # Before Dec 6 2026 the tag satisfied the opinion guard. Now it is rejected
    # for the tag, and without the tag for the uncredited should.
    art = _art("On tithing", "A pastor reflects on tithing and generosity.")
    assert tr.check_rewrite(art, "Christians Should Tithe Ten Percent, Writer Argues")[1] == SCAFFOLD
    assert tr.check_rewrite(art, "Christians Should Tithe Ten Percent")[1] == "REWRITE_UNCREDITED_OPINION"


# ── The prompt comes from the guide ─────────────────────────────────────────

_GENERIC = re.compile(
    r"\b(?:writer|author|columnist|pastor|essay|op-?ed|critics?|editor|reviewer|theologian|"
    r"commentator|analyst|scholar|observer)s?\s+(?:argues?|says?|contends?|claims?|warns?|"
    r"insists?|suggests?|writes?|urges?)\b", re.IGNORECASE)


def test_prompt_is_built_from_the_guide():
    rules = tr.load_voice_block("PROMPT-RULES")
    examples = tr.load_voice_block("PROMPT-EXAMPLES")
    assert rules in tr.REWRITE_PROMPT and examples in tr.REWRITE_PROMPT
    assert tr.REWRITE_PROMPT == tr.build_prompt()
    assert tr.VOICE_GUIDE_PATH == GUIDE
    sent = tr.REWRITE_PROMPT.format(title="T", summary="S")
    assert "Original title: T" in sent and "Article summary: S" in sent


def test_a_guide_without_the_blocks_is_an_error(tmp_path):
    bad = tmp_path / "realclear_voice.md"
    bad.write_text("# guide\n\nno marked blocks\n")
    with pytest.raises(RuntimeError):
        tr.build_prompt(bad)


def test_prompt_never_teaches_the_scaffolding():
    """Fails if "Writer Argues" (or any generic figure + saying verb) comes
    back as guidance or as a good example. It may be named only in a line
    that forbids it."""
    prompt = tr.REWRITE_PROMPT
    assert "credit it to the writer" not in prompt
    for line in prompt.splitlines():
        if _GENERIC.search(line) or re.search(r",\s+\w+\s+Argues\b", line):
            assert "Never write" in line, line
    assert "Never write \"Writer Argues\"" in prompt


def test_every_prompt_example_is_in_realclear_voice():
    shown = re.findall(r'RealClear: "([^"]+)"', tr.REWRITE_PROMPT)
    assert len(shown) >= 5
    assert "Why the Church Needs Fewer Programs" in shown
    assert "The Quiet Collapse of Mainline Giving" in shown
    for headline in shown:
        assert tr.attribution_scaffold_rejection(headline) is None, headline


def test_guide_states_the_ban_and_has_no_dashes():
    text = GUIDE.read_text()
    assert "Never use attribution scaffolding" in text
    assert "supersedes" in text
    assert "REWRITE_ATTRIBUTION_SCAFFOLD" in text
    for path in (GUIDE, SAMPLE, ROOT / "curator" / "title_rewriter.py", Path(__file__)):
        body = path.read_text()
        assert chr(0x2014) not in body and chr(0x2013) not in body, path.name
    # Good headlines in the guide's Christian Curator table all pass.
    good = [row.split("|")[3].strip() for row in text.splitlines()
            if row.startswith("| ") and " Argues" in row]
    assert len(good) >= 8
    for headline in good:
        assert tr.attribution_scaffold_rejection(headline) is None, headline


# ── Fact guards are still in force ──────────────────────────────────────────

def test_fact_guards_still_reject():
    art = _art("On tithing", "A pastor reflects on tithing and generosity.")
    # An invented person.
    assert tr.check_rewrite(art, "Tim Keller Reflects on Tithing and Generosity")[1:] == (
        "REWRITE_UNKNOWN_ENTITY", ["Tim", "Keller"])
    # An invented "report".
    assert tr.check_rewrite(art, "New Report Details Tithing and Generosity")[1:] == (
        "REWRITE_INVENTED_NOUN", ["report"])
    # A Why / How title rewritten as a statement.
    why = _art("Why paper books endure", "Digital reading has not displaced the printed page.")
    assert tr.check_rewrite(why, "Paper Books Outlast Digital Reading")[1] == "REWRITE_CHANGES_MODALITY"
    how = _art("How to Think About Generosity and Charitable Giving as a Christian",
               "A guide to generosity and charitable giving for Christians.")
    assert tr.check_rewrite(how, "Christians Are Called to Generous Giving")[1] == "REWRITE_CHANGES_MODALITY"
    # A should the title never used.
    assert tr.check_rewrite(art, "Christians Must Tithe Ten Percent")[1] == "REWRITE_UNCREDITED_OPINION"
