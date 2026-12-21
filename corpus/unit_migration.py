"""Rebuild retrieval units at a new units stage version and carry stored spans to the new units (D-071).

Units are derived rows, but concept quotes (``concept_definitions`` and ``concept_definition_ends``), concept
evidence, concept proposals and, through definition revisions, review decisions point at them by ``unit_id`` and
character offsets. A rebuild that changes unit text or boundaries (D-071's page joins) therefore needs this
migration; ``store.connect`` turns foreign keys on, so the units stage cannot simply be rerun under such rows.

The migration works in one transaction, with foreign keys deferred:

1. It records every stored span and the text it stands for (``page_breaks.span_quote`` for definitions, the unit
   slice, or the reader text across a page break, for the others), and each definition's current revision.
2. It rebuilds the units of every extraction with the current ``retrieval.run_units`` and records a units run, as
   ``retrieval.build`` would, so later builds reuse it. Embeddings of units whose ID and search text are unchanged
   are kept; the others must be embedded again.
3. It maps each span through node coordinates (node ID and offset in the node's verbatim text, which never
   changes) to the new units, and re-checks it: the new span must stand for the same text, up to whitespace. A
   span that maps but no longer stands for the same text, or whose ends land in units no page join links, is
   reported as lost and left as it was. Nothing is guessed.
4. Decisions are never written. A definition's revision includes its unit and offsets, so a decision on a moved
   definition no longer matches it and the definition shows as a candidate again; the report lists each one.
   Concept revisions are stored strings and are not recomputed here.

Without ``--commit`` the transaction is rolled back. With it, nothing is committed if a foreign key is broken.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from . import ipa_remap, page_breaks, retrieval
from .runner import Stage
from .store import canonical, connect, hash_value, now, stable_id


def _ws(text: str) -> str:
    return " ".join((text or "").split())


def _unit_map(db) -> dict[str, list[tuple[int, int, str, int]]]:
    """For every chunk unit, its node pieces: ``(unit_start, unit_end, node_id, node_start)``."""
    texts: dict[str, str] = {}
    out = {}
    for unit_id, text, node_ids in db.execute("SELECT unit_id, text, node_ids_json FROM units WHERE kind='chunk'"):
        pieces, cursor = [], 0
        for span in json.loads(node_ids or "[]"):
            if span.get("start") is None:
                continue
            if span["node_id"] not in texts:
                texts[span["node_id"]] = db.execute("SELECT text FROM nodes WHERE node_id=?",
                                                    (span["node_id"],)).fetchone()[0] or ""
            node_text = texts[span["node_id"]]
            piece = node_text[span["start"]:span["end"]]
            pos = text.find(piece, cursor) if piece else -1
            if pos < 0:
                continue
            cursor = pos + len(piece)
            pieces.append((pos, cursor, span["node_id"], span["start"]))
        out[unit_id] = pieces
    return out


def _to_node(unit_map, unit_id, offset):
    for start, end, node_id, node_start in unit_map.get(unit_id, ()):
        if start <= offset < end:
            return node_id, node_start + offset - start
    return None


def _node_index(unit_map) -> dict[str, list[tuple[int, int, str, int]]]:
    index: dict[str, list] = {}
    for unit_id, pieces in unit_map.items():
        for start, end, node_id, node_start in pieces:
            index.setdefault(node_id, []).append((node_start, node_start + end - start, unit_id, start))
    return index


def _from_node(index, point):
    if point is None:
        return None
    node_id, offset = point
    for node_start, node_end, unit_id, unit_start in index.get(node_id, ()):
        if node_start <= offset < node_end:
            return unit_id, unit_start + offset - node_start
    return None


def _map_span(old_map, index, unit_id, start, end, end_unit=None, first_end=None):
    """The new ``((unit, start), (unit, end))`` of a stored span, through node coordinates, or a reason.

    A span may open or close on text no node holds (a list marker the serializer added, or a table, which units
    keep without node offsets). Its ends are then mapped from the nearest characters a node holds, inside the
    span first, else just outside it in the same unit, at the same distance. Callers re-check the text."""
    def point(unit, offsets):
        for offset in offsets:
            mapped = _from_node(index, _to_node(old_map, unit, offset))
            if mapped is not None:
                return mapped, offset
        return None, None

    def nearest(unit, at):
        size = max((end for _, end, _, _ in old_map.get(unit, ())), default=0)
        found = point(unit, range(at - 1, -1, -1))
        return found if found[0] is not None else point(unit, range(at, size))

    last_unit = end_unit or unit_id
    first, at = point(unit_id, range(start, end if end_unit is None else first_end))
    if first is None:
        first, at = nearest(unit_id, start)
    last, at_end = point(last_unit, range(end - 1, -1 if end_unit else start - 1, -1))
    if last is None:
        last, at_end = nearest(last_unit, end)
    if first is None or last is None:
        return None, "offsets are in text that no new unit holds"
    return ((first[0], first[1] - (at - start)), (last[0], last[1] + 1 + (end - 1 - at_end))), None


def _new_definition_span(db, first, last):
    """A definition span in the new units from its mapped start and end: one unit, or two linked by a page join."""
    (unit_a, start), (unit_b, end) = first, last
    if unit_a == unit_b:
        return (unit_a, start, end, None) if start < end else None
    extraction = db.execute("SELECT extraction_id FROM units WHERE unit_id=?", (unit_a,)).fetchone()[0]
    for join in page_breaks.joins(db, extraction):
        if (join["from_unit"] == unit_a and join["to_unit"] == unit_b and start < join["from_end"]
                and join["to_start"] < end):
            return unit_a, start, join["from_end"], (unit_b, end)
    return None


def _reader(db, unit_id, start, end):
    return page_breaks.stored_quote(db, unit_id, start, end)[0]


def snapshot(db) -> dict:
    from .concept_review import current_revision

    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    snap = {"definitions": [], "evidence": [], "proposals": [], "decisions": [],
            "unit_texts": dict(db.execute("SELECT unit_id, text FROM units").fetchall()),
            "unit_rows": {row[0]: tuple(row[1:]) for row in db.execute(
                "SELECT unit_id, extraction_id, kind, text FROM units")},
            "unit_nodes": {row[0]: {span["node_id"] for span in json.loads(row[1] or "[]")} for row in db.execute(
                "SELECT unit_id, node_ids_json FROM units")}}
    if "concept_definitions" in tables:
        for row in db.execute("""SELECT definition_id, concept_id, unit_id, char_start, char_end, quote, origin
                                 FROM concept_definitions ORDER BY definition_id""").fetchall():
            d = dict(zip(("definition_id", "concept_id", "unit_id", "char_start", "char_end", "quote", "origin"), row))
            d["end"] = page_breaks.definition_end(db, d["definition_id"])
            d["reader"] = page_breaks.span_quote(db, d["unit_id"], d["char_start"], d["char_end"], d["end"])[0]
            d["revision"] = current_revision(db, "concept_definition", d["definition_id"])
            snap["definitions"].append(d)
    if "concept_evidence" in tables:
        for row in db.execute("SELECT evidence_id, unit_id, char_start, char_end, quote FROM concept_evidence "
                              "ORDER BY evidence_id").fetchall():
            e = dict(zip(("evidence_id", "unit_id", "char_start", "char_end", "quote"), row))
            e["reader"] = _reader(db, e["unit_id"], e["char_start"], e["char_end"])
            snap["evidence"].append(e)
    if "concept_proposals" in tables:
        for row in db.execute("""SELECT proposal_id, unit_id, term_start, term_end, def_start, def_end
                                 FROM concept_proposals ORDER BY proposal_id""").fetchall():
            p = dict(zip(("proposal_id", "unit_id", "term_start", "term_end", "def_start", "def_end"), row))
            text = db.execute("SELECT text FROM units WHERE unit_id=?", (p["unit_id"],)).fetchone()[0]
            p["term_text"] = text[p["term_start"]:p["term_end"]] if p["term_start"] is not None else None
            p["def_text"] = text[p["def_start"]:p["def_end"]] if p["def_start"] is not None else None
            snap["proposals"].append(p)
    if "decisions" in tables:
        for row in db.execute("""SELECT decision_id, target_kind, target_id, revision, decision, reviewer, decided_at
                                 FROM decisions ORDER BY decided_at, rowid""").fetchall():
            snap["decisions"].append(dict(zip(("decision_id", "target_kind", "target_id", "revision", "decision",
                                               "reviewer", "decided_at"), row)))
    return snap


def _units_stage(load_document, remap):
    return Stage(retrieval.UNITS_STAGE, retrieval.UNITS_VERSION, retrieval.run_units(load_document, remap),
                 dict(retrieval.UNIT_PARAMS), retrieval.units_hash)


def rebuild_units(db, load_document, remap, report) -> None:
    """Rebuild every extraction's units inside the open transaction and record a units run for each."""
    stage = _units_stage(load_document, remap)
    method = stage.method_hash()
    kept_embeddings = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embeddings'").fetchone():
        kept_embeddings = db.execute("""SELECT u.extraction_id, e.model_key, e.vector, u.search_text
                                        FROM embeddings e JOIN units u USING(unit_id)""").fetchall()
    extractions = [row[0] for row in db.execute("""SELECT DISTINCT u.extraction_id, d.zotero_item_key
                       FROM units u JOIN extractions e USING(extraction_id) JOIN documents d USING(document_id)
                       ORDER BY d.zotero_item_key""")]
    keys = dict(db.execute("""SELECT e.extraction_id, d.zotero_item_key FROM extractions e
                              JOIN documents d USING(document_id)""").fetchall())
    old_units = {row[0]: row[1] for row in db.execute("SELECT unit_id, extraction_id FROM units")}
    for extraction_id in extractions:
        table = ipa_remap.table_for(remap, keys[extraction_id])
        input_hash = hash_value({"zones": retrieval.zones_hash(db, extraction_id), "remap": ipa_remap.digest(table)})
        started = now()
        run_id = stable_id("run", stage.name, extraction_id, input_hash, method, started)
        summary = stage.function(db, extraction_id, {**stage.params, "_run_id": run_id})
        output_hash = summary.pop("output_hash")
        db.execute("""INSERT INTO runs (run_id, stage, subject, input_hash, method_hash, model_id, params_json, status,
                      started_at, finished_at, duration_ms, output_hash, summary_json)
                      VALUES (?,?,?,?,?,NULL,?,'complete',?,?,0,?,?)""",
                   (run_id, stage.name, extraction_id, input_hash, method, canonical(stage.params), started, now(),
                    output_hash, canonical({**summary, "migration": "D-071"})))
        new_ids = {row[0] for row in db.execute("SELECT unit_id FROM units WHERE extraction_id=?", (extraction_id,))}
        old_ids = {u for u, e in old_units.items() if e == extraction_id}
        report["extractions"].append({"key": keys[extraction_id], "units_before": len(old_ids),
                                      "units_after": len(new_ids), "kept": len(old_ids & new_ids),
                                      "removed": len(old_ids - new_ids), "added": len(new_ids - old_ids),
                                      "page_joins": summary.get("page_joins", 0),
                                      "page_joins_split": summary.get("page_joins_split", 0),
                                      "page_joins_one_unit": summary.get("page_joins_one_unit", 0),
                                      "page_joins_kept": summary.get("page_joins_kept", {})})
    # an embedding is of the unit's search text: a unit whose ID changed only because its ordinal shifted keeps it
    vectors: dict[tuple[str, str], list] = {}
    for extraction_id, model_key, vector, search_text in kept_embeddings:
        vectors.setdefault((extraction_id, search_text), []).append((model_key, vector))
    restored = 0
    for unit_id, extraction_id, search_text in db.execute(
            "SELECT unit_id, extraction_id, search_text FROM units").fetchall():
        for model_key, vector in vectors.get((extraction_id, search_text), ()):
            restored += db.execute("INSERT OR IGNORE INTO embeddings VALUES (?,?,?)",
                                   (unit_id, model_key, vector)).rowcount
    has_embeddings = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embeddings'").fetchone()
    report["embeddings"] = {"before": len(kept_embeddings), "kept": restored,
                            "to_embed": db.execute("""SELECT COUNT(*) FROM units u WHERE NOT EXISTS
                                (SELECT 1 FROM embeddings e WHERE e.unit_id=u.unit_id)""").fetchone()[0]
                            if has_embeddings else 0}


