"""The Daily Pulse on the day's edition page, and the /daily/ redirect stub.

Since Dec 3 2026 there is one page per day: /archive/YYYY-MM-DD/ carries the
full Daily Pulse (when the day has one) above the board. /daily/YYYY-MM-DD/,
where the Pulse used to live, is a short redirect stub pointing at it.

- ``render_pulse_block()`` builds the block between the CC-DAILY-PULSE markers
  (anchor ``#daily-pulse``, a "The Daily Pulse" tape label, every paragraph,
  then the related days and topic guides the old Pulse page showed). It carries
  its own small style block, so already published pages need no other change.
- ``insert_pulse_block()`` puts it at the top of a published edition page, or
  replaces it in place. Nothing else on the page is touched.
- ``extract_pulse()`` reads the Pulse back out of an edition page, or out of an
  old standalone /daily/ page (used by the one-time backfill).
- ``daily_redirect_stub()`` is the page written at /daily/YYYY-MM-DD/.
"""
from __future__ import annotations

import html
import re
from datetime import date


SITE = "https://www.christiancurator.com"
PULSE_ANCHOR = "daily-pulse"
PULSE_LABEL = "The Daily Pulse"
PULSE_START = "<!-- CC-DAILY-PULSE:START -->"
PULSE_END = "<!-- CC-DAILY-PULSE:END -->"
PULSE_RE = re.compile(re.escape(PULSE_START) + r".*?" + re.escape(PULSE_END), re.S)

# Where the block goes on a published edition page: first thing in the body.
_BODY_OPEN = "<div data-pagefind-body>"

# A link to another day's Pulse, written before the merge.
_OLD_PULSE_HREF_RE = re.compile(
    r'href="(?:https?://(?:www\.)?christiancurator\.com)?/daily/(\d{4}-\d{2}-\d{2})/?"')

_STYLE = (
    "<style>"
    ".cc-edition-pulse{margin:1.75rem 0 2.5rem;padding-bottom:1.5rem;border-bottom:1px solid #e3d6b8;}"
    ".cc-edition-pulse-head{display:flex;align-items:center;justify-content:space-between;gap:12px;"
    "margin-bottom:0.5rem;}"
    ".cc-edition-pulse-date{font-size:14px;color:#5c574d;}"
    ".cc-edition-pulse-body p{font-family:'Lora',Georgia,serif;font-size:18px;line-height:1.7;"
    "color:#141414;margin:0 0 1.1rem;}"
    ".cc-edition-pulse-body a,.cc-edition-pulse-more a{color:#2C4A2E;text-decoration:underline;"
    "text-decoration-thickness:1px;text-underline-offset:3px;}"
    ".cc-edition-pulse-more{font-size:14.5px;line-height:1.6;color:#5c574d;margin-top:0.75rem;}"
    ".cc-edition-pulse-more strong{color:#141414;font-weight:600;}"
    ".cc-edition-pulse-more ul{list-style:none;margin:0.25rem 0 0;padding:0;}"
    ".cc-edition-pulse-more li{margin:0 0 0.35rem;}"
    "</style>"
)


def edition_href(day_iso: str, absolute: bool = False) -> str:
    """The day's edition page, at its Daily Pulse."""
    return f"{SITE if absolute else ''}/archive/{day_iso}/#{PULSE_ANCHOR}"


def retarget_pulse_links(fragment: str) -> str:
    """Point links at another day's old /daily/ page to that day's edition."""
    return _OLD_PULSE_HREF_RE.sub(lambda m: f'href="{edition_href(m.group(1), absolute=True)}"', fragment)


def _display(day_iso: str) -> str:
    try:
        return date.fromisoformat(day_iso).strftime("%B %-d, %Y")
    except ValueError:
        return day_iso


_TAG_RE = re.compile(r"<[^>]+>")

# ── Dashes in Pulse copy ────────────────────────────────────────────────────
# House rule: our own words carry no em or en dashes. A writer's quoted words
# are never edited, so a dash inside quotation marks stays exactly as written.
# Outside quotes each dash becomes the punctuation the sentence calls for:
#   a pair around an aside      parentheses, or two commas for a short aside
#   before a new full clause    a period (the next word is capitalised)
#   before a list or an answer  a colon
#   before a trailing phrase    a comma
_EM, _EN = "\u2014", "\u2013"
_DASH_ENTITIES = {"&mdash;": _EM, "&#8212;": _EM, "&#x2014;": _EM,
                  "&ndash;": _EN, "&#8211;": _EN, "&#x2013;": _EN}
_DASH_ENTITY_RE = re.compile("|".join(re.escape(k) for k in _DASH_ENTITIES), re.I)
_HAS_DASH_RE = re.compile(f"[{_EM}{_EN}]|" + _DASH_ENTITY_RE.pattern, re.I)
# Quoted spans: curly double, straight double, curly single, and a straight
# single quote that opens a word and closes after one (never an apostrophe).
_QUOTE_RE = re.compile(
    r"(?:“|&ldquo;|&#8220;).*?(?:”|&rdquo;|&#8221;)"
    r"|(?:\"|&quot;|&#34;).*?(?:\"|&quot;|&#34;)"
    r"|(?:‘|&lsquo;).*?(?:’|&rsquo;)(?!\w)"
    r"|(?<![\w\ue001\ue003\ue005])'(?=\w)(?:[^']|(?<=\w)'(?=\w))*?'(?!\w)",
    re.S)
