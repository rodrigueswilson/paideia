"""Phase 2 candidates stage: span-first claim extraction, one paragraph at a time.

Proposal section 4.3. The unit is a paragraph: a prose node and the sentences
that start in it (a sentence that runs across a page break belongs to the
paragraph where it starts, so page breaks never split it). The model sees the
paragraph's heading path, the paragraphs on either side and the paragraph's
sentences numbered [1], [2], ... It works in three Claimify-style steps
(Metropolitansky and Larson, ACL 2025), each a separate call with a JSON schema
that the local runtime enforces during generation:

1. select: which sentences contain a checkable proposition;
2. disambiguate: rewrite each selected sentence so it stands alone, using only
   the given context, or mark it unresolvable (it is then skipped);
3. decompose: standalone claims, each with the exact quotes (sentence number
   and verbatim text) that state it, and its attribution.

Code then aligns every quote with the stored sentence text
(``corpus.checks.locate``) and rejects a claim when any quote does not align
or names a sentence outside the paragraph. Aligned claims get the qualifier,
attribution and context flags, and their context sources: where the words
that are not in their own spans came from (``corpus.checks.context_sources``).
Rejected claims are kept with their reason, for audit.

With ``prefilter`` set, ``corpus.prefilter`` first skips paragraph units that
are clearly not claim text (reference entries, instructions, answer options,
quoted examples). Skipped units get no model call and are recorded with their
reason in ``skipped_units``.

Nothing here approves, publishes or writes outside the corpus store. All
model calls are made before the stage writes its rows (see
``corpus.models.CachedModel``).
"""

from __future__ import annotations

import json

from book_chapters import sentence_evidence

from . import checks, prefilter, scorer, text
from .models import CachedModel
from .runner import Stage, latest_complete, run_stage
from .scorer import CANDIDATE_SCHEMA
from .store import canonical, hash_value, stable_id

STAGE = "candidates"
VERSION = "1"  # prompt variant 2 (standalone, single-proposition wording) lost qualifiers on tuning; not adopted
PARAGRAPH_LABELS = ("text", "list_item")
DEFAULT_PARAMS = {"paragraph_labels": list(PARAGRAPH_LABELS), "neighbour_chars": 700, "steps": "claimify-3",
                  "prefilter": "off"}
PREFILTERS = ("off", prefilter.VERSION)
# The deterministic rules this stage applies live in other modules. Their source is part of the method hash,
# so editing a qualifier cue, the citation year pattern or a pre-filter rule invalidates earlier runs.
RULE_MODULES = (checks, scorer, text, sentence_evidence, prefilter)

SYSTEM = ("You extract checkable claims from one paragraph of a textbook for a private study system. "
          "Work only from the text you are given. Never add facts, examples or citations that are not in it. "
          "Answer with JSON only.")

SELECT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["sentences"],
    "properties": {"sentences": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "checkable", "kept_text"],
        "properties": {"id": {"type": "integer"}, "checkable": {"type": "boolean"},
                       "kept_text": {"type": "string"}}}}},
}
DISAMBIGUATE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["sentences"],
    "properties": {"sentences": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "resolvable", "standalone"],
        "properties": {"id": {"type": "integer"}, "resolvable": {"type": "boolean"},
                       "standalone": {"type": "string"}}}}},
}
DECOMPOSE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["claims"],
    "properties": {"claims": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["claim", "spans", "attribution"],
        "properties": {
            "claim": {"type": "string"},
            "spans": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["sentence", "quote"],
                "properties": {"sentence": {"type": "integer"}, "quote": {"type": "string"}}}},
            "attribution": {"type": "object", "additionalProperties": False, "required": ["type", "citations"],
                            "properties": {"type": {"type": "string", "enum": ["own", "reported"]},
                                           "citations": {"type": "array", "items": {"type": "string"}}}}}}}},
}

SELECT_TASK = """Step 1 of 3: select.
For each numbered sentence of the paragraph, decide whether it contains at least one specific, checkable proposition: a statement that could be true or false, such as a finding, a definition, a description of how something works or develops, a comparison, or a position the author argues for.
Not checkable: questions, signposts ("This section describes..."), transitions, instructions to the reader, and sentences that only restate a heading.
If only part of a sentence is checkable, put that part in kept_text, in the sentence's own words; otherwise copy the whole sentence into kept_text. For a sentence that is not checkable, kept_text is "".
Return every sentence number exactly once."""

