#!/usr/bin/env python3
"""Regenerate curator/data/common_words.txt.gz, the title rewriter's shipped
common-English word list (see curator/common_vocab.py).

The list is built on a Mac or Linux machine and committed. The daily runner
only reads the committed file and never needs a system dictionary.

Inputs:
  1. A system word list (default /usr/share/dict/words: Webster's Second,
     public domain). Only entries written in lowercase are taken, so its
     proper names stay out. A file of given names beside it
     (/usr/share/dict/propernames) is subtracted when present.
  2. The repo's own prose (topic pages, voice pages and bios, archive pages
     and Pulses, the about page), with scripts, styles, tags, links, domains,
     emails and handles removed. It does two jobs:
       - adds everyday words the dictionary lacks (podcast, online), when
         they are written in lowercase at least REPO_MIN_LOWER times and
         capitalized at most REPO_MAX_CAP_RATIO times as often
       - removes dictionary words this site nearly always writes with a
         capital (Piper, Moody, Bethel, Trump, Pew): more than
         NAME_CAP_RATIO capitalized uses per lowercase use, and at least
         NAME_MIN_CAPS of them
     Those words, and the given names, are written with a leading "!" so the
     lookup also refuses their plurals (Challies, Jenkins, Vines).
  3. NAME_WORDS in curator/common_vocab.py are never written.

Inflected forms (felonies, applies, misplaced) are not stored: the lookup in
curator/common_vocab.py reduces a word to its dictionary form.

No network, no API. The output is sorted and gzipped with a fixed timestamp,
so a rerun on the same tree and dictionary writes the same bytes.

  python3 scripts/build_common_vocab.py            # dry run: counts
  python3 scripts/build_common_vocab.py --write    # write the file
  python3 scripts/build_common_vocab.py --dict PATH --names PATH

Rerun it when the rejection log shows ordinary words flagged as unknown
entities, then run tests/test_title_rewrite_health.py (its true positive
table must still pass). The archive grows every day, so a rerun can add or
remove a few words.
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator.common_vocab import NAME_WORDS, WORDS_PATH  # noqa: E402

DICT_PATH = Path("/usr/share/dict/words")
NAMES_PATH = Path("/usr/share/dict/propernames")

MIN_LEN = 3
MAX_LEN = 16
REPO_MIN_LOWER = 5
REPO_MAX_CAP_RATIO = 1
NAME_MIN_CAPS = 8
NAME_CAP_RATIO = 12

HTML_GLOBS = (
    "docs/topics/*/index.html",
    "docs/voices/*/index.html",
    "docs/archive/*/index.html",
    "docs/about/index.html",
)
JSON_PROSE = ("docs/voices_data.json", "output/aeo_enrichment.json")
SKIP_KEYS = frozenset((
    "slug", "url", "canonical_url", "website", "bio_sources", "image", "twitter",
    "source_urls", "href", "link", "id", "fetched", "keywords", "topics",
))

_DROP_BLOCK_RE = re.compile(r"<(script|style|svg|nav|footer|head)\b.*?</\1>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(
    r"https?://\S+|www\.\S+|\S+@\S+|@\w+|\b[\w\-]+\.(?:com|org|net|edu|gov|co|io|tv|fm|us|uk)\b\S*",
    re.I)
_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_APOS = str.maketrans({"’": "'", "‘": "'"})


def visible_text(raw: str) -> str:
    text = _DROP_BLOCK_RE.sub(" ", raw)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text).translate(_APOS)
    return _URL_RE.sub(" ", text)


def _json_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k in SKIP_KEYS:      # slugs, links and keyword lists are not prose
                continue
            yield from _json_strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _json_strings(v)


def corpus(root: Path = ROOT):
    """Yield the visible text of each prose file the repo owns."""
    for pattern in HTML_GLOBS:
        for path in sorted(root.glob(pattern)):
            yield visible_text(path.read_text(encoding="utf-8", errors="ignore"))
    for pattern in JSON_PROSE:
        for path in sorted(root.glob(pattern)):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            yield visible_text(" . ".join(_json_strings(data)))


def repo_counts(texts) -> tuple[Counter, Counter]:
    """(lowercase uses, Capitalized uses) per word, possessives folded in."""
    lower, capital = Counter(), Counter()
    for text in texts:
        for w in _WORD_RE.findall(text):
            if "'" in w and not w.lower().endswith("'s"):
                continue          # contractions are in EXTRA_WORDS
            key = re.sub(r"'s$", "", w.lower())
            if w.islower():
                lower[key] += 1
            elif w[0].isupper() and w[1:].islower():
                capital[key] += 1
    return lower, capital


def read_dictionary(path: Path) -> set[str]:
    words = set()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        w = line.strip()
        if w.isalpha() and w.isascii() and w.islower():
            words.add(w)
    return words


def read_names(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {w.strip().lower() for w in path.read_text(encoding="utf-8", errors="ignore").splitlines()
            if w.strip()}


def build_words(dictionary: set[str], names: set[str], lower: Counter,
                capital: Counter) -> tuple[list[str], list[str]]:
    """(common words, site names). A site name is a word this site nearly
    always capitalizes; it is written with a leading "!" so the lookup never
    takes it, or a plural of it (Challies, Jenkins, Vines), for common."""
    def site_name(w: str) -> bool:
        return capital[w] >= NAME_MIN_CAPS and capital[w] > NAME_CAP_RATIO * (lower[w] + 1)

    blocked = {w for w in capital if site_name(w)} | names
    words = {w for w in dictionary}
    words |= {w for w, n in lower.items()
              if n >= REPO_MIN_LOWER and capital[w] <= REPO_MAX_CAP_RATIO * n}
    common = sorted(w for w in words
                    if MIN_LEN <= len(w) <= MAX_LEN and w not in blocked and w not in NAME_WORDS)
    return common, sorted(w for w in blocked if w.isalpha() and len(w) >= MIN_LEN)


def render(words: list[str], blocked: list[str]) -> bytes:
    lines = words + ["!" + w for w in blocked]
    return gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), compresslevel=9, mtime=0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write " + WORDS_PATH.name)
    ap.add_argument("--dict", type=Path, default=DICT_PATH, help="system word list")
    ap.add_argument("--names", type=Path, default=NAMES_PATH, help="given names to subtract")
    ap.add_argument("--repo-only", action="store_true",
                    help="list the words that come from the repo's prose, not the dictionary")
    args = ap.parse_args(argv)

    if not args.dict.exists():
        print(f"No word list at {args.dict}. Pass --dict PATH (one word per line).")
        return 1
    dictionary = read_dictionary(args.dict)
    lower, capital = repo_counts(corpus())
    words, blocked = build_words(dictionary, read_names(args.names), lower, capital)
    out = render(words, blocked)
    print(f"{len(words)} words ({len(dictionary)} in the dictionary), {len(blocked)} site names, "
          f"{len(out) / 1024:.0f} KB gzipped")
    if args.repo_only:
        print(" ".join(w for w in words if w not in dictionary))
    if args.write:
        WORDS_PATH.parent.mkdir(parents=True, exist_ok=True)
        WORDS_PATH.write_bytes(out)
        print(f"wrote {WORDS_PATH.relative_to(ROOT)}")
    elif not args.repo_only:
        print("dry run (use --write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
