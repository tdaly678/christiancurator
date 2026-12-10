"""
title_rewriter.py: uses Claude to rewrite article titles in RealClear house voice.

Goal: understated news curation headlines in the RealClearPolitics /
RealClearReligion style that state a claim, never clickbait or promo copy.
The original title is preserved; the rewritten version is stored separately.

ON for the daily product: .github/workflows/daily_run.yml sets
CC_REWRITE_TITLES=1 on the "Run pipeline" step, so main.py rewrites titles
after scoring. Without the flag (local runs, tests) articles keep the cleaned
publisher headline. Every display path reads `rewritten_title or title`.

Every rewrite is gated by headline_voice.rewrite_rejection() (hard rejects,
dated column check, listicle and claimless-label rules, voice demotions). A
rewrite that fails falls back to the cleaned original, display_title().

Fact guards (Nov 22 2026, S1 3.4): a rewrite may not say more than the piece.
  - keep_publisher_title(): roundups, podcast episodes, newsletters and
    titles ending in "?" (KEEP_QUESTION, S10) are never sent to Claude; they
    keep the cleaned publisher title.
  - fact_rejection() discards a rewrite that
      REWRITE_CHANGES_MODALITY    turns a question ("What will we remember in
                                  the afterlife?", "Why paper books endure")
                                  into a statement (a question ends in "?"
                                  or opens with Why, How or What)
      REWRITE_UNCREDITED_OPINION  adds should / must / ought that the original
                                  title does not have, unless a named person
                                  is reported saying it ("Mohler Says ...").
                                  The fix is to drop the word, never to
                                  append a credit (see Dec 6 2026 below)
      REWRITE_INVENTED_NOUN       adds a noun such as "white paper", "report",
                                  "study" or "groups" that the original title
                                  and summary never use
      REWRITE_UNKNOWN_ENTITY      names a person, body or work (acronym,
                                  initials, or a capitalized word outside
                                  common vocabulary) absent from the original
                                  title, summary, byline and outlet

Dec 5 2026: the guards were rejecting about half of all rewrites (accepted
share of sent fell from about 78% to about 43% after Nov 22), most of them
wrongly. Three changes, none of which loosens a guard rule:
  - Common vocabulary now includes the shipped word list
    (curator/common_vocab.py, curator/data/common_words.txt.gz), so an
    ordinary Title Case word (Felonies, Revenue, Surpass) is not taken for a
    name. Names, acronyms and initials the source never uses are still
    rejected.
  - A rewrite rejected for one of RETRY_REASONS gets ONE more Claude call
    that states the reason in plain words (retry_feedback()). The second
    headline passes the same gates or the cleaned publisher title is shown.
  - Every rejection is logged with its reason (a META_REPLY used to be
    silent), the run's counts go to docs/title_rewrite_health.json, and an
    accepted share under WARN_ACCEPTED_RATE raises a ::warning annotation.

Dec 6 2026: 12 of the day's 41 rewrites ended in "Writer Argues", "Author
Argues" or "Pastor Argues", because the prompt asked for that credit. RealClear
never writes it (0 of 599 headlines sampled that day; the byline names the
writer). The voice rules and examples in the prompt now come from the style
guide, curator/data/realclear_voice.md (the PROMPT-RULES and PROMPT-EXAMPLES
blocks), and attribution_scaffold_rejection() rejects the scaffolding with
REWRITE_ATTRIBUTION_SCAFFOLD, which gets the one retry like the fact guards.
No fact guard changed.

Dec 10 2026: the rewriter was healthy (81% of sent accepted) but the Lead was a
raw publisher label, because every fallback path may show one and nothing
looked at the visible slots (curator/title_health.py has the full account).
In this module, with every guard rule kept:
  - a rewrite rejected as a claimless label (DEMOTE_CLAIMLESS_SHORT) gets the
    one retry, with the instruction to state the claim with a verb
  - every title shown without a rewrite goes through headline_case(), so a
    sentence case question is shown in Title Case; display_title() also
    strips a leading serial number ("800. ")
  - a refusal is recognized by whole words: "AI Cannot Replace ..." used to
    match the refusal phrase "i cannot" and was thrown away as a META_REPLY
  - a reply equal to the publisher title is counted as "unchanged", not
    "accepted", and each article carries rewrite_status (accepted, unchanged,
    kept, rejected, error, no_summary) for the visible health counts
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from curator.ai_health import record_failure
from curator.common_vocab import is_common_word
from curator.headline_voice import (
    NEWS_VERBS, display_title, hard_reject, hard_reject_description, headline_case,
    rewrite_rejection, strip_dashes,
)
from curator.highlight import is_highlighted
from curator.media_kind import looks_like_audio_video

load_dotenv()

client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

REWRITE_TITLES_ENABLED = os.environ.get("CC_REWRITE_TITLES", "").strip() == "1"

# The voice rules and the examples in the prompt are read from the style guide,
# so the guide is the one place to edit them. The fact rules stay here, next to
# the guards that enforce them.
VOICE_GUIDE_PATH = Path(__file__).parent / "data" / "realclear_voice.md"


def load_voice_block(name: str, path: Path = VOICE_GUIDE_PATH) -> str:
    """The text between <!-- NAME:START --> and <!-- NAME:END --> in the guide.

    Raises when the guide or the block is missing: a prompt with no voice
    rules must never be sent.
    """
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"<!-- {re.escape(name)}:START -->\n(.*?)\n<!-- {re.escape(name)}:END -->",
                  text, re.DOTALL)
    if not m or not m.group(1).strip():
        raise RuntimeError(f"{path.name} has no {name} block")
    return m.group(1).rstrip()


_PROMPT_HEAD = """\
You are a headline editor for Christian Curator, a news curation front page for \
evangelical readers written in RealClear Media house voice (RealClearPolitics, \
RealClearReligion). RealClear headlines are understated and plain. They state what \
happened, or state the piece's claim directly, in the words of a wire editor, and \
let the claim carry the weight. The writer's name is printed under the headline, so \
the headline itself never says who is arguing.

