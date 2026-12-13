"""Evidence-first draft mode with original qualifiers and separately scoped references."""

from collections import Counter
import math
import re

from .passage_review import (
    LABELS, citation_menu, context_for, digest_value, draft_from_text, evidence_sentences,
    passage_menu, verify_draft,
)
from .sentence_evidence import YEAR

SELECT_EVIDENCE = """Find the original passage that answers the topic under review. Choose the one
that states the most complete relevant result or definition, including its comparison, population and
limitations. Prefer the actual result over an introduction, related example or another study.
Choose A if the text does not contain relevant evidence. Respond with one offered letter."""
DRAFT_FROM_EVIDENCE = """Answer the topic from selected_original in one or two short sentences
on one line, at most 60 words. Keep source words for populations, ages, comparisons, null results,
and uncertainty. Preserve association versus cause and report theories as theories. Do not combine
different studies. Do not name a study in the draft. No heading or list. If unsupported, say NONE."""
RETRY_EVIDENCE = """Give just one short standalone claim that answers the topic using selected_original.
Keep the source's conditions, comparisons and caveats. No heading, no list, 60 words at most.
If the source does not answer the topic, say NONE."""
MATCH_STUDY = """Match the frozen claim to the exact source relationship. Each numbered study
option includes the citation sentence and nearby original sentences, in order. Identify which
study actually examined the population, task or outcome in the claim, or which work is the
stated source of its definition or hypothesis. A citation supporting a separate result is a
distractor even when it is in the same paragraph. A means the chapter supplies the claim
in its own voice with no matching external attribution. B means the attribution is unclear,
the claim combines incompatible sources, or the evidence is insufficient. If a bundled
option is present, choose it only if all cited works support this same point. Choose the
single best letter. Do not rewrite the frozen wording."""
CHECK_QUALIFIERS = """Compare the unchanged draft with the original evidence. Check material
sample, age, scope, conditions, directional and null results, and wording that distinguishes
association, hypothesis, and causation. A: the claim preserves those distinctions. B: a
particular material distinction has been dropped or changed. C: the passage does not support
the claim or the comparison is unclear. Answer one letter. This is a review suggestion."""

CUE = re.compile(
    r"\d|\b(?:only|not|never|no|some|most|typically|often|may|might|could|"
    r"while|whereas|although|however|but|rather|compared|versus|associated|correlat\w*|"
    r"suggest\w*|hypothes\w*|among|controll\w*|respectively)\b", re.IGNORECASE,
)
SURNAME = r"[^\W\d_][\w’'\-]*"
NARRATIVE_FULL = re.compile(
    rf"(?P<lead>(?:(?i:de|del|van|von)\s+)?{SURNAME})(?:,\s+{SURNAME})+"
    rf",?\s+et\s+al\.\s*\({YEAR}(?:,\s*{YEAR})*\)", re.UNICODE,
)


def qualifier_cues(passage):
    """Keep literal reminders, including qualifications that a paraphrase can miss."""
    return [sentence for sentence in evidence_sentences(passage["excerpt"]) if CUE.search(sentence)]


STOP_WORDS = set("""about against also among and are between chapter compared during evidence for
from into its outcome over relative report results review same study than that the their these
they this those through versus was were what when where which while who why with without""".split())


def terms(text):
    # A modest prefix match also retrieves common inflected forms of the topic words.
    return {word[:5] for word in re.findall(r"[^\W\d_]+", text.casefold())
            if len(word) > 2 and word not in STOP_WORDS}


def ranked_choices(focus, options, text):
    """Prefer rare overlapping terms and retain original order on ties."""
    target = terms(focus)
    bag = [terms(text(option)) for option in options]
    frequency = Counter(term for words in bag for term in words & target)
    scores = [sum(1 + math.log((len(bag) + 1) / (frequency[term] + 1))
                  for term in sorted(words & target)) for words in bag]
    return [options[index] for index in sorted(range(len(options)), key=lambda i: -scores[i])]


