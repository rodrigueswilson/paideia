"""Deterministic phase 2 checks (proposal section 4.4) and span alignment (section 4.3).

- ``locate``: code, not the model, finds each returned quote in the stored
  sentence text and records its character offsets. A claim whose quotes do
  not all align is rejected.
- ``qualifier_flags``: ``corpus.scorer.qualifier_check`` on the claim and the
  text of its own spans: hedges, quantities, ages, populations, comparisons
  and negation in the spans must also appear in the claim.
- ``attribution_flags``: a reported claim must cite a callout that sits inside
  its own spans; a callout in a neighbouring sentence, or elsewhere in the
  same sentence but outside the quoted span, is not enough. Resolving the
  callout to a reference entry is phase 3 work.

- ``context_flags``: a claim must stand alone (proposal 4.3, step 2). A claim
  that opens with a pronoun, a demonstrative or a discourse connective
  ("These can be measured...", "He then...", "Thus, ...") still depends on
  its paragraph.

Flags sort the review queue. They never approve or reject a claim's content.
"""

from __future__ import annotations

import re

from .scorer import NOT_SURNAMES, YEAR, attribution_keys, citation_key, qualifier_check, typographic
from .text import normalize


def locate(quote: str, text: str) -> tuple[int, int, str] | None:
    """Offsets of ``quote`` in ``text`` (exact, then case-folded, then typographic), or None.

    A quote that occurs more than once in the sentence still aligns: it
    names the sentence, and the first occurrence is recorded.
    """
    quote = normalize(quote or "")
    if not quote:
        return None
    at = text.find(quote)
    if at >= 0:
        return at, at + len(quote), "exact"
    at = text.casefold().find(quote.casefold())
    if at >= 0 and len(text.casefold()) == len(text):
        return at, at + len(quote), "casefold"
    needle = typographic(quote)[0]
    if len(needle) >= 8:
        folded, offsets = typographic(text)
        at = folded.find(needle)
        if at >= 0:
            return offsets[at], offsets[at + len(needle) - 1] + 1, "typographic"
    return None


def qualifier_flags(claim: str, span_text: str) -> list[str]:
    return [f"{category}:{form}" for category, form in qualifier_check(claim, span_text)]


_NAME = re.compile(r"[^\W\d_]+", re.UNICODE)


def callouts(text: str) -> set[tuple[str, str]]:
    """First-author/year keys of citation callouts in ``text``.

    Parenthetical "(Rowan, 2001)", "(Godfrey & Grimshaw, 2016; Lee, 2003)" and
    narrative "Rowan et al. (2003)" forms. Heuristic; used only for flags.
    """
    keys = set()
    for match in YEAR.finditer(text):
        year = match.group(0)[:4]
        before = text[max(0, match.start() - 80):match.start()]
        opened = before.rfind("(")
        if opened >= 0 and ")" not in before[opened:]:
            inside = before[opened + 1:]
            segment = inside.split(";")[-1]
            if _NAME.search(segment.replace("et al", "")):
                key = citation_key(segment + " " + year)
                if key:
                    keys.add(key)
                    continue
            before = before[:opened]
        # narrative: the run of capitalised names (with "and", "&", "et al.") just before the year
        words = re.findall(r"[^\W\d_](?:[^\W\d_]|['’.-])*|&", before, re.UNICODE)[-6:]
        run = []
        for word in reversed(words):
            bare = word.rstrip(".")
            if bare[:1].isupper() or bare.casefold() in {"and", "&", "et", "al"}:
                run.append(bare)
            else:
                break
        names = [word for word in reversed(run) if word[:1].isupper() and word.casefold() not in NOT_SURNAMES]
        if names:
            keys.add((re.sub(r"['’]s$", "", names[0]).casefold(), year))
    return keys


def attribution_flags(attribution: dict, span_text: str) -> list[str]:
    kind = (attribution or {}).get("type", "own")
    cited = attribution_keys((attribution or {}).get("citations"))
    found = callouts(span_text)
    flags = []
    if kind == "reported":
        if not cited:
            flags.append("reported_without_citation")
        for surname, year in sorted(cited - found):
            flags.append(f"citation_outside_spans:{surname}:{year}")
    else:
        if cited:
            flags.append("own_claim_with_citations")
        if found:
            flags.append("uncited_callout_in_spans")
    return flags


DEPENDENT_OPENERS = ("this", "these", "those", "that", "it", "its", "they", "them", "their", "he", "she", "his",
                     "her", "such", "both", "the former", "the latter", "the same", "here", "there")
CONNECTIVES = ("thus", "therefore", "however", "nevertheless", "moreover", "furthermore", "in addition",
               "in other words", "for example", "for instance", "first", "second", "third", "finally",
               "then", "conversely", "by contrast", "instead", "also", "similarly", "that is", "hence")
_OPENER = re.compile(r"^[\"'“‘(]*([^\W\d_]+(?:\s+[^\W\d_]+){0,2})", re.UNICODE)


def context_flags(claim: str) -> list[str]:
    """Flag a claim whose first words point back into its paragraph."""
    match = _OPENER.match(claim.strip())
    if not match:
        return []
    words = match.group(1).casefold().split()
    for size in (3, 2, 1):
        head = " ".join(words[:size])
        if len(words) >= size and head in CONNECTIVES:
            return [f"starts_with_connective:{head}"]
    for size in (2, 1):
        head = " ".join(words[:size])
        if len(words) >= size and head in DEPENDENT_OPENERS:
            return [f"starts_with_reference:{head}"]
    return []


__all__ = ["locate", "qualifier_flags", "callouts", "attribution_flags", "context_flags"]