CARRY_REASON = "D-071 unit migration: the quote moved to rebuilt units with the same text and strength"


def remap_spans(db, snap, old_map, report, carry_decisions: bool = False) -> None:
    """Move every stored span to the new units where it stands for the same text; report the rest."""
    from .concept_review import current_revision

    new_map = _unit_map(db)
    index = _node_index(new_map)
    page_breaks.clear_cache()
    new_texts = dict(db.execute("SELECT unit_id, text FROM units").fetchall())
    # a unit whose text is unchanged but whose ordinal shifted gets a new ID: same text, same offsets
    by_text: dict[tuple, list[str]] = {}
    for unit_id, extraction_id, kind, text in db.execute("SELECT unit_id, extraction_id, kind, text FROM units"):
        by_text.setdefault((extraction_id, kind, text), []).append(unit_id)
    old_by_text: dict[tuple, int] = {}
    for unit_id, (extraction_id, kind, text) in snap["unit_rows"].items():
        old_by_text[(extraction_id, kind, text)] = old_by_text.get((extraction_id, kind, text), 0) + 1

    def same(unit):
        """The new unit with this old unit's text (itself when kept), or None."""
        if unit in new_texts and new_texts[unit] == snap["unit_texts"].get(unit):
            return unit
        key = snap["unit_rows"].get(unit)
        found = by_text.get(key, []) if key else []
        return found[0] if len(found) == 1 and old_by_text.get(key) == 1 else None

    def kept(*units):
        return all(u is None or same(u) == u for u in units)

    holders: dict[str, set] = {}
    for unit_id, node_ids in db.execute("SELECT unit_id, node_ids_json FROM units"):
        for span in json.loads(node_ids or "[]"):
            holders.setdefault(span["node_id"], set()).add(unit_id)

    def search(unit, text, start=None, end=None):
        """Last resort for text no node offset reaches (a table): the one verbatim occurrence of the span's text in
        the new units that hold any of the old unit's nodes, with as much of its old context around it as makes
        it the only one; or None."""
        if not text:
            return None
        candidates = sorted({u for n in snap["unit_nodes"].get(unit, ()) for u in holders.get(n, ())})
        old_text = snap["unit_texts"].get(unit, "")
        for width in (0, 20, 60, 160):
            if width and start is None:
                break
            before = old_text[max(0, start - width):start] if width else ""
            after = old_text[end:end + width] if width else ""
            needle = before + text + after if width else text
            if width and old_text[max(0, start - width):end + width] != needle:
                break  # the span's text is not its plain slice (a page break): no context to add
            found = []
            for candidate in candidates:
                body = new_texts[candidate]
                at = body.find(needle)
                while at >= 0:
                    found.append((candidate, at + len(before), at + len(before) + len(text)))
                    at = body.find(needle, at + 1)
            if len(found) == 1:
                return found[0]
            if not found:
                return None
        return None

    out = report["spans"]
    out.update({"definitions": {"unchanged": 0, "moved": 0, "lost": []},
                "evidence": {"unchanged": 0, "moved": 0, "lost": []},
                "proposals": {"unchanged": 0, "moved": 0, "lost": []}, "whitespace_only": []})
    new_revision = {}
    for d in snap["definitions"]:
        end_unit, end_char = d["end"] if d["end"] else (None, d["char_end"])
        if kept(d["unit_id"], end_unit) and _ws(page_breaks.span_quote(db, d["unit_id"], d["char_start"],
                                                    d["char_end"], d["end"])[0]) == _ws(d["reader"]):
            out["definitions"]["unchanged"] += 1
            new_revision[d["definition_id"]] = current_revision(db, "concept_definition", d["definition_id"])
            continue
        renamed = same(d["unit_id"]), same(end_unit) if end_unit else None
        if renamed[0] and (renamed[1] or not end_unit):
            span = (renamed[0], d["char_start"], d["char_end"], (renamed[1], end_char) if end_unit else None)
            reason = None
        else:
            mapped, reason = _map_span(old_map, index, d["unit_id"], d["char_start"], end_char, end_unit,
                                       d["char_end"])
            span = _new_definition_span(db, *mapped) if mapped else None
        if span is None or span[1] < 0 or _ws(page_breaks.span_quote(db, *span)[0]) != _ws(d["reader"]):
            found = None if d["end"] else search(d["unit_id"], d["reader"], d["char_start"], d["char_end"])
            if found:
                span = (*found, None)
        if span is None:
            out["definitions"]["lost"].append({"definition_id": d["definition_id"], "origin": d["origin"],
                                               "quote": d["quote"][:120], "reason": reason or "no single unit "
                                               "or page join holds both ends"})
            continue
        unit_id, start, end, cont = span
        reader = page_breaks.span_quote(db, unit_id, start, end, cont)[0]
        if _ws(reader) != _ws(d["reader"]):
            out["definitions"]["lost"].append({"definition_id": d["definition_id"], "origin": d["origin"],
                                               "quote": d["quote"][:120], "reason": "the new span stands for "
                                               "other text", "new_text": reader[:120]})
            continue
        if reader != d["reader"]:
            out["whitespace_only"].append({"definition_id": d["definition_id"], "before": d["reader"][:120],
                                           "after": reader[:120]})
        unmoved = (unit_id, start, end, cont) == (d["unit_id"], d["char_start"], d["char_end"],
                                                tuple(d["end"]) if d["end"] else None)
        out["definitions"]["unchanged" if unmoved else "moved"] += 1
        if not unmoved:
            db.execute("UPDATE concept_definitions SET unit_id=?, char_start=?, char_end=? WHERE definition_id=?",
                       (unit_id, start, end, d["definition_id"]))
            db.execute("DELETE FROM concept_definition_ends WHERE definition_id=?", (d["definition_id"],))
            if cont:
                db.execute("INSERT INTO concept_definition_ends VALUES (?,?,?)", (d["definition_id"], *cont))
        new_revision[d["definition_id"]] = current_revision(db, "concept_definition", d["definition_id"])

    for e in snap["evidence"]:
        if kept(e["unit_id"]):
            out["evidence"]["unchanged"] += 1
            continue
        if same(e["unit_id"]):
            mapped, reason = ((same(e["unit_id"]), e["char_start"]), (same(e["unit_id"]), e["char_end"])), None
        else:
            mapped, reason = _map_span(old_map, index, e["unit_id"], e["char_start"], e["char_end"])
        if not (mapped and mapped[0][0] == mapped[1][0] and 0 <= mapped[0][1] < mapped[1][1]
                and _ws(_reader(db, mapped[0][0], mapped[0][1], mapped[1][1])) == _ws(e["reader"])):
            found = search(e["unit_id"], e["reader"], e["char_start"], e["char_end"])
            mapped = ((found[0], found[1]), (found[0], found[2])) if found else None
        if mapped:
            (unit_id, start), (_, end) = mapped
            if (unit_id, start, end) == (e["unit_id"], e["char_start"], e["char_end"]):
                out["evidence"]["unchanged"] += 1
            else:
                out["evidence"]["moved"] += 1
                db.execute("UPDATE concept_evidence SET unit_id=?, char_start=?, char_end=? WHERE evidence_id=?",
                           (unit_id, start, end, e["evidence_id"]))
        else:
            out["evidence"]["lost"].append({"evidence_id": e["evidence_id"], "quote": e["quote"][:120],
                                            "reason": reason or "the span no longer stands for the same text "
                                            "in one unit"})

    for p in snap["proposals"]:
        if kept(p["unit_id"]):
            out["proposals"]["unchanged"] += 1
            continue
        moves, ok = {}, True
        for part in ("term", "def"):
            start, end = p[f"{part}_start"], p[f"{part}_end"]
            if start is None:
                continue
            if same(p["unit_id"]):
                mapped = (same(p["unit_id"]), start), (same(p["unit_id"]), end)
            else:
                mapped, _ = _map_span(old_map, index, p["unit_id"], start, end) if end > start else (None, None)
            if not mapped or mapped[0][0] != mapped[1][0]:
                mapped = ((None, -1), (None, -1))
            text = new_texts.get(mapped[0][0], "")
            if mapped[0][1] < 0 or _ws(text[mapped[0][1]:mapped[1][1]]) != _ws(p[f"{part}_text"]):
                found = search(p["unit_id"], p[f"{part}_text"], start, end)
                if not found:
                    ok = False
                    break
                mapped = (found[0], found[1]), (found[0], found[2])
            moves[part] = mapped
        units = {m[0][0] for m in moves.values()}
        if ok and not units:  # a proposal without spans (a rejected one): the unit that now holds its first node
            first = old_map.get(p["unit_id"])
            mapped = _from_node(index, (first[0][2], first[0][3])) if first else None
            units = {same(p["unit_id"]) or (mapped[0] if mapped else None)} - {None}
            ok = bool(units)
        if not ok or len(units) > 1:
            out["proposals"]["lost"].append({"proposal_id": p["proposal_id"], "term": (p["term_text"] or "")[:60]})
            continue
        unit_id = units.pop() if units else p["unit_id"]
        values = {f"{part}_{side}": m[0][1] if side == "start" else m[1][1]
                  for part, m in moves.items() for side in ("start", "end")}
        if unit_id == p["unit_id"] and all(values[k] == p[k] for k in values):
            out["proposals"]["unchanged"] += 1
            continue
        out["proposals"]["moved"] += 1
        sets = ", ".join(f"{k}=?" for k in values)
        db.execute(f"UPDATE concept_proposals SET unit_id=?{', ' + sets if sets else ''} WHERE proposal_id=?",
                   (unit_id, *values.values(), p["proposal_id"]))

    decided = {}
    for dec in snap["decisions"]:
        decided[(dec["target_kind"], dec["target_id"])] = dec  # the latest, as the review screen reads them
    before = {d["definition_id"]: d["revision"] for d in snap["definitions"]}
    rows = []
    for (kind, target), dec in sorted(decided.items()):
        if kind != "concept_definition":
            rows.append({"kind": kind, "target_id": target, "decision": dec["decision"], "status": "unchanged",
                         "note": "stored revision, not recomputed"})
            continue
        was = before.get(target) == dec["revision"]
        now_ = new_revision.get(target, before.get(target)) == dec["revision"]
        status = ("unchanged" if was and now_ else "stale before" if not was
                  else "no longer matches: shows as candidate again")
        if status.startswith("no longer") and carry_decisions and target in new_revision:
            # only spans that passed the text check reach new_revision; the strength is never changed here.
            # Every decision on the target that counted before is carried, so its history reads the same.
            from .concept_review import CARRYOVERS
            db.execute(CARRYOVERS)
            for earlier in snap["decisions"]:
                if (earlier["target_kind"], earlier["target_id"], earlier["revision"]) == (kind, target, dec["revision"]):
                    db.execute("""INSERT OR IGNORE INTO decision_carryovers VALUES (?,?,?,?,?,?,?,?)""",
                               (earlier["decision_id"], kind, target, dec["revision"], new_revision[target],
                                CARRY_REASON, "corpus.unit_migration", now()))
            status = "carried over to the moved definition"
        row = db.execute("""SELECT c.pref_label, d.quote, d.origin FROM concept_definitions d
                            JOIN concepts c USING(concept_id) WHERE d.definition_id=?""", (target,)).fetchone()
        rows.append({"kind": kind, "target_id": target, "decision": dec["decision"], "status": status,
                     "reviewer": dec["reviewer"], "decided_at": dec["decided_at"], "revision_before": dec["revision"],
                     "revision_after": new_revision.get(target), "concept": row[0] if row else None,
                     "quote": row[1][:160] if row else None, "origin": row[2] if row else None,
                     "lost": any(x["definition_id"] == target for x in out["definitions"]["lost"])})
    report["decisions"] = rows