Rewrite the article title using these rules:
"""

_PROMPT_FACT_RULES = """\
- Keep the original's form: if the original is a question or a "Why" / "How" \
title, the headline stays a question or a "Why" / "How" headline
- Never add a document or group the summary does not name: no "white paper", \
"report", "study", "survey", "statement", "groups", "leaders" or "coalition" \
unless the original title or summary uses that word
- Never add a person, church, outlet or organization the original title or summary \
does not name
- Never return a dated show or column title such as \
"The World and Everything in It: November 3, 2026" or "Works & Wonders (November 1)". \
For a dated show or briefing, drop the show name and the date and headline the \
single most important news item in the summary.
- Never return a bare label such as "The Tyranny of Preferences"; say what it claims
- Do NOT invent facts, names, numbers or topics not in the original title or summary
- If the original title already makes a clear claim in this voice, return it unchanged
- Return ONLY the headline, nothing else

Examples of the voice to aim for:
"""

_PROMPT_TAIL = """

Original title: {title}
Article summary: {summary}
"""


def build_prompt(path: Path = VOICE_GUIDE_PATH) -> str:
    """The rewrite prompt: head, the guide's rules, the fact rules, the guide's
    examples, then the {title} and {summary} slots."""
    def literal(text: str) -> str:   # guide text is not a format string
        return text.replace("{", "{{").replace("}", "}}")
    return (_PROMPT_HEAD + literal(load_voice_block("PROMPT-RULES", path)) + "\n"
            + _PROMPT_FACT_RULES + literal(load_voice_block("PROMPT-EXAMPLES", path))
            + _PROMPT_TAIL)


REWRITE_PROMPT = build_prompt()

MAX_RETRIES = 4
RETRY_DELAYS = [5, 15, 30, 60]
REWRITE_MODEL = "claude-haiku-4-5-20251001"

# A first rewrite rejected for one of these gets one more Claude call with the
# reason spelled out. Hard rejects, a META_REPLY and the other DEMOTE_* voice
# rules go straight to the cleaned publisher title. A claimless label
# (DEMOTE_CLAIMLESS_SHORT) is fixable, so it is retried (Dec 10 2026).
RETRY_REASONS = frozenset((
    "REWRITE_CHANGES_MODALITY", "REWRITE_UNCREDITED_OPINION",
    "REWRITE_INVENTED_NOUN", "REWRITE_UNKNOWN_ENTITY",
    "REWRITE_ATTRIBUTION_SCAFFOLD", "DEMOTE_CLAIMLESS_SHORT",
))

# Run health. The file is committed by the daily workflow, like
# docs/feed_health.json. Below WARN_ACCEPTED_RATE (accepted / sent) the run
# prints a ::warning annotation; it never fails the job.
HEALTH_PATH = Path(__file__).parent.parent / "docs" / "title_rewrite_health.json"
WARN_ACCEPTED_RATE = 0.60
WARN_MIN_SENT = 10
STAT_KEYS = ("sent", "skipped", "accepted", "unchanged", "rejected", "errors", "retried",
             "retry_accepted")


def _looks_like_headline(text: str) -> bool:
    """Return False if the model's response looks like a meta-reply rather than a rewritten title."""
    if not text:
        return False
    # Too long to be a headline (>120 chars), or contains phrases typical of a confused/refusal response
    if len(text) > 120:
        return False
    return not _REFUSAL_RE.search(text.translate(_APOS))


