"""Deterministic stand-in drafter for the phase 2 tests (synthetic text only)."""

from __future__ import annotations

import re

from corpus import candidates

NUMBERED = re.compile(r"^\[(\d+)\] (.*)$", re.MULTILINE)


def _paragraph(messages):
    content = messages[-1]["content"]
    body = content.split("Paragraph, numbered sentences:\n", 1)[1]
    paragraph = body.split("\n\n", 1)[0]
    rest = body.split("\n\n", 1)[1] if "\n\n" in body else ""
    return dict((int(n), t) for n, t in NUMBERED.findall(paragraph)), dict((int(n), t) for n, t in NUMBERED.findall(rest))


def responder(messages, schema):
    """Select every sentence, keep it as written, and make one claim per sentence.

    Adds one claim whose quote is not in the text, so alignment must reject it,
    and attributes a claim to "Rowan et al. (2003)" while quoting only the
    finding, so the attribution rule must flag it.
    """
    sentences, listed = _paragraph(messages)
    if schema is candidates.SELECT_SCHEMA:
        return {"sentences": [{"id": n, "checkable": not t.startswith("This chapter"), "kept_text": t}
                              for n, t in sentences.items()]}
    if schema is candidates.DISAMBIGUATE_SCHEMA:
        return {"sentences": [{"id": n, "resolvable": True, "standalone": t} for n, t in listed.items()]}
    claims = []
    for n, text in listed.items():
        original = sentences[n]
        if original.startswith("Rowan et al."):
            claims.append({"claim": "Short quizzes helped learners.", "spans": [
                {"sentence": n, "quote": "short quizzes helped more than rereading"}],
                "attribution": {"type": "reported", "citations": ["Rowan et al. (2003)"]}})
            continue
        claims.append({"claim": text.rstrip("."), "spans": [{"sentence": n, "quote": original}],
                       "attribution": {"type": "own", "citations": []}})
    claims.append({"claim": "An invented claim.", "spans": [{"sentence": 1, "quote": "words that are not there"}],
                   "attribution": {"type": "own", "citations": []}})
    return {"claims": claims}