# Private-use brackets around the index of a hidden tag or quoted span. A
# quoted span that ends its sentence ("... the end.") closes with U+E005.
_HIDDEN_RE = re.compile("[\ue000\ue002](\\d+)[\ue001\ue003\ue005]")
_SENTENCE_SPLIT_RE = re.compile("((?<=[.?!])(?<!\\b[A-Z]\\.)\\s+|(?<=\ue005)\\s+(?=[A-Z\ue000\ue002]))")
_DASH_RE = re.compile(f"\\s*{_EM}\\s*")
_LEAD_RE = re.compile("^((?:[\ue000\ue002]\\d+[\ue001\ue003\ue005]|[*_(\\[])*)([a-z])")

# A trailing phrase that leans on the clause before it: a comma is enough.
_COMMA_OPENERS = frozenset("""and but or nor not which who whose whom where when while though although
    because since if unless whether especially even particularly including despite with without as like
    rather only just almost also again plus so yet until before after than however often sometimes still
    exactly precisely
    for by at over under through between about against across among toward towards into""".split())
# Prepositions that can open either a trailing phrase or a list of them.
_LIST_OPENERS = frozenset("on in to from of for by at over under through between about against with without".split())
# A new subject and verb: a comma here would be a splice, so the sentence ends.
_CLAUSE_OPENERS = frozenset("""it it's that's they they're they've he he's she she's we we're we've i i'm i've
    you you're there there's here here's this these those nobody nothing neither none everyone everything
    someone both each earlier meanwhile today yesterday all""".split())
_OUTLETS = ("Christianity Today", "World Magazine", "WORLD", "The Gospel Coalition", "TGC", "Mere Orthodoxy",
            "First Things", "Relevant", "Desiring God", "The Aquila Report", "Aquila", "Tim Challies",
            "Challies", "Crossway", "Ligonier", "9Marks", "Religion News Service", "RNS", "Baptist Press",
            "The Christian Post", "Christian Post", "Carey Nieuwhof", "BBC", "CT")
_VERBS = frozenset("""is are was were isn't aren't wasn't weren't has have had hasn't haven't does doesn't do
    don't did didn't can can't could couldn't will won't would wouldn't should shouldn't must may might
    keeps gets runs says argues asks draws makes puts takes goes comes means needs wants shows calls
    saves costs turns reads lands sits stays matters becomes remains requires ran tells told reported
    published covered noted circles deserves surfaced believed""".split())
_ASIDE_COMMA_OPENERS = frozenset("and or not nor but really again still even especially".split())
_SUBORDINATORS = frozenset("if when because while although since unless once".split())
_MONTHS = frozenset("january february march april may june july august september october november december".split())
_QUESTION_OPENERS = frozenset("if where when who what how why".split())
_AUXILIARIES = frozenset("do does did is are was were can could will would should must".split())


def _first_word(text: str) -> str:
    m = re.match(r"[\w'’-]+", _HIDDEN_RE.sub("", text).lstrip("*_([ "))
    return m.group(0) if m else ""


def _capitalise(text: str) -> str:
    return _LEAD_RE.sub(lambda m: m.group(1) + m.group(2).upper(), text, count=1)


def _is_clause(text: str, within: int = 6) -> bool:
    words = [w.lower().strip(",;:.") for w in _HIDDEN_RE.sub("", text).split()[:within]]
    for i, w in enumerate(words):
        if i and w in ("that", "who", "which", "whose"):  # a verb after this belongs to a relative clause
            return False
        if w in _VERBS or re.search(r"\w'(s|re|ve|ll|d)$", w) and w.rsplit("'", 1)[0] in _CLAUSE_OPENERS:
            return True
    return False