def drop_lost(db, report) -> None:
    """Delete the rows whose span no longer stands for its text in the new units (owner-approved only)."""
    s = report["spans"]
    for x in s["definitions"]["lost"]:
        db.execute("DELETE FROM concept_definition_ends WHERE definition_id=?", (x["definition_id"],))
        db.execute("DELETE FROM concept_definitions WHERE definition_id=?", (x["definition_id"],))
    for x in s["evidence"]["lost"]:
        db.execute("DELETE FROM concept_evidence WHERE evidence_id=?", (x["evidence_id"],))
    for x in s["proposals"]["lost"]:
        db.execute("DELETE FROM concept_proposals WHERE proposal_id=?", (x["proposal_id"],))
    report["dropped"] = {name: len(s[name]["lost"]) for name in ("definitions", "evidence", "proposals")}


def verify(db) -> dict:
    """Readback: every stored span stands, in the units as they now are, for the text stored with it."""
    page_breaks.clear_cache()
    bad = {"definitions": [], "evidence": [], "proposals": []}
    units = {row[0] for row in db.execute("SELECT unit_id FROM units")}
    for definition_id, unit_id, start, end, quote in db.execute(
            "SELECT definition_id, unit_id, char_start, char_end, quote FROM concept_definitions").fetchall():
        cont = page_breaks.definition_end(db, definition_id)
        if unit_id not in units or (cont and cont[0] not in units) or \
                _ws(page_breaks.span_quote(db, unit_id, start, end, cont)[0]) != _ws(quote):
            bad["definitions"].append(definition_id)
    for evidence_id, unit_id, start, end, quote in db.execute(
            "SELECT evidence_id, unit_id, char_start, char_end, quote FROM concept_evidence").fetchall():
        if unit_id not in units or _ws(_reader(db, unit_id, start, end)) != _ws(quote):
            bad["evidence"].append(evidence_id)
    for proposal_id, text, term, start, end in db.execute(
            """SELECT p.proposal_id, u.text, p.term, p.term_start, p.term_end FROM concept_proposals p
               JOIN units u USING(unit_id) WHERE p.term_start IS NOT NULL""").fetchall():
        if _ws(text[start:end]) != _ws(term):
            bad["proposals"].append(proposal_id)
    return {"definitions_checked": db.execute("SELECT COUNT(*) FROM concept_definitions").fetchone()[0],
            "mismatched": {k: len(v) for k, v in bad.items()}, "mismatched_ids": bad,
            "foreign_key_violations": len(db.execute("PRAGMA foreign_key_check").fetchall())}


