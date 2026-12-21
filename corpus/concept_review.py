"""Concept review (D-042): the reviewer's accept, reject, defer and merge decisions on R3 concept candidates.

Every machine-made concept, definition and merge stays ``candidate`` until a ``decisions`` row records a reviewer's
decision on its exact revision. This module is the only writer of those rows for concepts. It never changes the
candidate rows themselves (``concepts``, ``concept_definitions``, ``concept_merges``): a concept's review state is
derived from its latest decision, and a decision on an older revision no longer counts once the candidate changes.

Targets and the decisions each allows:

- ``concept``: ``accept`` (needs at least one accepted definition), ``reject`` (needs a reason code), ``defer``;
  revision = ``concepts.revision``.
- ``concept_definition``: ``accept`` or ``reject``; revision = a hash of the unit, offsets, quote and strength.
- ``concept_merge``: ``merge`` (names the concept to keep), ``reject`` or ``defer``; revision = a hash of the pair,
  the method and both concepts' revisions. Only "same" verdicts and alias proposals are queued.

``decisions.detail_json`` (added here when missing) holds the reject reason, the kept concept of a merge and the
seconds between showing an item and deciding on it.
"""

from __future__ import annotations

from datetime import datetime
import json

from . import page_breaks
from .concepts import _revision
from .quote_pages import page_label, quote_pages
from .store import now, stable_id

ALLOWED = {"concept": {"accept", "reject", "defer"}, "concept_definition": {"accept", "reject"},
           "concept_merge": {"merge", "reject", "defer"}}
STATE = {"accept": "accepted", "reject": "rejected", "defer": "deferred", "merge": "merged"}
REJECT_REASONS = {
    "not_a_concept": "Not a technical concept",
    "too_generic": "Label too generic or needs a qualifier",
    "study_specific": "Study-specific variable, group or task",
    "no_definition": "No real definition among the quotes",
    "other": "Other (say why in the rationale)",
}
MERGE_SCOPE = "(v.relation='same' OR (v.relation IS NULL AND m.method IN ('string','abbreviation')))"

DECISIONS = """
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY, target_kind TEXT NOT NULL, target_id TEXT NOT NULL, revision TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('accept','reject','merge','defer')), reviewer TEXT NOT NULL,
    rationale TEXT, decided_at TEXT NOT NULL
)"""


# D-071: when a rebuild of retrieval units moves a definition without changing its text, the migration records
# that the decision on the old revision carries over to the new one. The decision row is never rewritten.
CARRYOVERS = """
CREATE TABLE IF NOT EXISTS decision_carryovers (
    decision_id TEXT NOT NULL REFERENCES decisions(decision_id), target_kind TEXT NOT NULL, target_id TEXT NOT NULL,
    from_revision TEXT NOT NULL, to_revision TEXT NOT NULL, reason TEXT NOT NULL, carried_by TEXT NOT NULL,
    carried_at TEXT NOT NULL, PRIMARY KEY(decision_id, to_revision)
)"""


def ensure_schema(db) -> None:
    db.execute(DECISIONS)
    db.execute(CARRYOVERS)
    if "detail_json" not in {r[1] for r in db.execute("PRAGMA table_info(decisions)")}:
        db.execute("ALTER TABLE decisions ADD COLUMN detail_json TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS idx_decisions_target ON decisions(target_kind, target_id, decided_at)")


def latest(db, kind: str) -> dict[str, dict]:
    """The latest decision per target of one kind."""
    out = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decisions'").fetchone() is None:
        return out
    for row in db.execute("""SELECT target_id, revision, decision, reviewer, rationale, decided_at, decision_id
                             FROM decisions WHERE target_kind=? ORDER BY decided_at, rowid""", (kind,)):
        out[row[0]] = dict(zip(("target_id", "revision", "decision", "reviewer", "rationale", "decided_at",
                                "decision_id"), row))
    carried = _carryovers(db, kind)
    for decision in out.values():
        _attach_carried(decision, carried.get(decision["decision_id"], []))
    return out