def _single_dash(head: str, tail: str) -> tuple[str, str]:
    """(replacement kind, joined text) for one dash between ``head`` and ``tail``."""
    head, tail = head.rstrip(), tail.lstrip()
    if not _HIDDEN_RE.sub("", head).strip():
        return "dropped", head + tail
    if not _HIDDEN_RE.sub("", tail).strip(" .?!"):
        return "dropped", head + tail
    last = head[-1]
    if last in ".?!":
        return "period", f"{head} {_capitalise(tail)}"
    if last in ",;:":
        return {",": "comma", ";": "semicolon", ":": "colon"}[last], f"{head} {tail}"
    word = _first_word(tail)
    low = word.lower()
    commas = tail.count(",")
    rest = _HIDDEN_RE.sub("", tail).split()
    second = rest[1].lower().strip(",") if len(rest) > 1 else ""
    has_colon = ": " in head or ": " in tail or bool(re.search(r"\d:\d+$", head))

    def period():
        return "period", f"{head}. {_capitalise(tail)}"

    def colon():
        if has_colon:  # one colon to a sentence
            if _is_clause(tail):
                return period()
            m = re.fullmatch(r"(.*?)([.?!]?)\s*", tail, re.S)
            if commas >= 2 and len(m.group(1).split()) <= 6:  # a short closing list
                return "parentheses", f"{head} ({m.group(1)}){m.group(2)}"
            return "comma", f"{head}, {tail}"
        return "colon", f"{head}: {tail}"

    def comma():
        return "comma", f"{head}, {tail}"

    if low in _QUESTION_OPENERS and low not in ("what", "how", "why") and (
            tail.rstrip().endswith("?") or second in _AUXILIARIES or (low == "if" and ", wh" in tail)):
        return colon()  # the question itself: "the harder follow-up: if pastors ..."
    if (low == "on" and second in _MONTHS) or re.match(r"(?:a|one|two|last|\w+) (?:week|month|day|year)s? ago\b", tail):
        return period()  # a look back at an earlier day opens a new sentence
    if low in _LIST_OPENERS:
        if re.search(r"\bwe(?:'re|'ve)?\b", tail) and _is_clause(tail, within=10):
            return period()  # "on March 30 we were watching ..."
        # "what it owes: to God, to the suffering, to the truth"
        if commas >= 2 and len(re.findall(rf"\b{low}\b", tail, re.I)) >= 2:
            return colon()
        return comma()
    if low in _CLAUSE_OPENERS:
        if low in ("this", "these", "those", "both", "each", "neither", "all") and not _is_clause(tail):
            return comma() if low == "all" else colon()
        return period()
    if low == "whose" and tail[len(word):len(word) + 1] == ",":
        return colon()  # "a question about authority: whose, and grounded in what"
    if low in _COMMA_OPENERS:
        return comma()
    if low == "that":
        return period() if second in _VERBS or (has_colon and _is_clause(tail)) else colon()
    if low in ("what", "how", "why"):
        return colon()
    if re.search(r"(?:ing|ed)$", word) and len(low) > 4 and "-" not in word and not _is_clause(tail, within=3):
        return comma()  # "reviewing a new book and warning that ..."
    if any(tail.startswith(o + " ") or tail.startswith(o + "'") for o in _OUTLETS) and _is_clause(tail):
        return period()
    return colon()


def _pair(head: str, aside: str, tail: str) -> tuple[str, str]:
    """Two dashes around an aside: parentheses, or commas when it is short."""
    head, aside, tail = head.rstrip(), aside.strip(), tail.lstrip()
    words = aside.split()
    short = "," not in aside and (len(words) == 1 or (
        _first_word(aside).lower() in _ASIDE_COMMA_OPENERS and len(words) <= 5))
    if short and head[-1:] not in ",;:" and _first_word(tail).lower() not in ("and", "or", "but"):
        return "commas", f"{head}, {aside}, {tail}"
    if short and head[-1:] not in ",;:" and _first_word(aside).lower() in _ASIDE_COMMA_OPENERS:
        return "commas", f"{head}, {aside}, {tail}"
    # "If grace is real (not managed, but received), it changes ..."
    opener = _first_word(re.split(r": ", head)[-1]).lower()
    after = _first_word(tail).lower()
    if opener in _SUBORDINATORS and after not in _VERBS and after not in ("and", "or", "but"):
        return "parentheses", f"{head} ({aside}), {tail}"
    if after == "another":
        return "parentheses", f"{head} ({aside}): {tail}"
    if after in ("which", "who", "where") or (after.endswith("ing") and len(after) > 5):
        return "parentheses", f"{head} ({aside}), {tail}"  # "(...), arguing that ..."
    return "parentheses", f"{head} ({aside}) {tail}"


def _undash_sentence(sentence: str, counts: dict | None) -> str:
    def note(kind):
        if counts is not None:
            counts[kind] = counts.get(kind, 0) + 1

    parts = _DASH_RE.split(sentence)
    while len(parts) > 1:
        paired = len(parts) >= 3 and len(parts[1].split()) <= 22 \
            and _HIDDEN_RE.sub("", parts[0]).strip() and _HIDDEN_RE.sub("", parts[2]).strip(" .?!")
        if paired:
            kind, joined = _pair(parts[0], parts[1], parts[2])
            parts[:3] = [joined]
        else:
            # The last dash in the sentence: everything after it is the tail.
            kind, joined = _single_dash(parts[0], parts[1])
            parts[:2] = [joined]
        note(kind)
    return parts[0]