def migrate(db, load_document, remap, carry_decisions: bool = False) -> dict:
    """Run the migration inside the caller's open transaction (foreign keys deferred) and return the report.

    With ``carry_decisions`` (D-071, owner's choice), a decision that matched a definition before and no longer
    does only because the definition moved, with the same text and strength, is carried over by a
    ``decision_carryovers`` row; the decision row itself is never changed."""
    report = {"migration": "D-071", "units_version": retrieval.UNITS_VERSION, "extractions": [], "spans": {}}
    snap = snapshot(db)
    old_map = _unit_map(db)
    report["counts_before"] = {name: len(rows) for name, rows in snap.items() if not name.startswith("unit_")}
    report["spans_mismatched_before"] = [d["definition_id"] for d in snap["definitions"]
                                         if _ws(d["reader"]) != _ws(d["quote"])]
    # run_units creates its tables first; executescript would commit the open transaction, and the tables exist
    ensure_schema, retrieval.ensure_schema = retrieval.ensure_schema, lambda db: None
    try:
        rebuild_units(db, load_document, remap, report)
    finally:
        retrieval.ensure_schema = ensure_schema
    remap_spans(db, snap, old_map, report, carry_decisions)
    violations = db.execute("PRAGMA foreign_key_check").fetchall()
    report["foreign_key_violations"] = len(violations)
    by_table: dict[str, int] = {}
    for row in violations:
        by_table[f"{row[0]} -> {row[2]}"] = by_table.get(f"{row[0]} -> {row[2]}", 0) + 1
    report["foreign_key_violations_by_table"] = by_table
    return report


