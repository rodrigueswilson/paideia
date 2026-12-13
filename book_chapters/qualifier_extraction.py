"""Extract exact source qualifier spans before drafting an optional review candidate."""

from functools import partial
import re

from . import qualified_passages
from .sentence_evidence import load_reply


EXTRACT = """Extract only wording from the source passage, before any claim is drafted.
Find one result or definition that answers the topic. Copy short exact consecutive phrases
that constrain that same result: age or population, time, task or comparison, direction or
null result, and uncertainty or association. Include words like 'no evidence' or 'did not'
with what they limit. Keep both sides of a contrast. Ignore dates in citations and nearby
studies. Return a flat JSON array of up to five exact strings, each at most 16 words.
Do not paraphrase. Return [] if the target passage has no material qualifiers."""
FORMAT_RETRY = EXTRACT + "\nReturn only the JSON array and keep every phrase short."
DRAFT = """Write one standalone claim answering the topic, using the selected source and
its exact qualifier spans. Keep the ages, sample, comparison, direction, null results and
uncertainty that belong to this claim. Use the source's own wording for the qualifiers.
Keep opposite outcomes distinct and statistical prediction separate from causation.
Do not combine studies, and leave study names to the attribution pass. Use one line and
at most 70 words. Return NONE if the source does not support the topic."""
DRAFT_RETRY = DRAFT + "\nReturn a single plain line or NONE, without a heading, list or Markdown."

SPACE = re.compile(r"\s+")


def compact(text):
    return SPACE.sub(" ", text.strip())


def parse_spans(raw, source):
    """Bind model quotes to exact positions in the selected evidence string."""
    try:
        values = load_reply(raw)
    except ValueError:
        return {"status": "malformed_output", "spans": [], "rejected": []}
    if not isinstance(values, list) or len(values) > 5 or any(not isinstance(v, str) for v in values):
        return {"status": "malformed_output", "spans": [], "rejected": []}
    accepted, rejected = [], []
    for value in dict.fromkeys(map(compact, values)):
        if not 1 <= len(value.split()) <= 16:
            rejected.append({"text": value, "reason": "invalid_length"})
            continue
        pattern = r"(?<!\w)" + re.escape(value).replace(r"\ ", r"\s+") + r"(?!\w)"
        match = re.search(pattern, source, flags=re.IGNORECASE)
        if match is None:
            rejected.append({"text": value, "reason": "not_in_selected_source"})
            continue
        if match[0] not in {span["text"] for span in accepted}:
            accepted.append({"text": match[0], "start": match.start(), "end": match.end()})
    outcome = ("partial" if accepted and rejected else "extracted" if accepted
               else "ungrounded" if rejected else "no_qualifiers")
    return {"status": outcome, "spans": accepted, "rejected": rejected}


def prepare_draft(model, topic, passage, cues, previous):
    packet = previous.get("qualifier_extraction") if previous else None
    source = passage["excerpt"]
    if packet is None:
        attempts = []
        for prompt in (EXTRACT, FORMAT_RETRY):
            raw, stopped = model.draft(prompt, {"topic": topic, "source": source})
            result = parse_spans(raw, source)
            if not stopped:
                result = {"status": "malformed_output", "spans": [], "rejected": []}
            attempts.append({"raw": raw, "stopped": stopped, **result})
            if result["status"] != "malformed_output":
                break
        locator = {key: passage[key] for key in ("number", "book_pdf_page", "printed_page")}
        packet = {"locator": locator, **{k: v for k, v in attempts[-1].items()
                                        if k not in ("raw", "stopped")}, "attempts": attempts}
    spans = [x["text"] for x in packet["spans"]]
    payload = {"topic": topic, "selected_original": source, "exact_qualifier_spans": spans}
    if not spans:
        payload["qualifier_cue_sentences"] = cues
    return payload, (DRAFT, DRAFT_RETRY), {"qualifier_extraction": packet}


run_group = partial(qualified_passages.run_group, prepare=prepare_draft)


def evaluate_draft(model, group, result):
    audit = qualified_passages.evaluate_draft(model, group, result)
    claim = compact(result["draft"]["claim"]).casefold()
    spans = result["qualifier_extraction"]["spans"]
    audit["literal_qualifier_check"] = [
        {"text": x["text"], "copied": compact(x["text"]).casefold() in claim} for x in spans
    ]
    return audit