def pulse_without_dashes(paragraph_html: str, counts: dict | None = None) -> str:
    """Pulse copy with no em or en dash outside quotation marks.

    Quoted words are left exactly as written, dash included. Tags are set
    aside first, so a link's address is never touched. Running it twice
    changes nothing more. ``counts`` (optional) tallies each replacement by
    kind: comma, commas, parentheses, period, colon, hyphen, dropped.
    """
    if not _HAS_DASH_RE.search(paragraph_html):
        return paragraph_html
    hidden: list[str] = []

    def hide_tag(m):
        hidden.append(m.group(0))
        return f"\ue000{len(hidden) - 1}\ue001"

    def hide_quote(m):
        hidden.append(m.group(0))
        inner = re.sub(r"(?:[\"'”’]|&\w+;|&#\d+;)$", "", m.group(0))
        return f"\ue002{len(hidden) - 1}" + ("\ue005" if inner[-1:] in ".?!" else "\ue003")

    text = _QUOTE_RE.sub(hide_quote, _TAG_RE.sub(hide_tag, paragraph_html))
    text = _DASH_ENTITY_RE.sub(lambda m: _DASH_ENTITIES[m.group(0).lower()], text)

    def hyphen(m):
        if counts is not None:
            counts["hyphen"] = counts.get("hyphen", 0) + 1
        return m.group(1) + "-" + m.group(2)

    text = re.sub(f"(\\d)\\s*{_EN}\\s*(\\d)", hyphen, text)       # ranges: Acts 1-14
    text = re.sub(f"\\s+{_EN}\\s+", f" {_EM} ", text)             # a spaced en dash is a clause break
    text = re.sub(f"(\\S){_EN}(\\S)", hyphen, text)
    text = text.replace(_EN, _EM)
    if _EM in text:
        pieces = _SENTENCE_SPLIT_RE.split(text)
        text = "".join(p if i % 2 else _undash_sentence(p, counts) for i, p in enumerate(pieces))
        text = re.sub(r"[ \t]{2,}", " ", text)

    def show(m):
        return hidden[int(m.group(1))]

    while _HIDDEN_RE.search(text):  # a quoted span may hold a hidden tag
        text = _HIDDEN_RE.sub(show, text)
    return text


# ── The day's short topic and description (edition page <title> and meta) ───
_SMALL_WORDS = frozenset("a an the and or but nor of to in on for with at by from as vs vs. than".split())
_FILLERS = frozenset("actually really exactly even still just quietly simply truly".split())
_IMPERSONAL = frozenset("means mean takes take looks costs cost would is was might may could seems".split())
# A question made only of these says nothing on its own ("what it means").
_EMPTY_WORDS = frozenset("""what whether who how why where it it's that this these those they them we us you
    is are was were does do did has have had means mean changes the a an to of for and or not be its their
    actually thing things something anything right like look looks what's at stake""".split())
# A clause may be cut cleanly just before one of these.
_CUT_BEFORE = ("when", "that", "who", "which", "rather", "after", "before", "about", "beyond", "without",
               "if", "while", "because", "in", "from", "to")
# A phrase must not end on one of these.
_BAD_LAST = frozenset("""what where who when whether that which its their the a an and or but of in with at by
    from as than how why it's they we it something left""".split())
_CLAUSE_VERBS = frozenset("""forms knows meets requires hold holds believes protects trusts feels sees wants
    become becomes belong belongs form shape shapes owe owes exist exists know believe""".split())
_LABEL_STOP = frozenset("""the and church christian christianity faith biblical life future movement gospel
    social toxic churches role""".split())
_VAGUE = frozenset("they they're they've them their it its it's".split())
_POINTERS = frozenset("that this these those".split())
_PERSONS = frozenset("he she his her him".split())
_NEEDS_OBJECT = frozenset("""has have had is are was were wants knows believes trusts sees gets makes takes
    keeps needs means requires becomes remains can still""".split())
_GENERIC_OPENER_RE = re.compile(
    r"(?:Today|This week|The church|Evangelical writers|The conversation|(?:Two|Three|Four|Five|Several|Some|Many)(?: evangelical)? writers"
    r"|It's|It is|There)\b", re.I)
_QUESTION_RE = re.compile(r"\b(what|whether|who|how|why|where)\b", re.I)
_CLAUSE_END_RE = re.compile(r"[,;:?.!(]| and (?:what|whether|who|how|why|where)\b| or whether\b")
# "wrestling with doubt, ..." / "a hard question about visibility, ..." / "one word: acedia."
_SUBJECT_RE = re.compile(
    r"\b(?:is|are|talking|thinking|arguing|asking|reckoning|wrestling|grappling|sitting|question)"
    r"(?: \w+){0,2}? (?:about|with|on) ((?:[a-z][\w'-]*)(?: [a-z][\w'-]*)?)(?=[,:.])"
    r"|\b(?:word|theme|subject): ([a-z][\w'-]*)(?=[,.])")
_SENTENCE_END_RE = re.compile(r"(?<=[.?!])(?<!\b[A-Z]\.)[\"'”’]?\s+(?=[A-Z\"'“‘])")


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", fragment or ""))).strip()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END_RE.split(text) if s.strip()]