DISAMBIGUATE_TASK = """Step 2 of 3: disambiguate.
Rewrite each listed sentence so that a reader who sees only that sentence understands it: replace pronouns and vague references ("this", "they", "these children", "the study") with what they refer to, using only the heading path, the paragraph and the neighbouring paragraphs.
If what a reference or the sentence's structure means cannot be settled from that context, set resolvable to false.
Keep every hedge (may, some, often, tend to ...), number, age, population, comparison, negation and citation callout of the original. Do not add information."""

DECOMPOSE_TASK = """Step 3 of 3: decompose.
Break the standalone sentences into claims. Each claim states one proposition, can be understood without the paragraph, keeps every hedge, number, age, population, comparison and negation that applies to it, and adds nothing that is not in the source. A sentence may yield several claims.
attribution: if the claim reports what a cited study or author found or argued, and a citation callout (for example "Smith (2001)" or "(Smith & Lee, 2003)") is attached to it in the original sentence, use type "reported" and copy each callout exactly into citations. Otherwise use type "own" and an empty citations list.
spans: for each claim, give one or more quotes copied character for character from the ORIGINAL numbered sentences (not from the rewritten ones), each with its sentence number. Together the quotes must state the claim. For a reported claim, include the citation callout inside a quote."""


# ---------------------------------------------------------------- paragraph units
def paragraph_units(db, extraction_id: str, labels=PARAGRAPH_LABELS) -> list[dict]:
    """Prose nodes in reading order, each with the sentences that start in it."""
    rows = db.execute(f"""SELECT n.node_id, n.ordinal, n.heading_path, n.label, s.sentence_id, s.text
                          FROM nodes n JOIN sentences s ON s.node_id = n.node_id
                          WHERE n.extraction_id=? AND n.is_furniture=0 AND n.in_reading_order=1
                            AND n.label IN ({",".join("?" * len(labels))})
                          ORDER BY n.ordinal, s.ordinal""", (extraction_id, *labels)).fetchall()
    units, by_node = [], {}
    for node_id, _ordinal, heading_path, label, sentence_id, sentence in rows:
        if node_id not in by_node:
            by_node[node_id] = {"node_id": node_id, "heading_path": json.loads(heading_path), "label": label,
                                "sentences": []}
            units.append(by_node[node_id])
        by_node[node_id]["sentences"].append((sentence_id, sentence))
    return units


def _text(unit) -> str:
    return " ".join(text for _id, text in unit["sentences"])


def _clip(text: str, limit: int, *, tail: bool) -> str:
    if len(text) <= limit:
        return text
    return "..." + text[-limit:] if tail else text[:limit] + "..."


def contexts(units: list[dict], node_ids=None, neighbour_chars: int = 700) -> list[dict]:
    """The model-visible input of each selected paragraph."""
    wanted = None if node_ids is None else set(node_ids)
    out = []
    for position, unit in enumerate(units):
        if wanted is not None and unit["node_id"] not in wanted:
            continue
        before = units[position - 1] if position > 0 else None
        after = units[position + 1] if position + 1 < len(units) else None
        out.append({"node_id": unit["node_id"], "heading_path": unit["heading_path"],
                    "previous": _clip(_text(before), neighbour_chars, tail=True) if before else "",
                    "next": _clip(_text(after), neighbour_chars, tail=False) if after else "",
                    "sentences": unit["sentences"]})
    if wanted is not None and len(out) != len(wanted):
        missing = wanted - {item["node_id"] for item in out}
        raise ValueError(f"{len(missing)} requested node(s) are not paragraph units of this extraction")
    return out


def plan(db, extraction_id: str, node_ids=None, params: dict | None = None) -> tuple[list[dict], list[dict]]:
    """The contexts to draft and the units the pre-filter skips (``[{node_id, reason}]``), in reading order.

    Skipped units still appear as neighbours in other units' contexts, so the
    prompts of the drafted units do not change.
    """
    params = {**DEFAULT_PARAMS, **(params or {})}
    if params["prefilter"] not in PREFILTERS:
        raise ValueError(f"Unknown pre-filter {params['prefilter']!r}; known: {', '.join(PREFILTERS)}")
    units = paragraph_units(db, extraction_id, tuple(params["paragraph_labels"]))
    chosen = contexts(units, node_ids, params["neighbour_chars"])
    if params["prefilter"] == "off":
        return chosen, []
    wanted = {context["node_id"] for context in chosen}
    reasons = prefilter.classify([unit for unit in units if unit["node_id"] in wanted])
    return ([context for context in chosen if context["node_id"] not in reasons],
            [{"node_id": context["node_id"], "reason": reasons[context["node_id"]]}
             for context in chosen if context["node_id"] in reasons])


