"""Offset-preserving sentence boundaries over the shared line-wrap repair.

``repair_line_wraps`` is imported from ``source_ingest.page_text``. This module
only adds ``space_wraps``: Docling joins wrapped lines with a space
("learn- ing") rather than a newline, so those joints are turned into line
breaks first and then repaired by the shared rule.

The boundary and abbreviation rules are those of
``book_chapters.sentence_evidence.sentences`` (et al., e.g., i.e., Dr, Fig, vs,
single capital initials) plus the ``p``/``pp`` additions in
``book_chapters.passage_review.evidence_sentences``. They are applied to the
raw text so that every sentence keeps exact character offsets, and a closing
quote or bracket after the terminal mark stays with its sentence.
``tests/test_corpus.py`` checks that both splitters agree on the fixture text.
"""

from __future__ import annotations

import re

from source_ingest.page_text import repair_line_wraps as shared_repair

# Docling joins wrapped lines with a space: "learn- ing". Suspended hyphens
# ("pre- and post-test") are excluded by the right-hand word.
SPACE_WRAP = re.compile(r"(?<=[^\W\d_])-[^\S\r\n]+(?=[a-z])(?!(?:and|or|to|nor)\b)")

ABBREVIATIONS = ("et al", "e.g", "i.e", "Dr", "Fig", "vs", "p", "pp")
BOUNDARY = re.compile(r"[.!?][\"'”’)\]]*(?=\s+[\"'“‘(\[A-Z0-9])")


def repair_line_wraps(text: str, *, space_wraps: bool = False) -> str:
    """Shared line-wrap repair, optionally treating Docling's "word- word" joints as line ends."""
    if space_wraps:
        text = SPACE_WRAP.sub("-\n", text)
    return shared_repair(text)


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