def _carryovers(db, kind: str, decision_id: str | None = None) -> dict[str, list[tuple[str, str, str]]]:
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_carryovers'").fetchone() is None:
        return {}
    sql = "SELECT decision_id, from_revision, to_revision, reason FROM decision_carryovers WHERE target_kind=?"
    args = [kind]
    if decision_id is not None:
        sql += " AND decision_id=?"
        args.append(decision_id)
    out: dict[str, list] = {}
    for row in db.execute(sql + " ORDER BY carried_at, rowid", args):
        out.setdefault(row[0], []).append(row[1:])
    return out


def _attach_carried(decision: dict, carried: list[tuple[str, str, str]]) -> None:
    """Add ``revisions``, every revision the decision counts on: its own and those reached by carry-overs from it
    (a chain, when units were rebuilt more than once), and ``carried``, the reason of each step, in order."""
    revisions, reasons, grew = {decision["revision"]}, [], True
    while grew:
        grew = False
        for from_revision, to_revision, reason in carried:
            if from_revision in revisions and to_revision not in revisions:
                revisions.add(to_revision)
                reasons.append(reason)
                grew = True
    decision["revisions"] = revisions
    decision["carried"] = reasons


def _latest_one(db, kind: str, target_id: str) -> dict | None:
    row = db.execute("""SELECT revision, decision, rationale, detail_json, decision_id FROM decisions
                        WHERE target_kind=? AND target_id=? ORDER BY decided_at DESC, rowid DESC LIMIT 1""",
                     (kind, target_id)).fetchone()
    if not row:
        return None
    decision = dict(zip(("revision", "decision", "rationale", "detail_json", "decision_id"), row))
    _attach_carried(decision, _carryovers(db, kind, decision["decision_id"]).get(decision["decision_id"], []))
    return decision


def repeats(db, kind: str, target_id: str, revision: str, decision: str, rationale: str = "",
            detail: dict | None = None) -> bool:
    """True when the latest decision on this target already says the same thing on the same revision.

    Saving a page twice, or a double click, would otherwise add identical rows. A different rationale, reject reason
    or kept concept is a new decision and is recorded.
    """
    if current_revision(db, kind, target_id) != revision:
        return False  # let decide() refuse the stale revision
    last = _latest_one(db, kind, target_id)
    if last is None or revision not in last["revisions"] or last["decision"] != decision:
        return False
    if (last["rationale"] or "") != rationale.strip():
        return False
    meaning = lambda d: {k: v for k, v in (d or {}).items() if k != "elapsed_s"}
    return meaning(json.loads(last["detail_json"]) if last["detail_json"] else None) == meaning(detail)


def state(decision: dict | None, revision: str) -> str:
    if decision is None:
        return "candidate"
    if revision not in decision.get("revisions", {decision["revision"]}):
        return "candidate"  # decided on an older revision; the candidate changed since
    return STATE[decision["decision"]]


def carried(decision: dict | None, revision: str) -> list[str]:
    """Why a decision counts on this revision though it was made on another (D-071 carry-overs), else []."""
    if decision is None or decision["revision"] == revision or revision not in decision.get("revisions", ()):
        return []
    return decision.get("carried", [])


def definition_revision(d) -> str:
    end = d.get("end")  # D-070: where a quote ends when that is in a later unit
    if end:
        return _revision("concept_definition", d["unit_id"], d["char_start"], d["char_end"], d["quote"], d["strength"],
                         end[0], end[1])
    return _revision("concept_definition", d["unit_id"], d["char_start"], d["char_end"], d["quote"], d["strength"])


def merge_revision(m) -> str:
    return _revision("concept_merge", m["merge_id"], m["concept_a"], m["rev_a"], m["concept_b"], m["rev_b"], m["method"])