def _context_block(context: dict) -> str:
    numbered = "\n".join(f"[{number}] {text}" for number, (_id, text) in enumerate(context["sentences"], 1))
    heading = " > ".join(context["heading_path"]) or "(none)"
    return (f"Heading path: {heading}\n\nPrevious paragraph: {context['previous'] or '(none)'}\n\n"
            f"Next paragraph: {context['next'] or '(none)'}\n\nParagraph, numbered sentences:\n{numbered}")


def _messages(task: str, context: dict, extra: str = "") -> list[dict]:
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"{task}\n\n{_context_block(context)}{extra}"}]


# ---------------------------------------------------------------- the three steps
def draft(model, context: dict) -> dict:
    """Run select -> disambiguate -> decompose for one paragraph; return raw step outputs."""
    count = len(context["sentences"])
    selected = model.generate(_messages(SELECT_TASK, context), SELECT_SCHEMA)["sentences"]
    chosen = {}
    for row in selected:
        if row["checkable"] and 1 <= row["id"] <= count and row["id"] not in chosen:
            chosen[row["id"]] = row["kept_text"].strip() or context["sentences"][row["id"] - 1][1]
    result = {"select": selected, "disambiguate": [], "decompose": []}
    if not chosen:
        return result
    listed = "\n".join(f"[{number}] {text}" for number, text in sorted(chosen.items()))
    standalone = model.generate(_messages(DISAMBIGUATE_TASK, context, f"\n\nSentences to rewrite:\n{listed}"),
                                DISAMBIGUATE_SCHEMA)["sentences"]
    result["disambiguate"] = standalone
    resolved = {}
    for row in standalone:
        if row["resolvable"] and row["id"] in chosen and row["id"] not in resolved and row["standalone"].strip():
            resolved[row["id"]] = row["standalone"].strip()
    if not resolved:
        return result
    listed = "\n".join(f"[{number}] {text}" for number, text in sorted(resolved.items()))
    result["decompose"] = model.generate(
        _messages(DECOMPOSE_TASK, context, f"\n\nStandalone sentences to decompose:\n{listed}"),
        DECOMPOSE_SCHEMA)["claims"]
    return result


def ground(context: dict, steps: dict) -> list[dict]:
    """Align each drafted claim's quotes in code and apply the deterministic rules."""
    sentences = context["sentences"]
    trace = {"select": {row["id"]: row for row in steps["select"]},
             "disambiguate": {row["id"]: row for row in steps["disambiguate"]}}
    rows, seen = [], set()
    for claim in steps["decompose"]:
        text = " ".join(claim["claim"].split())
        attribution = {"type": claim["attribution"]["type"],
                       "citations": [value.strip() for value in claim["attribution"]["citations"] if value.strip()]}
        spans, reason = [], None
        if not text:
            reason = "empty_claim"
        elif not claim["spans"]:
            reason = "no_spans"
        for span in claim["spans"] if reason is None else []:
            number = span["sentence"]
            if not 1 <= number <= len(sentences):
                reason = "unknown_sentence"
                break
            sentence_id, sentence_text = sentences[number - 1]
            found = checks.locate(span["quote"], sentence_text)
            if found is None:
                reason = "span_not_aligned"
                break
            start, end, mode = found
            spans.append({"sentence_id": sentence_id, "quote": sentence_text[start:end], "start": start,
                          "end": end, "mode": mode})
        key = (text.casefold(), tuple((span["sentence_id"], span["start"], span["end"]) for span in spans))
        if reason is None and key in seen:
            continue  # the same claim on the same spans, drafted twice
        seen.add(key)
        numbers = sorted({span["sentence"] for span in claim["spans"]
                          if isinstance(span.get("sentence"), int)})
        order = {sentence_id: index for index, (sentence_id, _t) in enumerate(sentences)}
        sentence_ids = sorted({span["sentence_id"] for span in spans}, key=order.get)
        span_text = " ".join(span["quote"] for span in spans)
        aligned = reason is None
        sources = (checks.context_sources(text, span_text, sentences, sentence_ids, context.get("heading_path"),
                                          context.get("previous", ""), context.get("next", ""))
                   if aligned else {})
        rows.append({
            "claim": text, "status": "aligned" if aligned else "rejected", "reject_reason": reason,
            "sentence_ids": sentence_ids, "spans": spans, "attribution": attribution,
            "qualifier_flags": checks.qualifier_flags(text, span_text) if aligned else [],
            "attribution_flags": checks.attribution_flags(attribution, span_text) if aligned else [],
            "context_flags": checks.context_flags(text) if aligned else [],
            "context_sources": sources,
            "trace": {"sentences": numbers,
                      "select": [trace["select"].get(n) for n in numbers if n in trace["select"]],
                      "disambiguate": [trace["disambiguate"].get(n) for n in numbers if n in trace["disambiguate"]],
                      "drafted_spans": claim["spans"]},
        })
    return rows