def _title_case(words: list[str]) -> str:
    out = []
    for i, w in enumerate(words):
        w = w.strip(",;:!?") if re.fullmatch(r"[A-Z]\.", w) else w.strip(",;:.!?")
        if i and w.lower() in _SMALL_WORDS and i != len(words) - 1:
            out.append(w.lower())
        elif w[:1].islower():
            out.append("-".join(part[:1].upper() + part[1:] for part in w.split("-")))
        else:
            out.append(w)  # God, Gen Z, AI keep their capitals
    return " ".join(out)


def _says_something(words: list[str]) -> bool:
    lows = [w.lower().replace("’", "'").strip(",;:.") for w in words]
    if lows[-1] in _BAD_LAST or (lows[-1] == "to" and len(lows) < 4):
        return False
    if lows[:2] == ["how", "many"] or _POINTERS & set(lows[1:3]) or _PERSONS & set(lows):
        return False  # "whether that means ...": that what?
    for i, w in enumerate(lows[1:], 1):
        if w in _VAGUE and not (w == "it" and i + 1 < len(lows) and lows[i + 1] in _IMPERSONAL):
            return False  # "whether they are willing": who?
    if lows[0] == "whether" and (lows[-1] in _NEEDS_OBJECT
                                 or not any(w in _VERBS | _CLAUSE_VERBS for w in lows[2:])):
        return False  # "whether its habits": a subject with nothing said about it
    return any(w not in _EMPTY_WORDS and w != "church" for w in lows[1:])


def _question_clauses(sentence: str) -> list[tuple[list[str], bool]]:
    """Each question the sentence poses, as (words, whole): fillers dropped, "it" named.

    ``whole`` is False when the clause runs on into a list ("worship,
    forgiveness, and formation"), so its words stop mid-thought.
    """
    sentence = re.sub(r",\s*(?:%s),\s*" % "|".join(_FILLERS | {"exactly", "again"}), " ", sentence)
    out = []
    seen_one = False
    for m in _QUESTION_RE.finditer(sentence):
        before = sentence[:m.start()]
        if m.start() == 0 or re.search(r"\bnot (?:just |only |over |about )*$", before):
            continue
        last = before.split()[-1].lower() if before.split() else ""
        if seen_one and (m.group(1).lower() == "how"
                         or not (before.rstrip().endswith((",", ":")) or last in ("and", "asking"))):
            continue  # a question nested inside another clause ("believes what it preaches")
        first_one = not seen_one
        seen_one = True
        rest = sentence[m.start():]
        end = _CLAUSE_END_RE.search(rest)
        whole = True
        if end and end.group(0) == ",":
            after = rest[end.end():].split()
            # "..., forgiveness, and formation": the comma sits inside a list of nouns
            if after and rest[:end.start()].split()[-1].lower() not in _SMALL_WORDS \
                    and after[0].lower().strip(",") not in _COMMA_OPENERS | _LIST_OPENERS | _CLAUSE_OPENERS \
                    and not _QUESTION_RE.match(after[0]) and re.match(r"\s*[\w'’-]+(?: [\w'’-]+)?, (?:and|or) ", rest[end.end():]):
                whole = False
        words = [w for w in (rest[:end.start()] if end else rest).split() if w.lower() not in _FILLERS]
        if [w.lower() for w in words[:4]] == ["what", "does", "it", "mean"]:
            words[:4] = ["what", "it", "means"]  # the question as a title: "What It Means to ..."
        # "what it owes" in a sentence about the church: say who "it" is.
        if re.search(r"\bthe church\b", before, re.I) and len(words) > 2 \
                and (first_one or words[0].lower() == "whether"):
            at = 2 if words[1].lower() in ("does", "did", "can", "should", "must", "will") else 1
            low = words[at].lower().replace("’", "'")
            if low == "it's":
                words[at:at + 1] = ["the", "Church", "is"]
            elif low == "its":
                words[at:at + 1] = ["the", "Church's"]
            elif low == "it" and len(words) > at + 1 and words[at + 1].lower() not in _IMPERSONAL:
                words[at:at + 1] = ["the", "Church"]
        if len(words) >= 3:
            out.append((words, whole))
    return out


def _question_clause(sentence: str) -> list[str]:
    """The words of the first question the sentence poses. [] when it poses none."""
    found = _question_clauses(sentence)
    return found[0][0] if found else []


def _label_evidence(label: str, text: str) -> tuple[int, str]:
    """(mentions in the Pulse, the label or the part of it that earned them)."""
    def hits(phrase):
        stems = [w[:6].lower() for w in re.findall(r"[A-Za-z']+", phrase)
                 if len(w) > 3 and w.lower() not in _LABEL_STOP]
        return min(len(re.findall(rf"\b{re.escape(stem)}", text, re.I)) for stem in stems) if stems else 0

    whole = re.sub(r"\s*&\s*", " and ", label).strip()
    best = (hits(whole), whole)
    if best[0] >= 2:
        return best
    for part in re.split(r"\s*(?:&|,| and | vs\.? )\s*", label):
        n = hits(part)
        if n > best[0]:
            best = (n, re.sub(r"^the\s+", "", part.strip(), flags=re.I))
    return best