def concept_queue(db) -> list[dict]:
    """Concepts with at least one definition: open ones first, then by sources, full definitions and label."""
    rows = db.execute("""SELECT c.concept_id, c.pref_label, c.revision, c.origin, COUNT(d.definition_id) AS n_defs,
                                SUM(d.strength='defines') AS n_defines, COUNT(DISTINCT m.zotero_item_key) AS n_sources
                         FROM concepts c JOIN concept_definitions d USING(concept_id)
                         JOIN units u ON u.unit_id=d.unit_id JOIN extractions e ON e.extraction_id=u.extraction_id
                         LEFT JOIN source_meta m ON m.document_id=e.document_id
                         GROUP BY c.concept_id""").fetchall()
    decided = latest(db, "concept")
    out = []
    for r in rows:
        item = dict(r)
        item["status"] = state(decided.get(r["concept_id"]), r["revision"])
        out.append(item)
    out.sort(key=lambda c: (c["status"] != "candidate", -c["n_sources"], -c["n_defines"], c["pref_label"].lower()))
    return out


def _definitions(db, concept_id: str) -> list[dict]:
    rows = db.execute("""SELECT d.definition_id, d.unit_id, d.char_start, d.char_end, d.quote, d.strength, d.origin,
                                m.zotero_item_key AS source, m.title, m.year, e.document_id, doc.page_count
                         FROM concept_definitions d JOIN units u ON u.unit_id=d.unit_id
                         JOIN extractions e ON e.extraction_id=u.extraction_id
                         LEFT JOIN documents doc ON doc.document_id=e.document_id
                         LEFT JOIN source_meta m ON m.document_id=e.document_id
                         WHERE d.concept_id=? ORDER BY d.strength='defines' DESC, m.year, d.definition_id""",
                      (concept_id,)).fetchall()
    decided = latest(db, "concept_definition")
    out = []
    for r in rows:
        d = dict(r)
        d["end"] = page_breaks.definition_end(db, d["definition_id"])
        d["revision"] = definition_revision(d)
        d["status"] = state(decided.get(d["definition_id"]), d["revision"])
        d["carried"] = carried(decided.get(d["definition_id"]), d["revision"])
        out.append(d)
    return out


def grouped_definitions(db, concept_id: str) -> list[dict]:
    """One entry per quote: the local pipeline and the agent often found the same span in one source.

    Entries from one source merge when their quotes are equal or one contains the other; the stronger, then longer,
    quote is shown, and a decision on the entry is recorded for every definition in it.
    """
    groups: list[dict] = []
    for d in _definitions(db, concept_id):
        twin = next((g for g in groups if g["source"] == d["source"] and g["document_id"] == d["document_id"]
                     and (g["quote"] in d["quote"] or d["quote"] in g["quote"])), None)
        if twin is None:
            groups.append({**d, "members": [d]})
            continue
        twin["members"].append(d)
        if ((d["strength"] == "defines", len(d["quote"])) > (twin["strength"] == "defines", len(twin["quote"]))):
            twin.update({k: v for k, v in d.items() if k not in ("members", "definition_id", "revision", "status",
                                                                 "carried")})
    for g in groups:
        g["carried"] = sorted({reason for m in g["members"] for reason in m.get("carried", [])})
        g["found_by"] = sorted({m["origin"] for m in g["members"]})
        states = {m["status"] for m in g["members"]}
        g["status"] = states.pop() if len(states) == 1 else "mixed"
        g["page"] = page_label(db, g["unit_id"], g["char_start"], g["char_end"])
        found = quote_pages(db, g["unit_id"], g["char_start"], g["char_end"])
        g["pdf_page"] = found[1][0] if found and found[1] else None
        reader, skipped = page_breaks.span_quote(db, g["unit_id"], g["char_start"], g["char_end"], g.get("end"),
                                                g["quote"])
        g["skipped"] = skipped if skipped and g["quote"] == reader else []  # D-070: left out at a page break or join
    return groups