# ---------------------------------------------------------------- the stage
def _source_sha256(module) -> str:
    """The SHA-256 of one module's source."""
    import inspect
    from hashlib import sha256
    return sha256(inspect.getsource(module).encode()).hexdigest()


def rules_sha256(modules=None) -> dict[str, str]:
    """Source hashes of the rule modules (``RULE_MODULES``), by module name; part of the method hash."""
    return {module.__name__: _source_sha256(module) for module in (RULE_MODULES if modules is None else modules)}


def _row_hash_values(db, run_id: str) -> dict:
    rows = [[row["node_id"], row["claim"], row["status"], row["reject_reason"], row["spans_json"],
             row["attribution_json"], row["qualifier_flags_json"], row["attribution_flags_json"],
             row["context_flags_json"], row["context_sources_json"]]
            for row in db.execute("SELECT * FROM candidates WHERE run_id=? ORDER BY ordinal", (run_id,))]
    skipped = [list(row) for row in db.execute(
        "SELECT node_id, reason FROM skipped_units WHERE run_id=? ORDER BY node_id", (run_id,))]
    return {"candidates": rows, "skipped": skipped}


def output_check(db, subject: str) -> str | None:
    previous = latest_complete(db, STAGE, subject)
    return hash_value(_row_hash_values(db, previous["run_id"])) if previous else None


def make_stage(db, model, extraction_id: str, node_ids=None,
               params: dict | None = None) -> tuple[Stage, str, list, list]:
    params = {**DEFAULT_PARAMS, **(params or {})}
    selected, skipped = plan(db, extraction_id, node_ids, params)
    selection = hash_value(sorted([item["node_id"] for item in selected] + [item["node_id"] for item in skipped]))
    stage_params = {**params, "extraction_id": extraction_id, "selection_sha256": selection,
                    "model": model.describe(), "rules_sha256": rules_sha256()}

    def function(db, _subject, run_params):
        return _run(db, CachedModel(model, db), extraction_id, selected, run_params["_run_id"], skipped)

    stage = Stage(STAGE, VERSION, function, stage_params, output_check=output_check, model_id=model.model_id)
    subject = hash_value({"extraction_id": extraction_id, "model_id": model.model_id, "selection": selection})
    return stage, subject, selected, skipped


