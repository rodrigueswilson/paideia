"""R3 concept candidates (D-065): span-grounded terms, defining spans, seeds and merge candidates.

Retrieval design section 7.2, in a retrieval store. Steps:

1. ``proposals`` stage (per extraction): the local drafter reads one chunk at a time and lists
   technical terms, each copied as written, with an exact defining quote when the chunk defines
   it. Code aligns every term and quote with the chunk text (``corpus.checks.locate``); a term
   that does not align is rejected, and a quote that does not align or does not contain the
   term is dropped. Rejections are kept with their reason.
2. ``build_concepts`` (whole store): proposals are grouped by a normalized key. A concept
   candidate is created only for a key with at least one aligned defining span (no concept
   without a defining span). Each gets support statistics and its evidence spans.
3. Seeds: reviewed Frameworks concept profiles are imported as ``accepted`` concepts with their
   reviewed definitions and source references (they were reviewed outside this store).
4. Merge candidates: same normalized key as a seed, an abbreviation written beside its long
   form, or embedding similarity of label and definition. Nothing merges automatically.

Under D-042 every machine-made concept, alias and merge stays ``candidate`` until a row in
``decisions`` records a reviewer's decision on its exact revision. This module never writes
``decisions``.
"""

from __future__ import annotations

import json
import re
import unicodedata

from . import checks
from .models import CachedModel
from .runner import Stage, run_stage
from .store import canonical, hash_value, now, stable_id

PROPOSALS_STAGE, PROPOSALS_VERSION = "concept_proposals", "1"
PROPOSAL_PARAMS = {"zones": ["front", "body"], "kinds": ["chunk"], "max_terms": 8, "min_chars": 200}

SCHEMA = """
CREATE TABLE IF NOT EXISTS concept_proposals (
    proposal_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, unit_id TEXT NOT NULL REFERENCES units(unit_id),
    ordinal INTEGER NOT NULL, term TEXT NOT NULL, term_start INTEGER, term_end INTEGER,
    definition TEXT, def_start INTEGER, def_end INTEGER, norm_key TEXT,
    status TEXT NOT NULL CHECK(status IN ('aligned','rejected')), reason TEXT
);
CREATE INDEX IF NOT EXISTS concept_proposals_unit ON concept_proposals(unit_id);
CREATE INDEX IF NOT EXISTS concept_proposals_key ON concept_proposals(norm_key);
CREATE TABLE IF NOT EXISTS concepts (
    concept_id TEXT PRIMARY KEY, pref_label TEXT NOT NULL, lang TEXT NOT NULL DEFAULT 'en',
    scope_note TEXT, norm_key TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('seed','extracted','agent','owner')),
    status TEXT NOT NULL CHECK(status IN ('candidate','accepted','rejected')),
    revision TEXT NOT NULL, stats_json TEXT, seed_refs_json TEXT, run_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concept_aliases (
    alias_id TEXT PRIMARY KEY, concept_id TEXT NOT NULL REFERENCES concepts(concept_id), label TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'en', kind TEXT NOT NULL CHECK(kind IN ('preferred','alternative','hidden')),
    origin TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('candidate','accepted','rejected'))
);
CREATE TABLE IF NOT EXISTS concept_evidence (
    evidence_id TEXT PRIMARY KEY, concept_id TEXT NOT NULL REFERENCES concepts(concept_id),
    unit_id TEXT NOT NULL REFERENCES units(unit_id), char_start INTEGER NOT NULL, char_end INTEGER NOT NULL,
    quote TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('defines','mentions')), proposal_id TEXT
);
CREATE INDEX IF NOT EXISTS concept_evidence_concept ON concept_evidence(concept_id);
CREATE TABLE IF NOT EXISTS concept_merges (
    merge_id TEXT PRIMARY KEY, concept_a TEXT NOT NULL REFERENCES concepts(concept_id),
    concept_b TEXT NOT NULL REFERENCES concepts(concept_id),
    method TEXT NOT NULL CHECK(method IN ('string','abbreviation','embedding')), score REAL,
    status TEXT NOT NULL CHECK(status IN ('candidate','accepted','rejected')), run_id TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY, target_kind TEXT NOT NULL, target_id TEXT NOT NULL, revision TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('accept','reject','merge','defer')), reviewer TEXT NOT NULL,
    rationale TEXT, decided_at TEXT NOT NULL
);
"""