def _opening_clause(first: str, max_words: int, max_chars: int) -> str:
    """The Pulse's opening clause when it names the day's subject by itself.

    "America turns 250 this week, and ..." gives "America Turns 250 This Week";
    "The pro-life movement is having a reckoning" gives "The Pro-Life Movement".
    "" when the opener is the Pulse's stock lead-in (Today the church ...).
    """
    if _GENERIC_OPENER_RE.match(first):
        return ""
    clause = re.split(r"[,;:(]", first, 1)[0].strip().rstrip(".?!")
    words = clause.split()
    if clause != first.rstrip(".?!") and 3 <= len(words) <= max_words and len(clause) <= max_chars \
            and words[-1].lower() not in _BAD_LAST | _SMALL_WORDS and any(w.lower() in _VERBS or w.lower().endswith(("n't", "s")) for w in words[1:]):
        return _title_case(words)
    m = re.match(r"((?:[A-Z][\w.'’-]*|The|A)(?: [\w.'’-]+){1,4}?) (?:is|are|has|have|was|were) ", first)
    if m and len(m.group(1)) <= max_chars:
        return _title_case(m.group(1).split())
    return ""


def pulse_topic(paragraphs_html: list[str] | None, matched_topics: list[dict] | None = None,
                related_days: list[dict] | None = None, max_words: int = 6, max_chars: int = 38) -> str:
    """Two to six words naming what the day's Pulse is about. No AI call.

    Works from the Pulse's own words and the labels already on the page:
    1. a question the Pulse opens with, when it fits whole ("What Gratitude Is");
       a whole question may run a few characters past ``max_chars``;
    2. that question cut at a natural break ("What Faithfulness Looks Like"),
       or "what it means to live honestly with time" as "To Live Honestly with Time";
    3. an opening clause that names the subject itself ("America Turns 250 This Week");
    4. the subject the opening names ("wrestling with doubt") joined to the
       page's theme or topic guide the Pulse mentions most, or as "On Doubt";
    5. the themes and topic guides alone ("Prayer and Discipleship").
    A phrase is never cut mid-thought and never one bare word. "" when nothing
    clean is left; the page title then carries the date alone.
    """
    if isinstance(paragraphs_html, str):
        paragraphs_html = [paragraphs_html]
    paragraphs = [_plain(p) for p in (paragraphs_html or []) if p and p.strip()]
    if not paragraphs:
        return ""
    text = " ".join(paragraphs)
    first = (_sentences(paragraphs[0]) or [""])[0]

    def fits(ws, slack=0):
        return 3 <= len(ws) <= max_words and len(" ".join(ws)) <= max_chars + slack and _says_something(ws)

    clauses = _question_clauses(first)
    for words, whole in clauses:
        if whole and fits(words, slack=6):
            return _title_case(words)
        for i in range(min(len(words), max_words + 1) - 1, 2, -1):
            if words[i].lower() == "to" and not (words[i - 2].lower() in ("the", "a") and i >= 4
                                                 and words[i - 3].lower() in ("has", "have")):
                continue  # "has the courage to ..." may stop at courage; "requires a person to" may not
            if words[i].lower() in _CUT_BEFORE and fits(words[:i]) and words[i - 1].lower() not in _SMALL_WORDS:
                return _title_case(words[:i])
        if [w.lower() for w in words[:4]] == ["what", "it", "means", "to"] and whole and fits(words[3:], slack=6):
            return _title_case(words[3:])

    opening = _opening_clause(first, max_words, max_chars)
    if opening:
        return opening

    labels: list[str] = []
    for d in related_days or []:
        for theme in d.get("shared_themes") or []:
            labels += [t.strip() for t in theme.split(",") if t.strip()]
    labels += [html.unescape(t.get("label") or "") for t in (matched_topics or [])]
    scored, seen = [], set()
    for order, label in enumerate(labels):
        n, part = _label_evidence(label, text)
        if n >= 2 and part.lower() not in seen:
            seen.add(part.lower())
            scored.append((-n, order, part))
    picks = [part for _, _, part in sorted(scored)]

    def join(a, b):
        phrase = f"{a} and {b}".split()
        ok = " and " not in f" {a} " and " and " not in f" {b} " and a.lower() not in b.lower() \
            and b.lower() not in a.lower() and len(phrase) <= max_words and len(" ".join(phrase)) <= max_chars
        return _title_case(phrase) if ok else ""

    subject = _SUBJECT_RE.search(first)
    subject = (subject.group(1) or subject.group(2)) if subject else ""
    if subject and subject.split()[0] in _EMPTY_WORDS | _SMALL_WORDS | {"one", "two", "whether", "single"}:
        subject = ""
    # The subject the Pulse names, then the labels it mentions most, then the
    # page's own lead theme or topic guide as the page words it.
    spelled = [re.sub(r"\s*&\s*", " and ", label).strip() for label in labels]
    if subject and len(subject.split()) == 1 and len(subject) + 3 <= max_chars:
        for other in picks:
            joined = join(subject, other)
            if joined:
                return joined
        return "On " + _title_case([subject])  # the site's own idiom for a one-word subject: "On Doubt"
    single = ""
    for lead in ([subject] if subject else []) + picks + spelled:
        if not lead or len(lead.split()) > max_words or len(lead) > max_chars:
            continue
        if len(lead.split()) >= 2:
            return _title_case(lead.split())
        for other in picks:  # one word alone is thin: pair it with a label the Pulse dwells on
            joined = join(lead, other) if other and other != lead else ""
            if joined:
                return joined
        single = single or lead
    if single:
        return "On " + _title_case([single])
    return ""