# Phrases of a confused or refusing reply, matched as whole words. Until
# Dec 10 2026 they were substrings, so the headline "AI Cannot Replace the
# Historian's Interpretive Work" matched "i cannot" and was thrown away.
_REFUSAL_RE = re.compile(
    r"\b(?:i need (?:to see|more)|i(?:'d| would) need|could you (?:please )?(?:provide|share)|"
    r"article summary|please (?:provide|share)|i cannot|i can't|i'm unable|i am unable|"
    r"i don't have|i do not have|you've included|more information|more context|"
    r"not enough (?:information|context|detail))\b", re.IGNORECASE)


_LABEL_RE = re.compile(r"^(?:realclear|headline|rewritten(?:\s+title|\s+headline)?|title)\s*:\s*",
                       re.IGNORECASE)


def _headline_line(reply: str) -> str:
    """The headline in a reply that carries more than the headline.

    Claude sometimes adds a note under the headline, or a lead-in line above
    it. Until Dec 5 2026 the whole reply was measured, so "Headline" plus a
    two line note was over 120 characters and counted as a META_REPLY with
    nothing logged. The first line that is not a lead-in ("Here is the
    headline:") is the headline; it still passes every gate below.
    """
    for line in (reply or "").splitlines():
        line = _LABEL_RE.sub("", line.strip().strip("*#").strip())
        if line and not line.endswith(":"):
            return line
    return ""


_QUOTES = "\"“”"
_APOS = str.maketrans({"’": "'", "‘": "'"})


def _unwrap_quotes(text: str) -> str:
    """Remove one pair of double quotes that wraps the whole reply.

    Only a wrapping pair is removed. A headline that opens or closes with a
    quoted phrase ('"The Elect Lady" in 2 John ...') keeps both of its quote
    marks; a plain str.strip('"') used to cut the opening one and leave the
    closing one dangling.
    """
    t = (text or "").strip()
    if (len(t) >= 2 and t[0] in _QUOTES and t[-1] in _QUOTES
            and not any(c in _QUOTES for c in t[1:-1])):
        return t[1:-1].strip()
    return t


def _fallback_title(article: dict) -> str:
    """The cleaned publisher title shown when a rewrite is skipped or rejected.

    A sentence case title is shown in Title Case (headline_case(): capitals
    only, no word changes), so a kept question reads like the rest of the page.
    """
    return headline_case(display_title(article["title"], article.get("source_name"))
                         or article["title"])


def _same_title(a: str, b: str) -> bool:
    """Equal once case, punctuation and spacing are set aside."""
    def squeeze(t):
        return re.sub(r"[^a-z0-9]", "", (t or "").translate(_APOS).lower())
    return squeeze(a) == squeeze(b)


# ── Fact guards ──────────────────────────────────────────────────────────────

# Nouns a rewrite may not introduce: they assert a document, a study or a
# collective actor the piece may not have ("ERLC ... in New White Paper" for a
# podcast, "Christian Groups Denounce" for one editorial).
INVENTED_NOUNS = (
    "white paper", "report", "reports", "study", "studies", "survey", "surveys",
    "poll", "polls", "research", "researchers", "data", "statement", "statements",
    "resolution", "letter", "petition", "lawsuit", "ruling", "guidelines",
    "group", "groups", "leaders", "coalition", "lawmakers", "experts", "scholars",
    "publisher", "publishers", "organizations", "activists", "critics", "advocates",
    "readers", "theologians",
)
_INVENTED_RE = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in sorted(INVENTED_NOUNS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE)

# A title is a question when it ends in "?" or opens with Why, How or What
# (S10, Nov 23 2026). "When Democrats Show Up for Men" or "Is Coming" style
# openers without a "?" are statements.
_QUESTION_OPEN_RE = re.compile(r"^\s*(?:why|how|what)\b", re.IGNORECASE)
_NORMATIVE_RE = re.compile(
    r"\b(?:should|must|ought|need\s+to|needs\s+to|have\s+to|has\s+to)\b", re.IGNORECASE)
_CREDIT_RE = re.compile(
    r"\b(?:argues?|says?|writes?|contends?|urges?|warns?|asks?|insists?|claims?|"
    r"believes?|thinks?|suggests?|calls?|maintains?|according\s+to)\b",
    re.IGNORECASE)