SYSTEM = ("You identify technical concepts in one passage from a research paper or book about second-language "
          "learning, linguistics and language teaching. Work only from the passage. Never add terms or "
          "definitions that are not in it. Answer with JSON only.")

TASK = """List the technical concepts that this passage names or discusses: terms from linguistics, phonetics and \
phonology, grammar, vocabulary, second-language acquisition, bilingualism, language teaching or assessment. \
Every term must appear in this passage, spelled as it is here.

For each concept give:
- "term": the term copied exactly as it is written in the passage, in its shortest complete form;
- "definition": an exact quotation from the passage that says what the term means or refers to, containing the \
term, for example "X is ...", "X refers to ...", "X, that is, ...", "... known as X", "X (...)" or \
"ABBR = long form". A sentence that only uses the term, reports a result about it or measures it is NOT a \
definition: use "" then. Most terms will have "".

Do not list people, places, language names, study or test names, statistics, or everyday words. \
List at most {max_terms} concepts, the most important first; an empty list is fine."""

PROPOSAL_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["concepts"],
    "properties": {"concepts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["term", "definition"],
        "properties": {"term": {"type": "string"}, "definition": {"type": "string"}}}}},
}

_CUE = re.compile(
    r"\b(is|are|was|were)\s+(defined|understood|described|known|seen|used|considered|referred to)\b|"
    r"\b(is|are)\s+(a|an|the|one|any|when|where|what|how)\b|\brefers?\s+to\b|\bmeans?\b|\bdenotes?\b|"
    r"\bdefin(e|es|ed|ition)\b|\b(called|termed|labell?ed|known as|so-called)\b|\bthat is\b|\bi\.\s?e\.|"
    r"\binvolves?\b|\bconsists? (of|in)\b|\boccurs? when\b|\bhappens? when\b|=|:|\(", re.IGNORECASE)
_EDGE = re.compile(r"^[\W_]+|[\W_]+$", re.UNICODE)
_ABBREVIATION = re.compile(r"([A-Za-z][A-Za-z\- ]{3,80}?)\s*\(([A-Z][A-Za-z0-9]{1,9})\)")


def ensure_schema(db) -> None:
    db.executescript(SCHEMA)
    widen_check(db, "concepts", "origin IN ('seed','extracted')", "origin IN ('seed','extracted','agent')")
    widen_check(db, "concepts", "origin IN ('seed','extracted','agent')",
                "origin IN ('seed','extracted','agent','owner')")  # concepts the owner asked for (owner_quotes)


def norm_key(term: str) -> str:
    """Grouping key: case, width, quotes, hyphens and a simple English plural do not matter."""
    text = unicodedata.normalize("NFKC", term).casefold()
    text = _EDGE.sub("", text.replace("’", "'"))
    text = re.sub(r"[\s\-‐-―_/]+", " ", text).strip()
    words = text.split(" ")
    last = words[-1]
    if len(last) > 4 and last.endswith("ies"):
        last = last[:-3] + "y"
    elif len(last) > 3 and last.endswith("s") and not last.endswith(("ss", "us", "is")):
        last = last[:-1]
    return " ".join(words[:-1] + [last])


def definitional(term: str, quote: str) -> bool:
    """A quote counts as defining only if defining wording occurs within 60 characters of the term."""
    at = quote.casefold().find(term.casefold())
    if at < 0:
        return False
    window = quote[max(0, at - 60): at + len(term) + 60]
    return bool(_CUE.search(window))


def units_for(db, extraction_id: str, params: dict) -> list:
    zones, kinds = params["zones"], params["kinds"]
    return db.execute(
        f"""SELECT unit_id, text, search_text FROM units WHERE extraction_id=? AND zone IN ({','.join('?' * len(zones))})
            AND kind IN ({','.join('?' * len(kinds))}) AND length(text) >= ? ORDER BY ordinal""",
        [extraction_id, *zones, *kinds, params["min_chars"]]).fetchall()


def messages(unit, max_terms: int) -> list[dict]:
    context = unit["search_text"][: max(0, len(unit["search_text"]) - len(unit["text"]))].strip()
    body = (f"Section: {context}\n\n" if context else "") + "Passage:\n" + unit["text"]
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": TASK.format(max_terms=max_terms) + "\n\n" + body}]