def clip_text(text: str, limit: int = 155) -> str:
    """``text`` within ``limit`` characters, cut at a word boundary with "..." only when cut."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    words = text[:limit - 3].rsplit(" ", 1)[0].split()
    while len(words) > 3 and words[-1].lower().strip(",;:") in _SMALL_WORDS | {"has", "is", "are", "that", "its"}:
        words.pop()  # never "... convictions of..."
    return " ".join(words).rstrip(",;:.!?-( ") + "..."


def pulse_description(paragraphs_html: list[str] | None, limit: int = 155) -> str:
    """The Pulse's first complete sentence as plain text, for the meta description."""
    if isinstance(paragraphs_html, str):
        paragraphs_html = [paragraphs_html]
    for p in paragraphs_html or []:
        sentences = _sentences(_plain(pulse_without_dashes(p)))
        if sentences:
            first = sentences[0]
            if len(first) < 60 and len(sentences) > 1:  # a short opener needs its next sentence
                first = f"{first} {sentences[1]}"
            first = first.replace(_EM, ", ").replace(_EN, "-").replace(" ,", ",")
            return clip_text(first, limit)
    return ""


def render_pulse_block(paragraphs_html: list[str] | None, day_iso: str = "",
                       related_days: list[dict] | None = None,
                       matched_topics: list[dict] | None = None) -> str:
    """The full Pulse for the top of an edition page. "" when there is no Pulse."""
    if isinstance(paragraphs_html, str):  # never loop over a string: that prints letters
        paragraphs_html = [paragraphs_html]
    paragraphs = [p.strip() for p in (paragraphs_html or []) if p and p.strip()]
    if not paragraphs:
        return ""
    lines = [
        PULSE_START,
        f'<section class="cc-edition-pulse" id="{PULSE_ANCHOR}" aria-labelledby="h-{PULSE_ANCHOR}">',
        _STYLE,
        '<div class="cc-edition-pulse-head">',
        f'<h2 id="h-{PULSE_ANCHOR}" class="cc-tape">{PULSE_LABEL}</h2>',
    ]
    if day_iso:
        lines.append(f'<div class="cc-edition-pulse-date">{_display(day_iso)}</div>')
    lines.append("</div>")
    lines.append('<div class="cc-edition-pulse-body">')
    lines += [f"<p>{pulse_without_dashes(retarget_pulse_links(p))}</p>" for p in paragraphs]
    lines.append("</div>")

    related = [d for d in (related_days or []) if d.get("slug")]
    if related:
        lines.append('<div class="cc-edition-pulse-more cc-edition-pulse-related">')
        lines.append("<strong>Continue the conversation</strong>")
        lines.append("<ul>")
        for d in related:
            themes = ", ".join(t for t in (d.get("shared_themes") or []) if t)
            label = html.escape(d.get("date") or _display(d["slug"]))
            tail = f": {html.escape(themes)}" if themes else ""
            lines.append(f'<li><a href="{edition_href(d["slug"])}">{label}</a>{tail}</li>')
        lines.append("</ul>")
        lines.append("</div>")

    topics = [t for t in (matched_topics or []) if t.get("slug")]
    if topics:
        links = " &middot; ".join(
            f'<a href="/topics/{html.escape(t["slug"], quote=True)}/">'
            f'{html.escape(html.unescape(t.get("label") or t["slug"]))}</a>'
            for t in topics)
        lines.append(f'<p class="cc-edition-pulse-more cc-edition-pulse-topics">'
                     f"<strong>Go deeper</strong> {links}</p>")

    lines.append("</section>")
    lines.append(PULSE_END)
    return "\n".join(lines)


def page_has_pulse(page_html: str) -> bool:
    return PULSE_START in page_html


def insert_pulse_block(page_html: str, block: str) -> str:
    """Put ``block`` at the top of an edition page, or refresh it in place.

    Returns the page unchanged when it has nowhere to put the block.
    """
    if not block:
        return page_html
    if PULSE_START in page_html:
        return PULSE_RE.sub(lambda m: block, page_html, count=1)
    if _BODY_OPEN not in page_html:
        return page_html
    return page_html.replace(_BODY_OPEN, f"{_BODY_OPEN}\n\n    {block}\n", 1)


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\)]+)\)")


def _paragraphs(body: str) -> list[str]:
    return [p.strip() for p in re.findall(r"<p>(.*?)</p>", body, re.S) if p.strip()]