def _run(db, model, extraction_id: str, selected: list[dict], run_id: str, skipped=()) -> dict:
    drafted = []
    for context in selected:  # every model call happens before any row is written
        drafted.append((context, ground(context, draft(model, context))))
    ordinal = 0
    counts = {"paragraphs": len(selected), "aligned": 0, "rejected": 0, "with_qualifier_flags": 0,
              "with_attribution_flags": 0, "with_context_flags": 0, "with_context_sources": 0,
              "with_unsourced_terms": 0, "model_cache_hits": model.hits, "model_calls": model.misses}
    reasons: dict[str, int] = {}
    skip_reasons: dict[str, int] = {}
    for item in skipped:
        db.execute("INSERT INTO skipped_units (run_id, node_id, reason) VALUES (?,?,?)",
                   (run_id, item["node_id"], item["reason"]))
        skip_reasons[item["reason"]] = skip_reasons.get(item["reason"], 0) + 1
    for context, rows in drafted:
        for row in rows:
            candidate_id = stable_id("candidate", run_id, ordinal)
            db.execute("""INSERT INTO candidates (candidate_id, run_id, extraction_id, node_id, ordinal, claim,
                          status, reject_reason, sentence_ids_json, spans_json, attribution_json, qualifier_flags_json,
                          attribution_flags_json, trace_json, context_flags_json, context_sources_json)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (candidate_id, run_id, extraction_id, context["node_id"], ordinal, row["claim"],
                        row["status"], row["reject_reason"], canonical(row["sentence_ids"]), canonical(row["spans"]),
                        canonical(row["attribution"]), canonical(row["qualifier_flags"]),
                        canonical(row["attribution_flags"]), canonical(row["trace"]), canonical(row["context_flags"]),
                        canonical(row["context_sources"])))
            ordinal += 1
            counts[row["status"]] += 1
            counts["with_qualifier_flags"] += bool(row["qualifier_flags"])
            counts["with_attribution_flags"] += bool(row["attribution_flags"])
            counts["with_context_flags"] += bool(row["context_flags"])
            counts["with_context_sources"] += bool(row["context_sources"].get("terms"))
            counts["with_unsourced_terms"] += bool(row["context_sources"].get("unsourced"))
            if row["reject_reason"]:
                reasons[row["reject_reason"]] = reasons.get(row["reject_reason"], 0) + 1
    counts["model_cache_hits"], counts["model_calls"] = model.hits, model.misses
    if skipped:
        counts["skipped_paragraphs"], counts["skip_reasons"] = len(skipped), skip_reasons
    return {**counts, "reject_reasons": reasons, "output_hash": hash_value(_row_hash_values(db, run_id))}


def run(db, model, extraction_id: str, node_ids=None, params: dict | None = None, *, force: bool = False) -> dict:
    """Run (or reuse) the candidates stage for the given paragraphs (default: every paragraph)."""
    stage, subject, selected, skipped = make_stage(db, model, extraction_id, node_ids, params)
    value = [{key: item[key] for key in ("node_id", "heading_path", "previous", "next", "sentences")}
             for item in selected]
    input_hash = hash_value({"drafted": value, "skipped": skipped} if skipped else value)
    return run_stage(db, stage, subject, input_hash, force=force)


# ---------------------------------------------------------------- reading results
def load(db, run_id: str, *, status: str | None = "aligned") -> list[dict]:
    sql, args = "SELECT * FROM candidates WHERE run_id=?", [run_id]
    if status:
        sql += " AND status=?"
        args.append(status)
    out = []
    for row in db.execute(sql + " ORDER BY ordinal", args):
        out.append({"candidate_id": row["candidate_id"], "node_id": row["node_id"], "claim": row["claim"],
                    "status": row["status"], "reject_reason": row["reject_reason"],
                    "sentence_ids": json.loads(row["sentence_ids_json"]), "spans": json.loads(row["spans_json"]),
                    "attribution": json.loads(row["attribution_json"]),
                    "qualifier_flags": json.loads(row["qualifier_flags_json"]),
                    "attribution_flags": json.loads(row["attribution_flags_json"]),
                    "context_flags": json.loads(row["context_flags_json"]),
                    "context_sources": json.loads(row["context_sources_json"])})
    return out


def skipped_units(db, run_id: str) -> list[dict]:
    """The paragraph units a run's pre-filter skipped, with their reasons."""
    return [{"node_id": row[0], "reason": row[1]} for row in db.execute(
        "SELECT node_id, reason FROM skipped_units WHERE run_id=? ORDER BY node_id", (run_id,))]


def support_run_for(db, run_id: str, support_run: str | None = None) -> str | None:
    """The support run whose scores a candidates run's queue uses.

    A named support run must be a complete support run of this candidates run.
    Without one: the latest complete support run, when every support run of
    this candidates run used the same checker; None when there is none. When
    different checkers have scored the run, the caller must name one, so
    scores never come silently from whichever ran last.
    """
    rows = [row for row in db.execute(
        "SELECT run_id, model_id, params_json FROM runs WHERE stage='support' AND status='complete' "
        "ORDER BY finished_at, rowid") if json.loads(row["params_json"]).get("candidates_run") == run_id]
    if support_run:
        if support_run not in {row["run_id"] for row in rows}:
            raise LookupError("That support run did not score this candidates run, or it is not complete")
        return support_run
    if not rows:
        return None
    checkers = sorted({row["model_id"] for row in rows})
    if len(checkers) > 1:
        raise ValueError(f"{len(checkers)} support checkers scored this candidates run "
                         f"({', '.join(checkers)}); name the support run to use")
    return rows[-1]["run_id"]


def support_scores(db, run_id: str, support_run: str | None = None) -> dict[str, float]:
    chosen = support_run_for(db, run_id, support_run)
    if chosen is None:
        return {}
    return {row[0]: row[1] for row in db.execute(
        """SELECT k.candidate_id, k.score FROM candidate_checks k JOIN candidates c USING(candidate_id)
           WHERE c.run_id=? AND k.check_name='support' AND k.run_id=?""", (run_id, chosen))}


def _review_key(row: dict):
    rules = len(row["qualifier_flags"]) + len(row["attribution_flags"]) + len(row["context_flags"])
    unsourced = len(row["context_sources"].get("unsourced", []))
    return rules, unsourced, -(row["support"] if row["support"] is not None else -1.0)


def queue(db, run_id: str, support_run: str | None = None) -> list[dict]:
    """Aligned candidates in review order: fewest rule flags first, then fewest unsourced words, then
    highest support score.

    The order is advisory. Nothing in the queue is approved.
    """
    scores = support_scores(db, run_id, support_run)
    rows = load(db, run_id)
    for row in rows:
        row["support"] = scores.get(row["candidate_id"])
    rows.sort(key=_review_key)
    for rank, row in enumerate(rows, 1):
        row["queue_rank"] = rank
    return rows


def export(db, run_id: str, support_run: str | None = None) -> dict:
    """The run's aligned candidates in the ``paideia.corpus.candidates/1`` schema the scorer reads."""
    run_row = db.execute("SELECT * FROM runs WHERE run_id=? AND stage=?", (run_id, STAGE)).fetchone()
    if run_row is None:
        raise LookupError("No candidates run with that ID")
    support_run = support_run_for(db, run_id, support_run)
    return {"schema": CANDIDATE_SCHEMA, "method": f"{STAGE}/{VERSION}", "model_id": run_row["model_id"],
            "run_id": run_id, "support_run": support_run, "approved": False,
            "skipped_units": skipped_units(db, run_id),
            "candidates": [{"id": row["candidate_id"], "claim": row["claim"], "node_id": row["node_id"],
                            "spans": [{"sentence_id": span["sentence_id"], "quote": span["quote"]}
                                      for span in row["spans"]],
                            "attribution": row["attribution"]["citations"],
                            "attribution_type": row["attribution"]["type"],
                            "qualifier_flags": row["qualifier_flags"], "attribution_flags": row["attribution_flags"],
                            "context_flags": row["context_flags"],
                            "context_sources": row["context_sources"].get("terms", []),
                            "unsourced_terms": row["context_sources"].get("unsourced", []),
                            "support": row["support"], "queue_rank": row["queue_rank"]}
                           for row in queue(db, run_id, support_run)]}


def export_many(db, run_ids: list[str], support_runs: list[str] | None = None) -> dict:
    """Several runs (e.g. one per chapter) in one candidates file; each run keeps its own queue order.

    A support run applies to the candidates run it scored.
    """
    support_for = {}
    for support_run in support_runs or []:
        row = db.execute("SELECT params_json FROM runs WHERE run_id=? AND stage='support'", (support_run,)).fetchone()
        if row is None:
            raise LookupError("No support run with that ID")
        support_for[json.loads(row[0])["candidates_run"]] = support_run
    parts = [export(db, run_id, support_for.get(run_id)) for run_id in run_ids]
    models = sorted({part["model_id"] for part in parts})
    return {"schema": CANDIDATE_SCHEMA, "method": f"{STAGE}/{VERSION}",
            "model_id": models[0] if len(models) == 1 else models, "runs": list(run_ids),
            "support_runs": [part["support_run"] for part in parts if part["support_run"]], "approved": False,
            "skipped_units": [item for part in parts for item in part["skipped_units"]],
            "candidates": [candidate for part in parts for candidate in part["candidates"]]}


def record_model_selection(db, choice: dict) -> dict:
    """Record a D-028 drafter choice (chosen model ID, rule, per-model scores) as a ``model_selection`` run."""
    if not choice.get("chosen"):
        raise ValueError("A model selection names the chosen model")

    def recorded(_db, _subject, _params):
        return {**choice, "output_hash": hash_value(choice)}

    stage = Stage("model_selection", "1", recorded, {"decision": "D-028"}, model_id=choice["chosen"])
    return run_stage(db, stage, "phase2-drafter", hash_value(choice))