def concept_detail(db, concept_id: str) -> dict | None:
    row = db.execute("SELECT concept_id, pref_label, revision, origin, scope_note FROM concepts WHERE concept_id=?",
                     (concept_id,)).fetchone()
    if row is None:
        return None
    concept = dict(row)
    concept["status"] = state(latest(db, "concept").get(concept_id), concept["revision"])
    seen = {concept["pref_label"].casefold()}
    concept["aliases"] = []
    for (label,) in db.execute("SELECT DISTINCT label FROM concept_aliases WHERE concept_id=? ORDER BY label",
                               (concept_id,)):
        if label.casefold() not in seen:  # case variants of one label add nothing
            seen.add(label.casefold())
            concept["aliases"].append(label)
    concept["definitions"] = grouped_definitions(db, concept_id)
    concept["merges"] = [m for m in merge_queue(db) if concept_id in (m["concept_a"], m["concept_b"])]
    return concept


def merge_queue(db) -> list[dict]:
    rows = db.execute(f"""SELECT m.merge_id, m.concept_a, m.concept_b, m.method, m.score, v.relation,
                                 a.pref_label AS label_a, a.revision AS rev_a, b.pref_label AS label_b, b.revision AS rev_b
                          FROM concept_merges m LEFT JOIN concept_merge_verdicts v USING(merge_id)
                          JOIN concepts a ON a.concept_id=m.concept_a JOIN concepts b ON b.concept_id=m.concept_b
                          WHERE {MERGE_SCOPE}""").fetchall()
    decided = latest(db, "concept_merge")
    out = []
    for r in rows:
        m = dict(r)
        m["revision"] = merge_revision(m)
        m["status"] = state(decided.get(m["merge_id"]), m["revision"])
        out.append(m)
    out.sort(key=lambda m: (m["status"] != "candidate", m["relation"] != "same", m["label_a"].lower()))
    return out


def current_revision(db, kind: str, target_id: str) -> str | None:
    if kind == "concept":
        row = db.execute("SELECT revision FROM concepts WHERE concept_id=?", (target_id,)).fetchone()
        return row[0] if row else None
    if kind == "concept_definition":
        row = db.execute("""SELECT unit_id, char_start, char_end, quote, strength FROM concept_definitions
                            WHERE definition_id=?""", (target_id,)).fetchone()
        if row is None:
            return None
        d = dict(zip(("unit_id", "char_start", "char_end", "quote", "strength"), row))
        return definition_revision({**d, "end": page_breaks.definition_end(db, target_id)})
    if kind == "concept_merge":
        row = db.execute("""SELECT m.merge_id, m.concept_a, m.concept_b, m.method, a.revision, b.revision
                            FROM concept_merges m JOIN concepts a ON a.concept_id=m.concept_a
                            JOIN concepts b ON b.concept_id=m.concept_b WHERE m.merge_id=?""", (target_id,)).fetchone()
        if row is None:
            return None
        keys = ("merge_id", "concept_a", "concept_b", "method", "rev_a", "rev_b")
        return merge_revision(dict(zip(keys, row)))
    raise ValueError(f"Unknown target kind {kind!r}")


def decide(db, *, kind: str, target_id: str, revision: str, decision: str, reviewer: str,
           rationale: str = "", detail: dict | None = None, at: str | None = None) -> str:
    """Record one decision on the exact revision shown; refuse a stale or invalid one."""
    if decision not in ALLOWED.get(kind, ()):
        raise ValueError(f"{decision!r} is not a decision for a {kind}")
    if not reviewer.strip():
        raise ValueError("Name the reviewer")
    current = current_revision(db, kind, target_id)
    if current is None:
        raise ValueError(f"The {kind} no longer exists")
    if current != revision:
        raise ValueError(f"The {kind} changed after it was shown; reload it and decide again")
    at = at or now()
    decision_id = stable_id("decision", kind, target_id, revision, decision, reviewer.strip(), at)
    db.execute("""INSERT INTO decisions (decision_id, target_kind, target_id, revision, decision, reviewer, rationale,
                                         decided_at, detail_json) VALUES (?,?,?,?,?,?,?,?,?)""",
               (decision_id, kind, target_id, revision, decision, reviewer.strip(), rationale.strip() or None, at,
                json.dumps(detail, sort_keys=True) if detail else None))
    return decision_id


