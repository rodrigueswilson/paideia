"""Offset-preserving sentence boundaries and line-wrap repair.

Origin of the rules (internal reuse, adapted because the originals are not yet
committed on any branch and so cannot be imported):

- ``repair_line_wraps`` is ``source_ingest/page_text.py`` from the in-progress
  ``codex/anki-evidence-plan`` worktree, unchanged except for the added
  ``space_wraps`` option for Docling text, which joins wrapped lines with a
  space rather than a newline.
- The boundary and abbreviation rules follow ``book_chapters/sentence_evidence.sentences``
  (et al., e.g., i.e., Dr, Fig, vs, single capital initials) and the
  ``p``/``pp`` additions in ``book_chapters/passage_review.evidence_sentences``.
  Unlike the originals, boundaries are found on the raw text so that every
  sentence keeps exact character offsets, and a closing quote or bracket after
  the terminal mark stays with its sentence.

Reconcile with the originals once they are committed.
"""

from __future__ import annotations

import re

TOKEN = r"[^\W_]+"
WRAP = re.compile(rf"(?P<left>{TOKEN})(?P<mark>[-­‐‑])"
                  rf"[^\S\r\n]*(?:\r\n|\r|\n)[^\S\r\n]*(?=(?P<right>{TOKEN}))")
INLINE_COMPOUND = re.compile(rf"\b{TOKEN}(?:[-‐‑]{TOKEN})+\b")
COMPOUND_FIRST = frozenset({"cross", "double", "half", "multi", "non", "quasi", "self", "single", "well"})
COMPOUND_SECOND = frozenset({"day", "days", "based", "dependent", "free", "month", "months",
                             "old", "oriented", "related", "speaking", "term", "year", "years"})
HARD_MARKS = str.maketrans("‐‑", "--")
# Docling joins wrapped lines with a space: "learn- ing". Suspended hyphens
# ("pre- and post-test") are excluded by the right-hand word.
SPACE_WRAP = re.compile(rf"(?<=[^\W\d_])-[^\S\r\n]+(?=[a-z])(?!(?:and|or|to|nor)\b)")

ABBREVIATIONS = ("et al", "e.g", "i.e", "Dr", "Fig", "vs", "p", "pp")
BOUNDARY = re.compile(r"[.!?][\"'”’)\]]*(?=\s+[\"'“‘(\[A-Z0-9])")


def repair_line_wraps(text: str, *, space_wraps: bool = False) -> str:
    """Join PDF words split by a typesetting hyphen at a line end.

    Explicit hard hyphens and recognizable compounds or names are preserved;
    other word-internal ASCII wraps are treated as discretionary. The caller
    keeps the original text.
    """
    if space_wraps:
        text = SPACE_WRAP.sub("-\n", text)
    spellings = {word.casefold().translate(HARD_MARKS) for word in INLINE_COMPOUND.findall(text)}

    def join(match):
        left, mark, right = match.group("left", "mark", "right")
        if mark == "­":
            return left
        compound = f"{left}-{right}".casefold()
        keep = (mark != "-" or right[0].isupper() or not (left.isalpha() and right.isalpha())
                or compound in spellings or left.casefold() in COMPOUND_FIRST
                or right.casefold() in COMPOUND_SECOND)
        return left + (mark if keep else "")

    return WRAP.sub(join, text).replace("­", "")


def normalize(raw: str, *, space_wraps: bool = True) -> str:
    return " ".join(repair_line_wraps(raw, space_wraps=space_wraps).split())


def _abbreviation_pattern(abbreviations) -> re.Pattern:
    words = "|".join(re.escape(word) for word in sorted(abbreviations, key=len, reverse=True))
    return re.compile(rf"(?:\b(?i:{words})|\b[A-Z])\.$")


def sentence_spans(raw: str, abbreviations=ABBREVIATIONS) -> list[tuple[int, int]]:
    """Return ``(start, end)`` offsets of each sentence in ``raw``, whitespace trimmed."""
    guard = _abbreviation_pattern(abbreviations)
    spans, start = [], 0
    for match in BOUNDARY.finditer(raw):
        terminal = match.start() + 1
        if guard.search(raw[start:terminal]):
            continue
        spans.append((start, match.end()))
        start = match.end()
    spans.append((start, len(raw)))
    trimmed = []
    for first, last in spans:
        while first < last and raw[first].isspace():
            first += 1
        while last > first and raw[last - 1].isspace():
            last -= 1
        if first < last:
            trimmed.append((first, last))
    return trimmed


TERMINAL = re.compile(r"[.!?:;][\"'”’)\]]*\s*$")


def ends_open(text: str) -> bool:
    """True when a paragraph ends without terminal punctuation (it may continue)."""
    return bool(text.strip()) and not TERMINAL.search(text)


def starts_continuation(text: str) -> bool:
    stripped = text.lstrip()
    return bool(stripped) and (stripped[0].islower() or stripped[0] in ",;)")