def ground(text: str, proposals: list[dict]) -> list[dict]:
    """Align each proposed term and definition with the unit text; keep rejections with reasons."""
    rows, seen = [], set()
    for ordinal, item in enumerate(proposals):
        term = " ".join((item.get("term") or "").split())
        row = {"ordinal": ordinal, "term": term, "term_start": None, "term_end": None, "definition": None,
               "def_start": None, "def_end": None, "norm_key": norm_key(term) if term else None,
               "status": "rejected", "reason": None}
        located = checks.locate(term, text) if len(term) >= 2 else None
        if located is None:
            row["reason"] = "term not in text"
        elif row["norm_key"] in seen:
            row["reason"] = "duplicate term"
        else:
            row.update(term_start=located[0], term_end=located[1], status="aligned")
            seen.add(row["norm_key"])
            definition = " ".join((item.get("definition") or "").split())
            if definition:
                at = checks.locate(definition, text)
                if at is None:
                    row["reason"] = "definition not in text"
                elif norm_key(term) not in norm_key(text[at[0]:at[1]]) and \
                        term.casefold() not in text[at[0]:at[1]].casefold():
                    row["reason"] = "definition does not contain term"
                elif at[1] - at[0] <= len(term) + 8:
                    row["reason"] = "definition too short"
                elif not definitional(term, text[at[0]:at[1]]):
                    row["reason"] = "definition has no defining wording"
                else:
                    row.update(definition=text[at[0]:at[1]], def_start=at[0], def_end=at[1])
        rows.append(row)
    return rows


def run_proposals(model):
    """The per-extraction proposals stage. All model calls happen before any row is written."""

    def run(db, extraction_id, params):
        ensure_schema(db)
        units = units_for(db, extraction_id, params)
        drafts = [(unit, model.generate(messages(unit, params["max_terms"]), PROPOSAL_SCHEMA)["concepts"])
                  for unit in units]
        old = [r[0] for r in db.execute("""SELECT p.proposal_id FROM concept_proposals p JOIN units u USING(unit_id)
                                            WHERE u.extraction_id=?""", (extraction_id,))]
        db.executemany("DELETE FROM concept_proposals WHERE proposal_id=?", [(p,) for p in old])
        counts = {"units": len(units), "aligned": 0, "rejected": 0, "with_definition": 0}
        for unit, proposals in drafts:
            for row in ground(unit["text"], proposals[: params["max_terms"]]):
                proposal_id = stable_id(params["_run_id"], unit["unit_id"], row["ordinal"])
                db.execute("INSERT INTO concept_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (proposal_id, params["_run_id"], unit["unit_id"], row["ordinal"], row["term"],
                            row["term_start"], row["term_end"], row["definition"], row["def_start"], row["def_end"],
                            row["norm_key"], row["status"], row["reason"]))
                counts[row["status"]] += 1
                counts["with_definition"] += row["definition"] is not None
        return {**counts, "output_hash": proposals_hash(db, extraction_id)}

    return run


def proposals_hash(db, extraction_id) -> str:
    return hash_value([list(r) for r in db.execute(
        """SELECT p.unit_id, p.ordinal, p.term, p.definition, p.status FROM concept_proposals p
           JOIN units u USING(unit_id) WHERE u.extraction_id=? ORDER BY p.unit_id, p.ordinal""", (extraction_id,))])


def propose(db, model, extraction_ids, params=None, *, force=False) -> list[dict]:
    """Run the proposals stage for each extraction with a cached model."""
    ensure_schema(db)
    params = {**PROPOSAL_PARAMS, **(params or {})}
    cached = CachedModel(model, db)
    results = []
    for extraction_id in extraction_ids:
        input_hash = hash_value([list(r) for r in db.execute(
            "SELECT unit_id, text FROM units WHERE extraction_id=? ORDER BY unit_id", (extraction_id,))])
        stage = Stage(PROPOSALS_STAGE, PROPOSALS_VERSION, run_proposals(cached), params,
                      output_check=proposals_hash, model_id=model.model_id)
        results.append(run_stage(db, stage, extraction_id, input_hash, force=force))
    return results


# ---------------- concepts, seeds and merges ----------------

