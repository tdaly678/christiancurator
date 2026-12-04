"""Split a byline into writers, keeping a name suffix with its name.

"R. Albert Mohler, Jr." is one writer, not Mohler plus an author called "Jr".
Every place that splits a byline (homepage, digest and archive author links,
archive ``meta.json`` author lists, the reattribution scripts) uses
``split_authors()`` so they agree.

Display form:
- generational suffixes join without a comma: "R. Albert Mohler Jr.",
  "John Smith Sr.", "Henry Jones III";
- degrees keep the comma: "Jemar Tisby, PhD".

``base_name()`` drops the suffix again, for looking a writer up by name
(the voices map knows "R. Albert Mohler").
"""
from __future__ import annotations

import re

_GENERATION_RE = re.compile(r"^(jr|sr|ii|iii|iv)\.?$", re.I)
_DEGREE_RE = re.compile(r"^(?:ph\.?\s?d|d\.?\s?min|th\.?\s?[dm]|m\.?\s?d|m\.?\s?div|esq)\.?$", re.I)
_TRAILING_GENERATION_RE = re.compile(r"^(.*\S)\s+(jr|sr)\.?$", re.I)
_BASE_RE = re.compile(
    r",?\s+(?:jr|sr|ii|iii|iv|ph\.?\s?d|d\.?\s?min|th\.?\s?[dm]|m\.?\s?d|m\.?\s?div|esq)\.?$", re.I)
_STRIP = " \t\n\r."


def _generation(token: str) -> str:
    token = token.strip(_STRIP)
    if token.lower() in ("jr", "sr"):
        return token.capitalize() + "."
    return token.upper()


def is_suffix(part: str) -> bool:
    part = (part or "").strip(_STRIP)
    return bool(_GENERATION_RE.match(part) or _DEGREE_RE.match(part))


def split_authors(author: str, ampersand: bool = False) -> list[str]:
    """Split on commas, semicolons and " and " (and " & " when asked)."""
    pattern = r",|;|\s+and\s+" + (r"|\s+&\s+" if ampersand else "")
    names: list[str] = []
    for raw in re.split(pattern, author or "", flags=re.I):
        part = raw.strip(_STRIP)
        if not part:
            continue
        if names and _GENERATION_RE.match(part):
            names[-1] = f"{names[-1]} {_generation(part)}"
        elif names and _DEGREE_RE.match(part):
            names[-1] = f"{names[-1]}, {part}{'.' if '.' in part else ''}"   # "Ph.D." keeps its last dot
        else:
            m = _TRAILING_GENERATION_RE.match(part)   # "R. Albert Mohler Jr"
            names.append(f"{m.group(1).rstrip(',')} {_generation(m.group(2))}" if m else part)
    return names


def base_name(name: str) -> str:
    """The name without its suffix: "R. Albert Mohler Jr." -> "R. Albert Mohler"."""
    name = (name or "").strip()
    prev = None
    while prev != name:
        prev, name = name, _BASE_RE.sub("", name).strip(" ,")
    return name


def voice_slug(name: str, voices: dict | None) -> str:
    """Voice slug for a display name, trying the full name then the bare name."""
    voices = voices or {}
    return voices.get(name.lower(), "") or voices.get(base_name(name).lower(), "")