def _elapsed(shown_at: str | None, at: str) -> float | None:
    try:
        return round((datetime.fromisoformat(at) - datetime.fromisoformat(shown_at)).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


def review_concept(db, *, concept_id: str, revision: str, decision: str | None, definitions: dict[str, tuple[str, str]],
                   reviewer: str, rationale: str = "", reason: str = "", shown_at: str | None = None) -> list[str]:
    """Record definition decisions ``{definition_id: (decision, revision)}`` and the concept decision, all or none.

    ``decision`` may be None to record only definition decisions. Accepting the concept needs at least one of its
    definitions accepted on its current revision, in this call or earlier. A decision that repeats the latest one on
    the same revision is not recorded again, so the returned ids can be fewer than the choices, or none.
    """
    at = now()
    ids = []
    with db:
        for definition_id, (choice, def_revision) in sorted(definitions.items()):
            owner = db.execute("SELECT concept_id FROM concept_definitions WHERE definition_id=?",
                               (definition_id,)).fetchone()
            if owner is None or owner[0] != concept_id:
                raise ValueError("A definition does not belong to this concept")
            if repeats(db, "concept_definition", definition_id, def_revision, choice):
                continue
            ids.append(decide(db, kind="concept_definition", target_id=definition_id, revision=def_revision,
                              decision=choice, reviewer=reviewer, at=at))
        if decision is None:
            if not definitions:
                raise ValueError("Choose a decision for the concept or for at least one definition")
            return ids
        detail = {"elapsed_s": _elapsed(shown_at, at)}
        if decision == "accept":
            accepted = [d for d in _definitions(db, concept_id) if d["status"] == "accepted"]
            if not accepted:
                raise ValueError("Accept at least one definition before accepting the concept")
        if decision == "reject":
            if reason not in REJECT_REASONS:
                raise ValueError("Choose a reason for rejecting the concept")
            if reason == "other" and not rationale.strip():
                raise ValueError("Say why in the rationale")
            detail["reason"] = reason
        if not repeats(db, "concept", concept_id, revision, decision, rationale, detail):
            ids.append(decide(db, kind="concept", target_id=concept_id, revision=revision, decision=decision,
                              reviewer=reviewer, rationale=rationale, detail=detail, at=at))
    return ids


def review_merge(db, *, merge_id: str, revision: str, decision: str, reviewer: str, keep: str = "",
                 rationale: str = "", shown_at: str | None = None) -> str:
    """Record a merge decision; ``merge`` must name the concept to keep. Nothing is merged in the candidate rows.

    Returns the new decision id, or "" when the decision repeats the latest one on the same revision.
    """
    at = now()
    pair = db.execute("SELECT concept_a, concept_b FROM concept_merges WHERE merge_id=?", (merge_id,)).fetchone()
    if pair is None:
        raise ValueError("The merge proposal no longer exists")
    detail = {"elapsed_s": _elapsed(shown_at, at)}
    if decision == "merge":
        if keep not in tuple(pair):
            raise ValueError("Choose which concept to keep")
        detail["keep"] = keep
    with db:
        if repeats(db, "concept_merge", merge_id, revision, decision, rationale, detail):
            return ""
        return decide(db, kind="concept_merge", target_id=merge_id, revision=revision, decision=decision,
                      reviewer=reviewer, rationale=rationale, detail=detail, at=at)


def progress(db) -> dict:
    concepts, merges = concept_queue(db), merge_queue(db)
    count = lambda items: {s: sum(1 for i in items if i["status"] == s)
                           for s in ("candidate", "accepted", "rejected", "deferred", "merged")}
    return {"concepts": count(concepts), "merges": count(merges)}