def summary_markdown(report: dict) -> str:
    ext = report["extractions"]
    changed = [e for e in ext if e["removed"] or e["added"]]
    s = report["spans"]
    lines = [f"# D-071 unit migration report ({report.get('mode', 'dry run')})", "",
             f"- Units stage version {report['units_version']}; {len(ext)} extractions rebuilt.",
             f"- Units: {sum(e['units_before'] for e in ext)} before, {sum(e['units_after'] for e in ext)} after; "
             f"{sum(e['kept'] for e in ext)} kept their ID, {sum(e['removed'] for e in ext)} removed, "
             f"{sum(e['added'] for e in ext)} added, in {len(changed)} extractions.",
             f"- Page joins applied: {sum(e['page_joins'] for e in ext)} "
             f"({sum(e['page_joins_split'] for e in ext)} with a fused node split); "
             f"{sum(e.get('page_joins_one_unit', 0) for e in ext)} of them in one unit, the rest at the end of one unit "
             "and the start of the next.",
             f"- Embeddings: {report['embeddings']['before']} before, {report['embeddings']['kept']} kept, "
             f"{report['embeddings']['to_embed']} units to embed again.",
             f"- Foreign key violations after the migration: {report['foreign_key_violations']} "
             f"{report.get('foreign_key_violations_by_table') or ''}.", ""]
    for name in ("definitions", "evidence", "proposals"):
        lines.append(f"- {name.capitalize()}: {s[name]['unchanged']} unchanged, {s[name]['moved']} moved, "
                     f"{len(s[name]['lost'])} lost.")
    lines.append(f"- Definitions whose text differs from before only in whitespace: {len(s['whitespace_only'])}.")
    if report.get("dropped"):
        lines.append(f"- Dropped as lost: {report['dropped']}.")
    if report.get("readback"):
        r = report["readback"]
        lines.append(f"- Readback inside the transaction: {r['definitions_checked']} definitions checked; spans not "
                     f"standing for their stored text before: {r['mismatched_before']}; new: "
                     f"{ {k: len(v) for k, v in r['new_mismatches'].items()} }; foreign key violations "
                     f"{r['foreign_key_violations']}.")
    stale = [r for r in report["decisions"] if r["status"].startswith(("no longer", "carried"))]
    moved = sum(r["status"].startswith("carried") for r in report["decisions"])
    lines += [f"- Decisions (latest per target): {len(report['decisions'])}; {len(stale)} on definitions that moved, "
              + (f"{moved} carried over (decision_carryovers), " if moved else "")
              + f"{len(stale) - moved} showing their definition as a candidate again.", "",
              "## Extractions with changed units", "",
              "| Source | Units before | after | kept | removed | added | joins | split |", "|---|---|---|---|---|---|---|---|"]
    for e in changed:
        lines.append(f"| {e['key']} | {e['units_before']} | {e['units_after']} | {e['kept']} | {e['removed']} | "
                     f"{e['added']} | {e['page_joins']} | {e['page_joins_split']} |")
    for name in ("definitions", "evidence", "proposals"):
        if s[name]["lost"]:
            lines += ["", f"## Lost {name}", ""] + [f"- `{json.dumps(x, ensure_ascii=False)}`" for x in s[name]["lost"]]
    if s["whitespace_only"]:
        lines += ["", "## Whitespace-only differences", ""] + [
            f"- `{x['definition_id'][:12]}`: {x['before']!r} → {x['after']!r}" for x in s["whitespace_only"]]
    if stale:
        lines += ["", "## Decisions on moved definitions", ""] + [
            f"- {r['status']}: {r['decision']} by {r['reviewer']} ({r['decided_at'][:10]}) on `{r['target_id'][:12]}` "
            f"({r['concept']}, {r['origin']}{', lost' if r['lost'] else ''}): {r['quote']!r}" for r in stale]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--glyph-remap", type=Path, help="Reviewed symbol-font remap file (corpus.ipa_remap)")
    parser.add_argument("--report", type=Path, required=True, help="Directory for the JSON and Markdown report")
    parser.add_argument("--commit", action="store_true", help="Commit the migration (default: roll back)")
    parser.add_argument("--drop-lost", action="store_true",
                        help="Delete the rows reported lost, so the foreign keys hold (owner approval needed)")
    parser.add_argument("--verify-only", action="store_true", help="Only run the readback check on the store")
    parser.add_argument("--carry-decisions", action="store_true",
                        help="Record carry-overs for decisions on definitions that moved with the same text")
    args = parser.parse_args(argv)
    from . import convert

    db = connect(args.store)
    if args.verify_only:
        result = verify(db)
        db.close()
        print(json.dumps({k: v for k, v in result.items() if k != "mismatched_ids"}, indent=1))
        return 0 if not any(result["mismatched"].values()) and not result["foreign_key_violations"] else 1
    db.isolation_level = None
    remap = ipa_remap.load(args.glyph_remap)
    db.execute("BEGIN IMMEDIATE")
    db.execute("PRAGMA defer_foreign_keys=ON")
    try:
        baseline = verify(db)["mismatched_ids"]
        report = migrate(db, convert.load_document, remap, args.carry_decisions)
        report["store"] = args.store.name
        if args.drop_lost:
            drop_lost(db, report)
            report["foreign_key_violations"] = len(db.execute("PRAGMA foreign_key_check").fetchall())
            report["foreign_key_violations_by_table"] = {}
        after = verify(db)
        report["readback"] = {"definitions_checked": after["definitions_checked"],
                              "mismatched_before": {k: len(v) for k, v in baseline.items()},
                              "new_mismatches": {k: sorted(set(v) - set(baseline[k]))
                                                 for k, v in after["mismatched_ids"].items()},
                              "foreign_key_violations": after["foreign_key_violations"]}
        clean = not any(report["readback"]["new_mismatches"].values())
        if args.commit and report["foreign_key_violations"] == 0 and clean:
            db.execute("COMMIT")
            report["mode"] = "committed"
        else:
            db.execute("ROLLBACK")
            report["mode"] = "rolled back" + (" (foreign keys broken)" if report["foreign_key_violations"] else "") + \
                ("" if clean else " (new mismatches)")
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    args.report.mkdir(parents=True, exist_ok=True)
    (args.report / f"d071-units-{stamp}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), "utf-8")
    (args.report / f"d071-units-{stamp}.md").write_text(summary_markdown(report), "utf-8")
    print(summary_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