# Words a headline may use without the source naming them: function words,
# attribution verbs and the site's everyday nouns. Any other capitalized word
# in a rewrite that the source lacks must appear in lowercase in today's
# summaries (common vocabulary, build_vocab()), or it is taken for a name.
_BASE_VOCAB = frozenset("""
    a an the and but or nor for of in on at to by as vs via up per from with without
    over under into onto after before about against among amid between through during
    is are was were be been being am has have had do does did can could will would
    should shall may might must not no new old more most less least many much few
    why how what when where who whom whose which this that these those it its they
    their them he his she her we our you your i my one two three four five first
    also just even only ever never all every some any own other others both each
    still yet not so than then there here out off down back
    argues argue says say writes write warns warn urges urge asks ask contends
    insists claims calls call weighs weigh faces face sees see finds find makes make
    takes take shows show offers offer explains explain remains remain still now
    again case cases way ways writer writers author pastor pastors church churches
    christian christians christianity faith faithful believers believer evangelical
    evangelicals god jesus christ gospel bible biblical scripture theology
    theologian theological prayer worship ministry life lives people world culture
""".split())
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z.'\-]*[A-Za-z]|[A-Z]")
_WORDS_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def _stem(word: str) -> str:
    w = word.translate(_APOS).lower().strip(".'")
    w = re.sub(r"'s$", "", w)
    for suf in ("ies", "es", "s", "ed", "ing", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def _source_text(article: dict) -> str:
    # The byline and outlet count as named in the piece ("..., Mathis Argues").
    parts = [article.get("original_title") or "", article.get("title") or "",
             article.get("summary") or "", article.get("description") or "",
             article.get("author") or "", article.get("source_name") or ""]
    return " ".join(re.sub(r"<[^>]+>", " ", p) for p in parts).translate(_APOS)


def build_vocab(articles: list[dict]) -> set[str]:
    """Stems of words that appear in lowercase in today's summaries and feed
    text: common vocabulary, so a capitalized rewrite word in it is not taken
    for a name. Names are capitalized in running text, so they never enter."""
    vocab = set()
    for a in articles:
        raw = (a.get("summary") or "") + " " + (a.get("full_content") or "")[:20000]
        text = re.sub(r"<[^>]+>", " ", raw)
        for w in re.findall(r"\b[a-z][a-z'\-]+\b", text):
            vocab.add(_stem(w))
    return vocab


def _is_question(title: str) -> bool:
    t = (title or "").strip()
    return t.endswith("?") or bool(_QUESTION_OPEN_RE.match(t))


def keep_publisher_title(article: dict) -> str | None:
    """Why the publisher's title is kept without a rewrite, or None.

    Roundups, podcast episodes and newsletters are presented under their own
    titles: a rewrite of one of them states a claim the piece never makes.
    Titles ending in "?" are kept too (KEEP_QUESTION): a rewrite could only
    restate the question or answer it.
    """
    title = article.get("original_title") or article.get("title") or ""
    # Highlighted research sources (Burge) keep their own headlines: past
    # rewrites added claims ("Study Finds") and drifted from day to day.
    if is_highlighted(article):
        return "KEEP_HIGHLIGHT"
    if looks_like_audio_video(article):
        return "KEEP_PODCAST"
    reason = hard_reject(title) or hard_reject_description(article.get("summary") or "")
    if reason in ("HARD_REJECT_ROUNDUP", "HARD_REJECT_PROMO"):
        return "KEEP_ROUNDUP"
    if re.search(r"\bnewsletter\b|\bround-?up\b|\ba la carte\b", title, re.IGNORECASE):
        return "KEEP_NEWSLETTER"
    # A question the publisher asked stays the publisher's question (S10).
    if title.strip().endswith("?"):
        return "KEEP_QUESTION"
    return None


def _entity_tokens(candidate: str, vocab: set[str]) -> list[str]:
    """Words in the rewrite that look like names: acronyms, initials, internal
    capitals, or capitalized words outside common vocabulary.

    Common vocabulary is the base list, the day's lowercase words (`vocab`)
    and the shipped word list (curator.common_vocab). A possessive is read as
    its noun ("Lewis's" is "Lewis").
    """
    out = []
    for tok in _TOKEN_RE.findall(candidate.translate(_APOS)):
        for part in tok.split("-"):
            part = re.sub(r"'s$", "", part.strip(".'"))
            if not part or not part[0].isupper():
                continue
            letters = re.sub(r"[^A-Za-z]", "", part)
            if len(letters) >= 2 and letters.isupper():          # ERLC, SBC, C.S
                out.append(part)
            elif "." in part or re.search(r"[a-z][A-Z]", part):  # McDonald
                out.append(part)
            else:
                low = part.lower()
                stem = _stem(part)
                if (low not in _BASE_VOCAB and stem not in _BASE_VOCAB and stem not in vocab
                        and low not in NEWS_VERBS and not is_common_word(part)):
                    out.append(part)
    return out


_INITIALS_RE = re.compile(r"\b(?:[A-Z]\.\s?){1,3}[A-Z]?\b\.?|\b[A-Z]{2,3}\b")
_LEADING_INITIALS_RE = re.compile(r"\b((?:[A-Z]\.\s?){1,3})(?=([A-Z][A-Za-z]+))")


def _squeeze(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def unknown_entities(candidate: str, article: dict, vocab: set[str] | None = None) -> list[str]:
    """Name-like words in the rewrite that the source never uses.

    Initials are matched by their letters, so "C.S. Lewis" in the rewrite is
    known when the source writes "C. S. Lewis" or "CS Lewis". Initials set
    before a surname the source does use ("C.S. Lewis's" for a piece that says
    "Lewis") go with that surname and are not a new name.
    """
    source = _source_text(article)
    source_low = source.lower()
    words = _WORDS_RE.findall(source)
    source_stems = {_stem(w) for w in words} | {_stem(p) for w in words for p in w.split("-") if p}
    source_initials = {_squeeze(m) for m in _INITIALS_RE.findall(source)}
    vocab = (vocab or set()) | build_vocab([article])

    def known(word: str) -> bool:
        return word.lower() in source_low or _stem(word) in source_stems

    def drop_initials(m: re.Match) -> str:
        # Only before a surname: "U.S. Churches" keeps its "U.S." for the check.
        surname = m.group(2)
        is_name = surname.lower() not in _BASE_VOCAB and not is_common_word(surname)
        return "" if is_name and known(surname) else m.group(1)

    text = _LEADING_INITIALS_RE.sub(drop_initials, candidate.translate(_APOS))
    out = []
    for tok in _entity_tokens(text, vocab):
        if known(tok):
            continue
        if "." in tok and _squeeze(tok) in source_initials:
            continue
        out.append(tok)
    return out


def invented_nouns(candidate: str, article: dict) -> list[str]:
    """INVENTED_NOUNS in the rewrite that the title and summary never use."""
    source = _source_text(article)
    source_low = source.lower()
    words = _WORDS_RE.findall(source)
    source_stems = {_stem(w) for w in words} | {_stem(p) for w in words for p in w.split("-") if p}
    out = []
    for m in _INVENTED_RE.finditer(candidate):
        noun = m.group(1).lower()
        if (not re.search(r"\b" + re.escape(noun) + r"\b", source_low)
                and not all(_stem(w) in source_stems for w in noun.split())):
            out.append(noun)
    return out


def fact_rejection(candidate: str, article: dict, vocab: set[str] | None = None) -> str | None:
    """Why a rewrite says more than the piece does, or None (see module doc)."""
    original = article.get("original_title") or article.get("title") or ""

    if _is_question(display_title(original)) and not _is_question(candidate):
        return "REWRITE_CHANGES_MODALITY"

    if (_NORMATIVE_RE.search(candidate) and not _NORMATIVE_RE.search(original)
            and not _CREDIT_RE.search(candidate)):
        return "REWRITE_UNCREDITED_OPINION"

    if invented_nouns(candidate, article):
        return "REWRITE_INVENTED_NOUN"

    if unknown_entities(candidate, article, vocab):
        return "REWRITE_UNKNOWN_ENTITY"
    return None


# ── Attribution scaffolding (Dec 6 2026) ─────────────────────────────────────
#
# RealClear states the claim and lets the byline name the writer. The study in
# curator/data/realclear_voice.md (599 headlines, Dec 6 2026) found no headline
# that credits a claim to a generic figure, no trailing ", Name Argues" tag,
# and no use at all of argues, contends, insists, writes or suggests.
#
# Rejected:
#   1. a generic figure + a saying verb, anywhere: "Writer Argues", "Author
#      Says", "Pastor Warns", "Essay Argues", "Critics Say"
#   2. a trailing tag with a saying verb, whoever is named: "..., Docter Argues"
#   3. argues / contends / insists / opines in any position ("Christian Smith
#      Argues ..."), unless the publisher's own title uses the verb
#
# Allowed, because RealClear does write them for news: a named person or body
# first, then a news verb ("Bernanke Says ...", "GAO Warns ...", "Trudeau
# Claims ..."), the colon form ("Mohler: ..."), and act verbs that are not
# saying verbs ("..., Judge Rules", "Pastor Fired After ..."). "Pastors Say"
# (plural) is a survey story's subject and passes; "Pastor Says" does not.
SCAFFOLD_SUBJECTS = (
    "writer", "author", "columnist", "essayist", "essay", "op-ed", "oped", "op ed",
    "editorial", "article", "column", "blogger", "editor", "reviewer", "theologian",
    "commentator", "analyst", "scholar", "critic", "observer", "contributor",
)
_SAYING_VERBS = (r"(?:argu(?:es?|ed|ing)|sa(?:ys?|id)|contends?|claims?|warns?|insists?|"
                 r"suggests?|writes?|wrote|urges?|maintains?|asserts?|believes?|thinks?|"
                 r"opines?|explains?|observes?|notes?|concludes?)")
_SCAFFOLD_GENERIC_RE = re.compile(
    r"\b(?:(?:" + "|".join(s.replace(" ", r"\s") for s in SCAFFOLD_SUBJECTS) + r")s?|pastor|preacher)"
    r"\s+" + _SAYING_VERBS + r"\b", re.IGNORECASE)
_SCAFFOLD_TAIL_RE = re.compile(r",\s+[^,]{1,48}?\s+" + _SAYING_VERBS + r"\s*[.]?$", re.IGNORECASE)
_OPINION_VERB_RE = re.compile(r"\b(argues?|contends?|insists?|opines?)\b", re.IGNORECASE)


def attribution_scaffold_rejection(candidate: str, original: str = "") -> str | None:
    """REWRITE_ATTRIBUTION_SCAFFOLD when the headline credits its claim the way
    RealClear never does ("..., Writer Argues"), else None. See the note above.

    `original` is the publisher's title: an opinion verb it already uses
    ("Why Wright Argues for a Later Date") may stay.
    """
    text = (candidate or "").translate(_APOS).strip()
    if _SCAFFOLD_GENERIC_RE.search(text) or _SCAFFOLD_TAIL_RE.search(text):
        return "REWRITE_ATTRIBUTION_SCAFFOLD"
    original_low = (original or "").lower()
    for m in _OPINION_VERB_RE.finditer(text):
        if not re.search(r"\b" + m.group(1).lower().rstrip("s") + r"s?\b", original_low):
            return "REWRITE_ATTRIBUTION_SCAFFOLD"
    return None


def check_rewrite(article: dict, candidate: str,
                  vocab: set[str] | None = None) -> tuple[str, str | None, list[str]]:
    """(cleaned headline, rejection reason or None, the words at fault).

    The reply is cut to its headline line and cleaned (quotes, dashes, emoji,
    service tails), then checked with headline_voice.rewrite_rejection(),
    attribution_scaffold_rejection() and fact_rejection(). The words at fault are the unknown entities or invented
    nouns; other reasons have none.
    """
    cleaned = strip_dashes(display_title(_unwrap_quotes(_headline_line(candidate)),
                                         article.get("source_name")))
    if not _looks_like_headline(cleaned):
        return cleaned, "META_REPLY", []
    # Fact guards first: a headline that both invents something and carries a
    # credit tag is reported for the invention.
    reason = (rewrite_rejection(cleaned, article["title"])
              or fact_rejection(cleaned, article, vocab)
              or attribution_scaffold_rejection(
                  cleaned, article.get("original_title") or article["title"]))
    words: list[str] = []
    if reason == "REWRITE_UNKNOWN_ENTITY":
        words = unknown_entities(cleaned, article, vocab)
    elif reason == "REWRITE_INVENTED_NOUN":
        words = invented_nouns(cleaned, article)
    return cleaned, reason, words


def _log_rejection(article: dict, candidate: str, cleaned: str, reason: str,
                   words: list[str], attempt: str = "") -> None:
    """One log line per rejected reply, whatever the reason."""
    detail = reason + (": " + ", ".join(words) if words else "")
    shown = cleaned
    if reason == "META_REPLY":
        shown = " ".join((candidate or "").split())[:160] or "(empty reply)"
    print(f"  Rewrite rejected{attempt} ({detail}): '{shown}' for '{article['title']}'")


def accept_rewrite(article: dict, candidate: str, vocab: set[str] | None = None) -> str:
    """Return the headline to show: the rewrite if it passes the voice gate, else the fallback.

    See check_rewrite(). A rejection is logged, whatever its reason, and
    recorded on the article as rewrite_rejected.
    """
    cleaned, reason, words = check_rewrite(article, candidate, vocab)
    if reason:
        _log_rejection(article, candidate, cleaned, reason, words)
        article["rewrite_rejected"] = reason
        return _fallback_title(article)
    return cleaned


def retry_feedback(reason: str, cleaned: str, words: list[str]) -> str:
    """What was wrong with the first headline, in plain words, for the retry."""
    opening = f'Your last headline was "{cleaned}". '
    if reason == "REWRITE_CHANGES_MODALITY":
        why = ("It turned a question into a statement. Keep it as a question or a Why/How "
               "headline: begin with the same Why, How or What as the original title, or end "
               "with a question mark.")
    elif reason == "REWRITE_UNCREDITED_OPINION":
        why = ("It adds should, must or need to, which the original title does not use. Leave "
               "the word out: state what the piece claims, or use a Why or How headline. Do not "
               "credit the claim to a writer, author or pastor.")
    elif reason == "REWRITE_ATTRIBUTION_SCAFFOLD":
        why = ('It credits the claim to someone ("Writer Argues", "Author Says", "Pastor Warns" '
               "or a tag such as that after a comma). RealClear never does this, because the "
               "byline already names the writer. State the claim or the news directly, or use a "
               "Why or How headline, a colon title or a noun phrase. Do not use argues, contends "
               "or insists, and do not add should or must.")
    elif reason == "REWRITE_INVENTED_NOUN":
        named = " or ".join(f"'{w}'" for w in words) or "that noun"
        why = (f"Do not use the word {named}. The original title and summary never use it, so "
               "the headline may not either.")
    elif reason == "DEMOTE_CLAIMLESS_SHORT":
        why = ("It is a bare label with no verb, so it does not say what the piece claims. "
               "State what the piece claims, with a verb, using only what the original title "
               "and summary say. Do not add should or must, and do not credit the claim to a "
               "writer.")
    else:  # REWRITE_UNKNOWN_ENTITY
        named = ", ".join(words) or "that name"
        why = (f"Do not name {named}; the piece does not. Use only people, places, works and "
               "organizations that appear in the original title or summary.")
    return ("\n" + opening + why + " Follow every rule above and write the headline again. "
            "Return ONLY the corrected headline.\n")


def _count(stats: dict | None, key: str) -> None:
    if stats is not None:
        stats[key] = stats.get(key, 0) + 1


def _count_reason(stats: dict | None, reason: str) -> None:
    if stats is not None:
        by = stats.setdefault("rejected_by_reason", {})
        by[reason] = by.get(reason, 0) + 1


def _ask(prompt: str, title: str) -> str:
    """One Claude call, retried on a 529 overload. Raises on any other error."""
    for attempt, delay in enumerate(RETRY_DELAYS, start=1):
        try:
            message = client.messages.create(
                model=REWRITE_MODEL,
                max_tokens=60,
                messages=[{"role": "user", "content": prompt}],
            )
            return message.content[0].text
        except anthropic.APIStatusError as e:
            if e.status_code == 529 and attempt < MAX_RETRIES:
                print(f"  Title rewrite overloaded (attempt {attempt}/{MAX_RETRIES}), "
                      f"retrying in {delay}s...")
                time.sleep(delay)
            else:
                raise
    raise RuntimeError(f"title rewrite gave up after {MAX_RETRIES} overloaded attempts: {title}")


def rewrite_title(article: dict, vocab: set[str] | None = None,
                  stats: dict | None = None) -> dict:
    """Rewrite a single article title using Claude, with retry on 529 overload.

    `stats`, when given, counts the outcome: skipped (kept or nothing to
    ground on), sent (a first Claude call made), then exactly one of accepted,
    unchanged (the reply equals the publisher title), rejected or errors. retried counts second calls made after a fixable
    rejection (RETRY_REASONS) and retry_accepted the ones that passed;
    rejected_by_reason counts each final rejection by its reason.
    """
    keep = keep_publisher_title(article)
    if keep:
        article["rewritten_title"] = _fallback_title(article)
        article["rewrite_skipped"] = keep
        article["rewrite_status"] = "kept"
        _count(stats, "skipped")
        return article
    summary = article.get("summary") or ""
    # Strip HTML tags from summary for cleaner context
    summary_text = re.sub(r"<[^>]+>", "", summary).strip()[:300]

    # Skip rewrite entirely if there's nothing to ground it on
    if not summary_text:
        article["rewritten_title"] = _fallback_title(article)
        article["rewrite_status"] = "no_summary"
        _count(stats, "skipped")
        return article

    _count(stats, "sent")
    prompt = REWRITE_PROMPT.format(title=article["title"], summary=summary_text)
    article.pop("rewrite_rejected", None)

    try:
        reply = _ask(prompt, article["title"])
    except Exception as e:
        print(f"  Title rewrite error for '{article['title']}': {e}")
        record_failure("title_rewriter", e)
        article["rewritten_title"] = _fallback_title(article)
        article["rewrite_status"] = "error"
        _count(stats, "errors")
        return article

    cleaned, reason, words = check_rewrite(article, reply, vocab)
    if reason in RETRY_REASONS:
        _log_rejection(article, reply, cleaned, reason, words, attempt=", retrying")
        _count(stats, "retried")
        article["rewrite_retried"] = reason
        try:
            reply = _ask(prompt + retry_feedback(reason, cleaned, words), article["title"])
            cleaned, reason, words = check_rewrite(article, reply, vocab)
            if not reason:
                _count(stats, "retry_accepted")
        except Exception as e:
            # The first headline stands rejected; the failed call is still
            # reported to AI health.
            print(f"  Title rewrite retry error for '{article['title']}': {e}")
            record_failure("title_rewriter", e)

    if reason:
        _log_rejection(article, reply, cleaned, reason, words)
        article["rewrite_rejected"] = reason
        article["rewritten_title"] = _fallback_title(article)
        article["rewrite_status"] = "rejected"
        _count(stats, "rejected")
        _count_reason(stats, reason)
    elif _same_title(cleaned, _fallback_title(article)) or _same_title(cleaned, article["title"]):
        # Claude returned the publisher's title. It passed every gate and is
        # shown (in Title Case when the publisher used sentence case), but it
        # is not a rewrite and is not counted as one.
        article["rewritten_title"] = headline_case(cleaned)
        article["rewrite_status"] = "unchanged"
        _count(stats, "unchanged")
    else:
        article["rewritten_title"] = cleaned
        article["rewrite_status"] = "accepted"
        _count(stats, "accepted")
    return article


def new_stats() -> dict:
    stats = {k: 0 for k in STAT_KEYS}
    stats["rejected_by_reason"] = {}
    return stats


def rewrite_titles(articles: list[dict], enabled: bool | None = None,
                   health_path: Path | None = None) -> list[dict]:
    """Rewrite titles for all articles, only when enabled.

    The daily workflow enables it with CC_REWRITE_TITLES=1. When disabled,
    articles are returned untouched and keep the cleaned publisher headline.
    The run's counts are printed, checked against WARN_ACCEPTED_RATE and, when
    `health_path` is given (main.py passes HEALTH_PATH), written there.
    """
    if enabled is None:
        enabled = REWRITE_TITLES_ENABLED
    if not enabled:
        return articles
    vocab = build_vocab(articles)
    stats = new_stats()
    out = [rewrite_title(a, vocab, stats) for a in articles]
    print(summary_line(stats))
    report = health_report(stats)
    warning = health_warning(report)
    if warning:
        print(warning)
    if health_path is not None:
        write_health(report, health_path)
    return out


def summary_line(stats: dict) -> str:
    """One line per run, so the rejection log is read against the totals."""
    n = {k: stats.get(k, 0) for k in STAT_KEYS}
    line = ("  Title rewrites: {sent} sent, {skipped} skipped, {accepted} accepted, "
            "{unchanged} unchanged, {rejected} rejected, {errors} errors, {retried} retried "
            "({retry_accepted} accepted on retry)".format(**n))
    by = stats.get("rejected_by_reason") or {}
    if by:
        line += "; rejected by reason: " + ", ".join(
            f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: (-kv[1], kv[0])))
    return line


def health_report(stats: dict, now: datetime | None = None) -> dict:
    """The run's counts as stored in docs/title_rewrite_health.json."""
    now = now or datetime.now(timezone.utc)
    report = {"run_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    report.update({k: int(stats.get(k, 0)) for k in STAT_KEYS})
    report["rejected_by_reason"] = dict(sorted((stats.get("rejected_by_reason") or {}).items()))
    sent = report["sent"]
    report["accepted_rate"] = round(report["accepted"] / sent, 3) if sent else None
    report["warn_below"] = WARN_ACCEPTED_RATE
    return report


def health_warning(report: dict) -> str | None:
    """A GitHub Actions ::warning line when too few rewrites survive, else None.

    A warning only: the site still publishes with cleaned publisher titles.
    """
    rate = report.get("accepted_rate")
    if rate is None or report.get("sent", 0) < WARN_MIN_SENT or rate >= WARN_ACCEPTED_RATE:
        return None
    by = report.get("rejected_by_reason") or {}
    top = ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))[:4])
    return ("::warning title=Title rewrites::Only {accepted} of {sent} title rewrites were accepted "
            "({pct:.0f}%, warning below {floor:.0f}%). {rejected} rejected, {errors} errors. "
            "Most headlines are showing the publisher's title.{top}".format(
                accepted=report["accepted"], sent=report["sent"], pct=rate * 100,
                floor=WARN_ACCEPTED_RATE * 100, rejected=report["rejected"],
                errors=report["errors"], top=(" Top reasons: " + top + ".") if top else ""))


def write_health(report: dict, path: Path = HEALTH_PATH) -> None:
    """Write the run's counts. Never raises: health is not worth a failed run."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"  (title rewrite health not written: {e})")
