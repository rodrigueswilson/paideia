"""Deterministic pre-filter for paragraph units that hold no checkable claim (proposal W1).

Before any model call, the candidates stage can set a skip reason on a
paragraph unit that is clearly not claim text:

- ``reference_section``: the unit sits under a heading that names a
  reference list ("References", "Bibliography", ...);
- ``reference_entry``: the unit reads like one reference-list entry (an
  "Author, A. B." opening with a parenthesised year, or a DOI or URL with a
  year in a short unit);
- ``questions_only`` and ``instruction``: every sentence is a question or
  an imperative addressed to the reader ("Think about...", "List three...");
- ``answer_option``: a short list item lettered "a)", "(b)" or "C.";
- ``example_sentence``: a list item that is entirely one quoted sentence;
- ``fragment``: a label, caption remnant or lone term: at most
  ``FRAGMENT_WORDS`` words and either no sentence-final mark or fewer than
  three words. A short punctuated sentence ("Spacing helps adult
  learners.") is kept.

The rules are conservative: a unit is skipped only when every sentence
matches. A skipped unit is recorded with its reason in ``skipped_units``,
never silently dropped, and the neighbouring paragraphs that other units'
prompts show are unchanged. English-only cues, like the qualifier rules.
The source of this module is part of the candidates stage's method hash.
"""

from __future__ import annotations

import re

VERSION = "1"
FRAGMENT_WORDS = 4

REFERENCE_HEADINGS = frozenset({
    "references", "reference list", "bibliography", "works cited", "literature cited", "cited works",
    "references and further reading", "further reading", "suggested reading", "suggested readings",
    "recommended reading", "recommended readings", "notes and references",
})
_NUMBERING = re.compile(r"^(?:chapter\s+)?[\dIVXivx]+(?:\.\d+)*[.:)]?\s+")

# "Surname, A. B., & ...", "Surname, A. (2001)": the initials must be followed by a comma, "&", "and" or the
# year, so a sentence such as "However, A. Smith (2001) found..." is not taken for an entry.
_AUTHOR_OPENING = re.compile(r"^[^\W\d_][^\W\d_'’-]*(?:[- ][^\W\d_][^\W\d_'’-]*)?,\s+(?:[^\W\d_]\.\s?-?){1,3}"
                             r"(?:,|\s*&|\s+and\b|\s*\()", re.UNICODE)
_PAREN_YEAR = re.compile(r"\((?:19|20)\d{2}[a-z]?(?:,\s*[^)]{1,30})?\)|\(n\.\s?d\.\)|\(in press\)")
_YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
_DOI_OR_URL = re.compile(r"\b(?:doi:\s*|https?://(?:dx\.)?doi\.org/)?10\.\d{4,9}/\S+|https?://\S+|\bwww\.\S+",
                         re.IGNORECASE)

# Imperatives addressed to the reader. A sentence counts only when one of these is its first word, followed by
# a space; the next word is not "of" or "that", and none of the next three is a finite "be" or auxiliary form
# (either would make the first word a noun or part of the subject: "List learning is slower...").
READER_VERBS = frozenset("""think imagine try write list describe discuss explain compare contrast answer complete
identify reflect visit choose circle select draw watch outline summarize summarise define name match fill underline
interview observe brainstorm sketch rank rate""".split())
_FIRST_WORD = re.compile(r"^[\"'“‘(\[]*([^\W\d_]+)\s", re.UNICODE)
_WORDS = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
NOT_NEXT = frozenset({"of", "that"})
NOT_AFTER_IMPERATIVE = frozenset("""is are was were has have had can could may might will would should does do
did""".split())
_ANSWER_OPTION = re.compile(r"^\(?[a-eA-E][.)]\s+\S")
_TERMINAL = re.compile(r"[.!?][\"'”’)\]]*$")
_QUOTED = re.compile(r"^[\"“‘'].+[\"”’'][.!?,;:]?$", re.DOTALL)


def _heading_key(heading: str) -> str:
    return " ".join(_NUMBERING.sub("", heading.strip()).casefold().rstrip(":. ").split())


def _imperative(sentence: str) -> bool:
    sentence = sentence.strip()
    match = _FIRST_WORD.match(sentence)
    if not match or match.group(1).casefold() not in READER_VERBS:
        return False
    following = [word.casefold() for word in _WORDS.findall(sentence[match.end():])[:3]]
    return bool(following) and following[0] not in NOT_NEXT and not NOT_AFTER_IMPERATIVE.intersection(following)


def _reference_entry(text: str, sentence_count: int) -> bool:
    head = text[:200]
    if _AUTHOR_OPENING.match(text) and _PAREN_YEAR.search(head):
        return True
    return sentence_count <= 3 and bool(_DOI_OR_URL.search(text)) and bool(_YEAR.search(text))


def skip_reason(unit: dict) -> str | None:
    """The reason to skip one paragraph unit, or None when it should be drafted."""
    if any(_heading_key(heading) in REFERENCE_HEADINGS for heading in unit.get("heading_path") or []):
        return "reference_section"
    sentences = [text.strip() for _id, text in unit["sentences"] if text.strip()]
    if not sentences:
        return None
    text = " ".join(sentences)
    if _reference_entry(text, len(sentences)):
        return "reference_entry"
    if unit.get("label") == "list_item":
        if len(sentences) == 1 and _ANSWER_OPTION.match(text) and len(text.split()) <= 15:
            return "answer_option"
        if len(sentences) == 1 and _QUOTED.match(text) and text.count("“") + text.count('"') <= 2:
            return "example_sentence"
    count = len(text.split())
    if count <= FRAGMENT_WORDS and (count < 3 or not _TERMINAL.search(text)):
        return "fragment"
    questions = [sentence.endswith("?") or sentence.rstrip("\"'”’)").endswith("?") for sentence in sentences]
    imperatives = [_imperative(sentence) for sentence in sentences]
    if all(question or imperative for question, imperative in zip(questions, imperatives)):
        return "instruction" if any(imperatives) else "questions_only"
    return None


def classify(units: list[dict]) -> dict[str, str]:
    """``{node_id: reason}`` for the units to skip."""
    out = {}
    for unit in units:
        reason = skip_reason(unit)
        if reason:
            out[unit["node_id"]] = reason
    return out


__all__ = ["VERSION", "skip_reason", "classify", "REFERENCE_HEADINGS", "READER_VERBS"]