def extract_pulse(page_html: str) -> dict | None:
    """Read the Pulse from an edition page or an old standalone /daily/ page.

    Returns ``{"paragraphs_html", "related_days", "matched_topics"}`` or None.
    """
    m = PULSE_RE.search(page_html)
    if m:
        body = re.search(r'<div class="cc-edition-pulse-body">(.*?)</div>', m.group(0), re.S)
        paragraphs = _paragraphs(body.group(1)) if body else []
        return {"paragraphs_html": paragraphs, "related_days": [], "matched_topics": []} if paragraphs else None

    body = re.search(r'<div class="cc-daily-body">(.*?)</div>', page_html, re.S)
    if not body:
        return None
    paragraphs = _paragraphs(body.group(1))
    raw = re.findall(r"<p>(.*?)</p>", body.group(1), re.S)
    if len(raw) > 20 and all(len(r) <= 1 for r in raw):
        # Three days were published one letter per paragraph (the Pulse came
        # back as a string). Two can be put back together; on the third only
        # one copy of each letter survived, so there is no Pulse to read.
        text = "".join(raw).strip()
        if " " not in text:
            return None
        paragraphs = [_MD_LINK_RE.sub(r'<a href="\2" target="_blank" rel="noopener">\1</a>', p.strip())
                      for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return None

    related = []
    for item in re.findall(r'<article class="cc-related-item">(.*?)</article>', page_html, re.S):
        slug = re.search(r"/daily/(\d{4}-\d{2}-\d{2})/", item)
        when = re.search(r'<div class="cc-related-date">(.*?)</div>', item, re.S)
        themes = re.search(r'<div class="cc-related-themes">(.*?)</div>', item, re.S)
        if not slug:
            continue
        related.append({
            "slug": slug.group(1),
            "date": html.unescape(when.group(1).strip()) if when else "",
            "shared_themes": [html.unescape(t.strip()) for t in themes.group(1).split("·") if t.strip()]
            if themes else [],
        })

    topics = []
    deeper = page_html.split(">Go Deeper</div>", 1)
    if len(deeper) == 2:
        for slug, label in re.findall(r'<a href="/topics/([a-z0-9-]+)/"[^>]*>\s*(.*?)\s*<span', deeper[1], re.S):
            topics.append({"slug": slug, "label": html.unescape(label.strip())})

    return {"paragraphs_html": paragraphs, "related_days": related, "matched_topics": topics}


STUB_MARK = 'data-cc-daily-redirect'


def daily_redirect_stub(day_iso: str, pulse: bool = True) -> str:
    """The page at /daily/YYYY-MM-DD/: it sends the reader to the day's edition.

    ``pulse=False`` is for a day whose edition page is board only (2026-11-29):
    the stub then lands on the top of the page, not on a missing anchor.
    """
    target = f"/archive/{day_iso}/"
    landing = f"{target}#{PULSE_ANCHOR}" if pulse else target
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" {STUB_MARK}>\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        f"  <title>Daily Pulse, {_display(day_iso)} | Christian Curator</title>\n"
        '  <meta name="robots" content="noindex, follow" />\n'
        f'  <link rel="canonical" href="{SITE}{target}" />\n'
        f'  <meta http-equiv="refresh" content="0; url={landing}" />\n'
        "</head>\n"
        '<body style="font-family:Georgia,serif;background:#FAF2DF;color:#141414;'
        'max-width:560px;margin:4rem auto;padding:0 20px;line-height:1.6;">\n'
        + (f"  <p>This edition has moved. The Daily Pulse for {_display(day_iso)} is now part of that day&rsquo;s "
           f'edition: <a href="{landing}" style="color:#2C4A2E;">read it here</a>.</p>\n' if pulse else
           f"  <p>This page has moved. The edition for {_display(day_iso)} is here: "
           f'<a href="{landing}" style="color:#2C4A2E;">read it here</a>.</p>\n')
        +
        "</body>\n"
        "</html>\n"
    )


def daily_index_stub() -> str:
    """The page at /daily/: the old Pulse section now lives under Past editions."""
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" {STUB_MARK}>\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        "  <title>Past editions | Christian Curator</title>\n"
        '  <meta name="robots" content="noindex, follow" />\n'
        f'  <link rel="canonical" href="{SITE}/archive/" />\n'
        '  <meta http-equiv="refresh" content="0; url=/archive/" />\n'
        "</head>\n"
        '<body style="font-family:Georgia,serif;background:#FAF2DF;color:#141414;'
        'max-width:560px;margin:4rem auto;padding:0 20px;line-height:1.6;">\n'
        "  <p>The Daily Pulse has moved. Each day&rsquo;s Pulse is now part of that day&rsquo;s edition: "
        '<a href="/archive/" style="color:#2C4A2E;">see Past editions</a>.</p>\n'
        "</body>\n"
        "</html>\n"
    )


def is_daily_stub(page_html: str) -> bool:
    return STUB_MARK in page_html