def widen_check(db, table: str, old: str, new: str) -> bool:
    """Rewrite a table whose CHECK still reads ``old`` so it reads ``new``, keeping every row and index.

    SQLite cannot alter a CHECK constraint, so this is the documented rebuild: create the new table, copy the
    rows, drop the old table and rename. Returns True when the table was rebuilt.
    """
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if row is None or old not in row[0]:
        return False
    indexes = [r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? "
                                        "AND sql IS NOT NULL", (table,))]
    create = re.sub(rf"^CREATE TABLE\s+(\"?){re.escape(table)}\1", f"CREATE TABLE {table}__widen",
                    row[0].replace(old, new), count=1)
    with db:
        db.execute(create)
        db.execute(f"INSERT INTO {table}__widen SELECT * FROM {table}")
        db.execute(f"DROP TABLE {table}")
        db.execute(f"ALTER TABLE {table}__widen RENAME TO {table}")
        for sql in indexes:
            db.execute(sql)
    return True


def _revision(*parts) -> str:
    return hash_value(list(parts))[:16]


def import_seeds(db, profiles: dict, *, origin_label: str = "frameworks") -> int:
    """Import reviewed concept profiles ``{"concepts": {id: label}, "profiles": {id: {...}}}`` as accepted seeds."""
    ensure_schema(db)
    count = 0
    for seed_id, label in profiles["concepts"].items():
        profile = profiles.get("profiles", {}).get(seed_id, {})
        concept_id = f"seed:{origin_label}:{seed_id}"
        refs = [{"item": s.get("item"), "page": s.get("page"), "claim_id": s.get("claim_id")}
                for s in profile.get("definition_sources", [])]
        definition = profile.get("definition")
        db.execute("""INSERT OR REPLACE INTO concepts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (concept_id, label, "en", definition, norm_key(label), "seed", "accepted",
                    _revision(label, definition, refs), canonical({"source": origin_label}), canonical(refs), None, now()))
        db.execute("INSERT OR REPLACE INTO concept_aliases VALUES (?,?,?,?,?,?,?)",
                   (stable_id(concept_id, "alias", label), concept_id, label, "en", "preferred", "seed", "accepted"))
        count += 1
    return count


def build_concepts(db, run_id: str, *, max_mentions: int = 20) -> dict:
    """Group aligned proposals into concept candidates (only keys with a defining span)."""
    ensure_schema(db)
    rows = db.execute("""SELECT p.*, u.text AS unit_text, u.search_text, e.document_id, m.zotero_item_key
                         FROM concept_proposals p JOIN units u USING(unit_id) JOIN extractions e USING(extraction_id)
                         LEFT JOIN source_meta m ON m.document_id = e.document_id
                         WHERE p.status='aligned'""").fetchall()
    groups: dict[str, list] = {}
    for row in rows:
        groups.setdefault(row["norm_key"], []).append(row)
    seeds = {r["norm_key"]: r["concept_id"] for r in db.execute("SELECT concept_id, norm_key FROM concepts WHERE origin='seed'")}
    old = [r[0] for r in db.execute("SELECT concept_id FROM concepts WHERE origin='extracted'")]
    for table, column in (("concept_merges", "concept_a"), ("concept_merges", "concept_b"),
                          ("concept_evidence", "concept_id")):
        db.executemany(f"DELETE FROM {table} WHERE {column}=?", [(c,) for c in old])
    # agent aliases (D-067) belong to the agent import, which a rebuild leaves alone
    db.executemany("DELETE FROM concept_aliases WHERE concept_id=? AND origin != 'agent'", [(c,) for c in old])
    db.executemany("DELETE FROM concepts WHERE concept_id=?", [(c,) for c in old])
    created = {"concepts": 0, "keys": len(groups), "keys_without_definition": 0, "string_merges": 0}
    for key, members in sorted(groups.items()):
        defining = [m for m in members if m["definition"]]
        if not defining:
            created["keys_without_definition"] += 1
            continue
        forms: dict[str, int] = {}
        for m in members:
            forms[m["term"]] = forms.get(m["term"], 0) + 1
        label = max(forms, key=lambda f: (forms[f], f.islower(), -len(f)))
        sources = {m["zotero_item_key"] for m in members}
        stats = {"sources": len(sources), "units": len({m["unit_id"] for m in members}), "mentions": len(members),
                 "definitions": len(defining), "definition_sources": len({m["zotero_item_key"] for m in defining}),
                 "in_heading": any(key in norm_key(m["search_text"][: max(0, len(m["search_text"]) - len(m["unit_text"]))])
                                   for m in members),
                 "source_keys": sorted(k for k in sources if k)}
        concept_id = stable_id("concept", key)
        definition = defining[0]["definition"]
        db.execute("INSERT INTO concepts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (concept_id, label, "en", definition, key, "extracted", "candidate",
                    _revision(label, key, sorted(m["proposal_id"] for m in defining)), canonical(stats), None, run_id,
                    now()))
        created["concepts"] += 1
        for form in forms:
            db.execute("INSERT INTO concept_aliases VALUES (?,?,?,?,?,?,?)",
                       (stable_id(concept_id, "alias", form), concept_id, form, "en",
                        "preferred" if form == label else "alternative", "extracted", "candidate"))
        evidence = defining + [m for m in members if not m["definition"]][:max_mentions]
        for m in evidence:
            role = "defines" if m["definition"] else "mentions"
            start, end = (m["def_start"], m["def_end"]) if role == "defines" else (m["term_start"], m["term_end"])
            db.execute("INSERT INTO concept_evidence VALUES (?,?,?,?,?,?,?,?)",
                       (stable_id(concept_id, m["proposal_id"], role), concept_id, m["unit_id"], start, end,
                        m["unit_text"][start:end], role, m["proposal_id"]))
        if key in seeds:
            _merge(db, seeds[key], concept_id, "string", 1.0, run_id)
            created["string_merges"] += 1
    created["abbreviation_merges"] = abbreviation_merges(db, run_id)
    return created


def _merge(db, a, b, method, score, run_id) -> None:
    a, b = sorted((a, b))
    db.execute("INSERT OR IGNORE INTO concept_merges VALUES (?,?,?,?,?,?,?)",
               (stable_id("merge", a, b, method), a, b, method, score, "candidate", run_id))


def abbreviation_merges(db, run_id) -> int:
    """'long form (ABBR)' in a unit, where both forms are concepts, proposes a merge."""
    by_key = {r["norm_key"]: r["concept_id"] for r in db.execute("SELECT concept_id, norm_key FROM concepts")}
    units = db.execute("""SELECT DISTINCT u.unit_id, u.text FROM concept_evidence ev JOIN units u USING(unit_id)""").fetchall()
    for unit in units:
        for long_form, short in _ABBREVIATION.findall(unit["text"]):
            words = long_form.split()
            initials = "".join(w[0] for w in words[-len(short):] if w).upper() if len(words) >= len(short) else ""
            if not initials or initials != short.upper():
                continue
            long_key = norm_key(" ".join(words[-len(short):]))
            short_key = norm_key(short)
            if long_key in by_key and short_key in by_key and by_key[long_key] != by_key[short_key]:
                _merge(db, by_key[long_key], by_key[short_key], "abbreviation", 1.0, run_id)
    return db.execute("SELECT COUNT(*) FROM concept_merges WHERE method='abbreviation'").fetchone()[0]


def embedding_merges(db, encoder, run_id: str, *, threshold: float = 0.85, top: int = 3) -> int:
    """Propose merges between concepts whose labels embed close together.

    Labels only: concepts defined in one sentence share it, so embedding definitions pairs co-defined terms
    (e.g. two contrasting sound classes). Pairs whose scope notes are the same sentence are skipped for the
    same reason.
    """
    import numpy as np

    rows = db.execute("SELECT concept_id, pref_label, scope_note FROM concepts WHERE status != 'rejected'").fetchall()
    if len(rows) < 2:
        return 0
    vectors = np.asarray(encoder.encode([r["pref_label"] for r in rows]))
    similarity = vectors @ vectors.T
    np.fill_diagonal(similarity, -1)
    nearest = [set(int(j) for j in np.argsort(-similarity[i])[:top]) for i in range(len(rows))]
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if similarity[i, j] >= threshold and (j in nearest[i] or i in nearest[j]) \
                    and rows[i]["scope_note"] != rows[j]["scope_note"]:
                _merge(db, rows[i]["concept_id"], rows[j]["concept_id"], "embedding",
                       round(float(similarity[i, j]), 4), run_id)
    return db.execute("SELECT COUNT(*) FROM concept_merges WHERE method='embedding'").fetchone()[0]