def run_group(model, group, previous, checkpoint, *, prepare=None):
    if previous and previous["status"] != "malformed_output":
        return previous
    passages = passage_menu(group)
    if not passages:
        return {"id": group["id"], "status": "missing_evidence", "attempts": [],
                "offered_ids": [], "selected": None}
    if previous:
        selected, offered_ids = previous["selected"], previous["offered_ids"]
    else:
        ranked = ranked_choices(group["heading"], list(passages.values()), lambda p: p["excerpt"])
        offered = dict(zip(LABELS[1:], ranked[:6]))
        choice = model.choose(SELECT_EVIDENCE, {"topic": group["heading"], "options": {
            "A": "no relevant original evidence", **offered}}, LABELS[:1 + len(offered)])
        if choice == "A":
            return {"id": group["id"], "status": "missing_evidence", "attempts": [],
                    "offered_ids": [p["number"] for p in offered.values()], "selected": None}
        selected = offered[choice]["number"]
        offered_ids = [p["number"] for p in offered.values()]
    passage = passages[selected]
    cues = qualifier_cues(passage)
    attempts = list(previous["attempts"]) if previous else []
    record = {"id": group["id"], "status": "malformed_output", "attempts": attempts,
              "offered_ids": offered_ids, "selected": selected, "qualifier_cues": cues}
    payload = {"topic": group["heading"], "selected_original": passage["excerpt"],
               "qualifier_cue_sentences": cues}
    prompts = DRAFT_FROM_EVIDENCE, RETRY_EVIDENCE
    if prepare:
        payload, prompts, fields = prepare(model, group["heading"], passage, cues, previous)
        record.update(fields)
    for instruction in prompts[len(attempts):]:
        raw, stopped = model.draft(instruction, payload)
        status, wording = draft_from_text(raw, stopped=stopped)
        attempts.append({"raw": raw, "stopped": stopped, "status": status})
        record["status"] = status
        if wording is not None:
            draft = {"group": group["id"], "passage_id": selected, "claim": wording}
            record.update(draft=draft, draft_sha256=digest_value(draft))
        checkpoint(record)
        if status != "malformed_output":
            break
    return record


def reference_options(context, selected):
    # Discover additional full narrative citations before grouping duplicate occurrences.
    candidates = citation_menu(context, selected)
    for unit in context:
        lines = list(evidence_sentences(unit["excerpt"]))
        for index, line in enumerate(lines, 1):
            for match in NARRATIVE_FULL.finditer(line):
                reference = match.group()
                if all(reference not in entry["references"] or line != entry["sentence"] for entry in candidates):
                    candidates.append(dict(references=[reference], passage_id=unit["number"],
                        book_pdf_page=unit["book_pdf_page"], printed_page=unit["printed_page"],
                        sentence_index=index, sentence=line))
            attributions = [c for c in candidates if c["passage_id"] == unit["number"]
                            and c["sentence_index"] == index]
            full = [c["references"][0] for c in attributions if len(c["references"]) == 1]
            # Retain two adjacent narrative references as one option when the source joins them.
            if len(full) >= 2 and re.search(r"\)\s+and\s+", line):
                bundle = list(dict.fromkeys(ref for ref in full if not any(
                    ref != other and other.endswith(ref) for other in full)))
                if len(bundle) >= 2 and not any(c["references"] == bundle for c in attributions):
                    candidates.append({**attributions[0], "references": bundle})
    items, seen = [], set()
    for option in candidates:
        if len(option["references"]) == 1 and any(
            other["sentence"] == option["sentence"] and len(other["references"]) == 1
            and other["references"][0] != option["references"][0]
            and other["references"][0].endswith(option["references"][0])
            for other in candidates
        ):
            continue
        identity = tuple(ref.casefold() for ref in option["references"])
        if identity in seen:
            continue
        seen.add(identity)
        unit = next(p for p in context if p["number"] == option["passage_id"])
        lines = list(evidence_sentences(unit["excerpt"]))
        index = option["sentence_index"] - 1
        items.append({**option, "nearby_sentences": lines[max(0, index - 1):index + 2]})
    return items[:len(LABELS) - 2]


def evaluate_draft(model, group, result):
    draft = verify_draft(result["draft"], result["draft_sha256"])
    selected = draft["passage_id"]
    passages = passage_menu(group)
    context = context_for(passages, selected)
    options = {"A": {"role": "chapter"}, "B": {"role": "unresolved"}}
    references = ranked_choices(draft["claim"], reference_options(context, selected),
                                lambda option: " ".join(option["nearby_sentences"]))
    options.update({letter: {"role": "reported_reference", **choice}
                    for letter, choice in zip(LABELS[2:], references)})
    payload = {"topic": group["heading"], "claim": draft["claim"], "selected_original": passages[selected]}
    attribution = model.choose(MATCH_STUDY, {**payload, "options": options}, "".join(options))
    qualifier = model.choose(CHECK_QUALIFIERS, {**payload, "nearby_original": context}, "ABC")
    return {"draft_sha256": result["draft_sha256"], "selected_option": attribution,
            "attribution": options[attribution], "offered_attributions": options,
            "qualifier_screen": {"A": "preserved", "B": "changed", "C": "unresolved"}[qualifier],
            "status": "pending_original_page_review"}
