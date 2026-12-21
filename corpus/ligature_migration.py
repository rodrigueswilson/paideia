"""Carry a source's stored spans to its ligature-repaired extraction (D-072).

When ``source_ingest`` finds that a PDF's fonts map ligature glyphs to their last letter only, it ingests a
repaired copy (``source_ingest.ligatures``) as a second extraction of the same document. The repaired text is the
old text with the missing letters inserted, node for node. This migration moves the source to that extraction:

1. **Add.** It imports the repaired export from the ingest store and builds its zones and units, as
   ``retrieval.build`` does. ``build_from_ingest`` prefers a repaired export. Each stage commits on its own, so
   this phase only adds rows.
2. **Move**, in one transaction with foreign keys deferred:
   - every concept definition, evidence row and proposal of the old units goes to the new units, through node
     coordinates. A node of the old extraction is matched to the new node with the same Docling reference and
     label, whose text may differ only by the repair's inserted letters;
   - each span is re-checked: its new text must equal its old text with nothing but those letters inserted. The
     stored quote (or term) becomes the new text when it was the old text exactly (D-072, "Correction"). A span
     that fails is reported, and then nothing is moved;
   - embeddings of units whose search text did not change are kept for the new units;
   - the old extraction's units, zones and their rows are removed. Its nodes and runs stay as history;
   - a readback checks every stored span of the store.
   Decisions are never written. A moved definition's revision changes, so a decision on it no longer matches and
   is reported.

Run it on a copy first (``--dry-run-copy``), and on the real store only after a backup, with other writers stopped.
"""

from __future__ import annotations

import argparse
import difflib
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from . import ipa_remap, page_breaks, retrieval
from .store import connect, now

MIGRATION = "D-072"


def _settings(db, extraction_id: str) -> dict:
    row = db.execute("SELECT settings_json FROM extractions WHERE extraction_id=?", (extraction_id,)).fetchone()
    return json.loads(row[0] or "{}") if row else {}


def source_extractions(db, key: str) -> tuple[str | None, str | None]:
    """``(old, new)``: the source's extraction that has units and no repair, and its repaired extraction."""
    rows = db.execute("""SELECT e.extraction_id, e.settings_json,
                                EXISTS (SELECT 1 FROM units u WHERE u.extraction_id=e.extraction_id)
                         FROM extractions e JOIN documents d USING(document_id)
                         WHERE d.zotero_item_key=? ORDER BY e.created_at""", (key,)).fetchall()
    repaired = [r[0] for r in rows if "ligature_repair" in json.loads(r[1] or "{}")]
    plain = [r[0] for r in rows if r[0] not in repaired and r[2]]
    if len(repaired) > 1 or len(plain) > 1:
        raise ValueError(f"{key}: {len(repaired)} repaired and {len(plain)} other extractions with units")
    return (plain[0] if plain else None), (repaired[0] if repaired else None)


def inserted_letters(db, extraction_id: str) -> set[str]:
    """What the repair may insert: each fix's letters but the last (``Th`` -> ``T``, ``ffi`` -> ``ff``)."""
    fixes = _settings(db, extraction_id).get("ligature_repair", {}).get("fixes", [])
    return {f["now"][:-1] for f in fixes if f["now"][:-1]}


def insertions(old: str, new: str, allowed: set[str]) -> list[tuple[int, int]] | None:
    """Where ``new`` is ``old`` with only allowed letters inserted: ``[(old position, length)]``, else None.

    An insertion at position p stands before old character p (the letters a ligature lost before the one it
    kept)."""
    if old == new:
        return []
    letters = set("".join(allowed))
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op != "insert" or not set(new[j1:j2]) <= letters or i1 >= len(old):
            return None
        out.append((i1, j2 - j1))
    return out


def _shift(points: list[tuple[int, int]], offset: int) -> int:
    """An old offset in the new text: letters inserted before an old character stay with it, so a span that opens
    on that character opens before them, and one that closes after the previous character closes before them."""
    return offset + sum(length for at, length in points if at < offset)


def node_pairs(db, old: str, new: str, allowed: set[str]) -> tuple[dict, list]:
    """Old node ID -> ``(new node ID, insertions)``, and the nodes that do not pair (with the reason)."""
    def load(extraction):
        return {r[0]: (r[1], r[2], r[3] or "") for r in db.execute(
            "SELECT docling_ref, node_id, label, text FROM nodes WHERE extraction_id=?", (extraction,))}
    before, after = load(old), load(new)
    pairs, bad = {}, []
    for ref, (node_id, label, text) in before.items():
        twin = after.get(ref)
        if twin is None or twin[1] != label:
            bad.append({"node_id": node_id, "ref": ref, "reason": "no new node with this reference and label"})
            continue
        points = insertions(text, twin[2], allowed)
        if points is None:
            bad.append({"node_id": node_id, "ref": ref, "reason": "the new text differs by more than the repair"})
            continue
        pairs[node_id] = (twin[0], points)
    return pairs, bad


def _pieces(db, extraction_id: str) -> dict[str, list[tuple[int, int, str, int]]]:
    """For each chunk unit of the extraction, its node pieces: ``(unit_start, unit_end, node_id, node_start)``."""
    from .unit_migration import _unit_map

    units = {r[0] for r in db.execute("SELECT unit_id FROM units WHERE extraction_id=?", (extraction_id,))}
    return {u: p for u, p in _unit_map(db).items() if u in units}


class SpanMap:
    """Old unit offsets of one extraction to new unit offsets of its repaired twin, through node coordinates; or, for
    a unit no node offset reaches (a table row), through its twin unit: the one new unit of the same kind whose text
    is its text with only the repair's letters inserted."""

    def __init__(self, db, old: str, new: str, pairs: dict, allowed: set[str]):
        from .unit_migration import _node_index

        self.old_map, self.pairs = _pieces(db, old), pairs
        self.index = _node_index(_pieces(db, new))
        letters = set("".join(allowed))
        strip = lambda text: "".join(c for c in text if c not in letters)
        by_key: dict[tuple, list] = {}
        for unit_id, kind, text in db.execute("SELECT unit_id, kind, text FROM units WHERE extraction_id=?", (new,)):
            by_key.setdefault((kind, strip(text)), []).append((unit_id, text))
        self.twins = {}
        for unit_id, kind, text in db.execute("SELECT unit_id, kind, text FROM units WHERE extraction_id=?", (old,)):
            found = [(u, points) for u, t in by_key.get((kind, strip(text)), ())
                     if (points := insertions(text, t, allowed)) is not None]
            if len(found) == 1:
                self.twins[unit_id] = found[0]

    def _point(self, unit: str, offset: int, closing: bool):
        """The new ``(unit, offset)`` of an old start (or, with ``closing``, an old exclusive end)."""
        at = offset - 1 if closing else offset
        for start, end, node_id, node_start in self.old_map.get(unit, ()):
            if start <= at < end and node_id in self.pairs:
                new_node, points = self.pairs[node_id]
                inside = node_start + at - start
                moved = _shift(points, inside + 1) - 1 if closing else _shift(points, inside)
                for n_start, n_end, new_unit, u_start in self.index.get(new_node, ()):
                    if n_start <= moved < n_end:
                        return new_unit, u_start + moved - n_start + (1 if closing else 0)
        return None

    def span(self, unit: str, start: int, end: int):
        """The new ``(unit, start, end)`` of an old span inside one unit, or None. An end that falls on text no
        node holds (a separator) is taken from the nearest node character inside the span, at the same distance."""
        first = next(((p, s - start) for s in range(start, end) if (p := self._point(unit, s, False))), None)
        last = next(((p, end - e) for e in range(end, start, -1) if (p := self._point(unit, e, True))), None)
        if not first or not last or first[0][0] != last[0][0]:
            if unit in self.twins:
                twin, points = self.twins[unit]
                return twin, _shift(points, start), _shift(points, end)
            return None
        (new_unit, a), inward = first
        (_, b), outward = last
        a, b = a - inward, b + outward
        return (new_unit, a, b) if 0 <= a < b else None


def add_repaired(db_path, source_db_path, key: str, remap: dict) -> dict:
    """Phase 1: import the source's repaired export and build its zones and units (each stage commits)."""
    db = connect(db_path)
    try:
        row = db.execute("""SELECT d.zotero_library_id, m.batch FROM documents d JOIN source_meta m USING(document_id)
                            WHERE d.zotero_item_key=?""", (key,)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError(f"{key} is not in the retrieval store")
    source_db = sqlite3.connect(f"file:{Path(source_db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        return retrieval.build_source(db_path, source_db, source_db_path,
                                      {"zotero_library_id": row[0], "zotero_item_key": key}, batch=row[1],
                                      remap=remap)
    finally:
        source_db.close()


def _changes(old: str, new: str) -> dict:
    return {"before": old[:160], "after": new[:160]}


def move(db, key: str) -> dict:
    """Phase 2, inside the caller's open transaction (foreign keys deferred). Raises when a span cannot move."""
    from .concept_review import current_revision
    from .concepts import norm_key

    old, new = source_extractions(db, key)
    if not old or not new:
        raise ValueError(f"{key}: needs an extraction with units and a repaired one (old={old}, new={new})")
    allowed = inserted_letters(db, new)
    pairs, unpaired = node_pairs(db, old, new, allowed)
    spans = SpanMap(db, old, new, pairs, allowed)
    page_breaks.clear_cache()
    old_units = [r[0] for r in db.execute("SELECT unit_id FROM units WHERE extraction_id=?", (old,))]
    marks = ",".join("?" * len(old_units))
    report = {"migration": MIGRATION, "key": key, "old_extraction": old, "new_extraction": new,
              "inserted_letters": sorted(allowed), "nodes": {"paired": len(pairs), "unpaired": unpaired},
              "definitions": {"moved": 0, "quote_corrected": []}, "evidence": {"moved": 0, "quote_corrected": 0},
              "proposals": {"moved": 0, "term_corrected": [], "definition_corrected": 0, "norm_key_changed": [],
                            "term_left": 0}, "lost": [], "decisions": []}

    def check(old_text, new_text):
        return new_text is not None and insertions(old_text, new_text, allowed) is not None

    definitions = db.execute(f"""SELECT definition_id, unit_id, char_start, char_end, quote FROM concept_definitions
                                 WHERE unit_id IN ({marks})""", old_units).fetchall()
    revisions = {d[0]: current_revision(db, "concept_definition", d[0]) for d in definitions}
    for definition_id, unit_id, start, end, quote in definitions:
        if page_breaks.definition_end(db, definition_id):
            report["lost"].append({"definition_id": definition_id, "reason": "a quote that ends in another unit"})
            continue
        reader = page_breaks.span_quote(db, unit_id, start, end, None, quote)[0]
        mapped = spans.span(unit_id, start, end)
        after = page_breaks.span_quote(db, *mapped, None)[0] if mapped else None
        if quote != reader or not check(reader, after):
            report["lost"].append({"definition_id": definition_id, "quote": quote[:120],
                                   "reason": "the stored quote is not its text" if quote != reader else
                                   "the span does not map to the same text with only the repair's letters"})
            continue
        db.execute("UPDATE concept_definitions SET unit_id=?, char_start=?, char_end=?, quote=? WHERE definition_id=?",
                   (*mapped, after, definition_id))
        report["definitions"]["moved"] += 1
        if after != quote:
            report["definitions"]["quote_corrected"].append({"definition_id": definition_id, **_changes(quote, after)})

    for evidence_id, unit_id, start, end, quote in db.execute(
            f"SELECT evidence_id, unit_id, char_start, char_end, quote FROM concept_evidence WHERE unit_id IN ({marks})",
            old_units).fetchall():
        reader = page_breaks.stored_quote(db, unit_id, start, end)[0]
        mapped = spans.span(unit_id, start, end)
        after = page_breaks.stored_quote(db, *mapped)[0] if mapped else None
        if quote != reader or not check(reader, after):
            report["lost"].append({"evidence_id": evidence_id, "quote": (quote or "")[:120],
                                   "reason": "the stored quote is not its text" if quote != reader else
                                   "the span does not map to the same text with only the repair's letters"})
            continue
        db.execute("UPDATE concept_evidence SET unit_id=?, char_start=?, char_end=?, quote=? WHERE evidence_id=?",
                   (*mapped, after, evidence_id))
        report["evidence"]["moved"] += 1
        report["evidence"]["quote_corrected"] += after != quote

    texts = dict(db.execute(f"SELECT unit_id, text FROM units WHERE extraction_id IN (?, ?)", (old, new)).fetchall())
    for row in db.execute(f"""SELECT proposal_id, unit_id, term, term_start, term_end, definition, def_start, def_end,
                                     norm_key FROM concept_proposals WHERE unit_id IN ({marks})""", old_units).fetchall():
        proposal_id, unit_id, term, t_start, t_end, definition, d_start, d_end, key_was = row
        moved, ok = {}, True
        for part, start, end in (("term", t_start, t_end), ("def", d_start, d_end)):
            if start is None or end is None or end <= start:
                continue
            mapped = spans.span(unit_id, start, end)
            if not mapped or not check(texts[unit_id][start:end], texts[mapped[0]][mapped[1]:mapped[2]]):
                ok = False
                break
            moved[part] = mapped
        units = {m[0] for m in moved.values()}
        if ok and not units:  # a proposal without spans: the new unit that holds the old unit's first node
            first = spans.old_map.get(unit_id)
            point = spans._point(unit_id, first[0][0], False) if first else None
            units = {point[0]} if point else ({spans.twins[unit_id][0]} if unit_id in spans.twins else set())
            ok = bool(units)
        if not ok or len(units) != 1:
            report["lost"].append({"proposal_id": proposal_id, "term": (term or "")[:60],
                                   "reason": "the span does not map to the same text with only the repair's letters"})
            continue
        new_unit = units.pop()
        values = {"unit_id": new_unit}
        if "term" in moved:
            values.update(term_start=moved["term"][1], term_end=moved["term"][2])
            old_slice, new_slice = texts[unit_id][t_start:t_end], texts[new_unit][moved["term"][1]:moved["term"][2]]
            if term == old_slice and new_slice != term:
                values.update(term=new_slice, norm_key=norm_key(new_slice))
                report["proposals"]["term_corrected"].append({"proposal_id": proposal_id, **_changes(term, new_slice)})
                if values["norm_key"] != key_was:
                    report["proposals"]["norm_key_changed"].append({"proposal_id": proposal_id, "before": key_was,
                                                                    "after": values["norm_key"]})
            elif term != old_slice:
                report["proposals"]["term_left"] += 1  # stored term was not the exact slice (pre-existing)
        if "def" in moved:
            values.update(def_start=moved["def"][1], def_end=moved["def"][2])
            old_slice, new_slice = texts[unit_id][d_start:d_end], texts[new_unit][moved["def"][1]:moved["def"][2]]
            if definition == old_slice and new_slice != definition:
                values["definition"] = new_slice
                report["proposals"]["definition_corrected"] += 1
        db.execute(f"UPDATE concept_proposals SET {', '.join(f'{k}=?' for k in values)} WHERE proposal_id=?",
                   (*values.values(), proposal_id))
        report["proposals"]["moved"] += 1

    if report["lost"] or unpaired:
        raise MigrationRefused(report)

    for definition_id, revision in revisions.items():
        for decision_id, decided, kind in db.execute(
                """SELECT decision_id, revision, decision FROM decisions
                   WHERE target_kind='concept_definition' AND target_id=?""", (definition_id,)).fetchall():
            if decided == revision and current_revision(db, "concept_definition", definition_id) != revision:
                report["decisions"].append({"decision_id": decision_id, "definition_id": definition_id,
                                            "decision": kind, "status": "no longer matches: shows as candidate again"})

    # embeddings are of a unit's search text: a new unit with an old unit's search text keeps its vectors
    has_embeddings = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embeddings'").fetchone()
    kept = 0
    if has_embeddings:
        vectors: dict[str, list] = {}
        for search_text, model_key, vector in db.execute(
                f"""SELECT u.search_text, e.model_key, e.vector FROM embeddings e JOIN units u USING(unit_id)
                    WHERE u.extraction_id=?""", (old,)):
            vectors.setdefault(search_text, []).append((model_key, vector))
        for unit_id, search_text in db.execute("SELECT unit_id, search_text FROM units WHERE extraction_id=?",
                                               (new,)).fetchall():
            for model_key, vector in vectors.get(search_text, ()):
                kept += db.execute("INSERT OR IGNORE INTO embeddings VALUES (?,?,?)", (unit_id, model_key, vector)).rowcount
    held = [(u,) for u in old_units]
    if has_embeddings:
        db.executemany("DELETE FROM embeddings WHERE unit_id=?", held)
    db.executemany("DELETE FROM unit_repairs WHERE unit_id=?", held)
    db.execute("DELETE FROM unit_fts WHERE extraction_id=?", (old,))
    db.execute("DELETE FROM units WHERE extraction_id=?", (old,))
    db.execute("DELETE FROM node_zones WHERE extraction_id=?", (old,))
    new_units = db.execute("SELECT COUNT(*) FROM units WHERE extraction_id=?", (new,)).fetchone()[0]
    report["units"] = {"removed": len(old_units), "now": new_units}
    report["embeddings"] = {"kept": kept, "to_embed": db.execute(
        """SELECT COUNT(*) FROM units u WHERE u.extraction_id=? AND NOT EXISTS
           (SELECT 1 FROM embeddings e WHERE e.unit_id=u.unit_id)""", (new,)).fetchone()[0] if has_embeddings else 0}
    return report


class MigrationRefused(Exception):
    """A span or node did not carry over; the report says which. Nothing of phase 2 is kept."""

    def __init__(self, report):
        super().__init__(f"{len(report['lost'])} spans and {len(report['nodes']['unpaired'])} nodes did not carry over")
        self.report = report


def summary_markdown(report: dict) -> str:
    lines = [f"# {MIGRATION} ligature migration: {report.get('key')}", "",
             f"- Mode: {report.get('mode')}", f"- Store: {report.get('store')}",
             f"- Old extraction: `{report.get('old_extraction')}`; repaired: `{report.get('new_extraction')}`",
             f"- Inserted letters allowed: {', '.join(report.get('inserted_letters', []))}",
             f"- Nodes paired: {report.get('nodes', {}).get('paired')}; unpaired: "
             f"{len(report.get('nodes', {}).get('unpaired', []))}"]
    if "definitions" in report:
        lines += [f"- Definitions moved: {report['definitions']['moved']}, quote corrected: "
                  f"{len(report['definitions']['quote_corrected'])}",
                  f"- Evidence moved: {report['evidence']['moved']}, quote corrected: "
                  f"{report['evidence']['quote_corrected']}",
                  f"- Proposals moved: {report['proposals']['moved']}, term corrected: "
                  f"{len(report['proposals']['term_corrected'])}, definition corrected: "
                  f"{report['proposals']['definition_corrected']}, norm key changed: "
                  f"{len(report['proposals']['norm_key_changed'])}, stored term left as it was: "
                  f"{report['proposals']['term_left']}"]
    if "units" in report:
        lines += [f"- Units removed: {report['units']['removed']}; units of the repaired extraction: "
                  f"{report['units']['now']}",
                  f"- Embeddings kept: {report['embeddings']['kept']}; units to embed: "
                  f"{report['embeddings']['to_embed']}"]
    lines += [f"- Lost: {len(report.get('lost', []))}", f"- Decisions no longer matching: "
              f"{len(report.get('decisions', []))}"]
    if "readback" in report:
        r = report["readback"]
        lines += [f"- Readback: new mismatches {r['new_mismatches']}, foreign key violations "
                  f"{r['foreign_key_violations']}"]
    if report.get("definitions", {}).get("quote_corrected"):
        lines += ["", "## Corrected definition quotes", ""]
        lines += [f"- `{c['definition_id'][:12]}`: \"{c['before'][:80]}\" -> \"{c['after'][:80]}\""
                  for c in report["definitions"]["quote_corrected"]]
    for x in report.get("lost", []):
        lines.append(f"- lost: {x}")
    return "\n".join(lines) + "\n"


def run(db_path, source_db_path, key: str, remap_path=None) -> dict:
    """Both phases on ``db_path``; phase 2 commits only when nothing is lost and the readback is clean."""
    from .unit_migration import verify

    remap = ipa_remap.load(remap_path)
    report = {"store": Path(db_path).name, "added": add_repaired(db_path, source_db_path, key, remap)}
    db = connect(db_path)
    db.isolation_level = None
    try:
        baseline = verify(db)["mismatched_ids"]
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        try:
            report.update(move(db, key))
        except MigrationRefused as refused:
            db.execute("ROLLBACK")
            report.update(refused.report)
            report["mode"] = "rolled back: spans or nodes did not carry over"
            return report
        after = verify(db)
        new = {k: sorted(set(v) - set(baseline[k])) for k, v in after["mismatched_ids"].items()}
        report["readback"] = {"definitions_checked": after["definitions_checked"],
                              "mismatched_before": {k: len(v) for k, v in baseline.items()},
                              "new_mismatches": new, "foreign_key_violations": after["foreign_key_violations"]}
        if after["foreign_key_violations"] or any(new.values()):
            db.execute("ROLLBACK")
            report["mode"] = "rolled back: readback failed"
        else:
            db.execute("COMMIT")
            report["mode"] = "committed"
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m corpus.ligature_migration", description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True, help="Retrieval store")
    parser.add_argument("--source-db", type=Path, required=True, help="Ingest store with the repaired export")
    parser.add_argument("--key", required=True, help="Zotero item key of the source")
    parser.add_argument("--glyph-remap", type=Path, help="The symbol-font remap file the store was built with")
    parser.add_argument("--report", type=Path, help="Directory for the reports (default: migrations beside --db)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run-copy", type=Path, help="Copy the store here and migrate the copy")
    mode.add_argument("--commit", action="store_true", help="Migrate the store itself (after a backup)")
    args = parser.parse_args(argv)
    target = args.db
    if args.dry_run_copy:
        if args.dry_run_copy.exists():
            raise SystemExit(f"{args.dry_run_copy} exists; give a new path")
        with sqlite3.connect(f"file:{args.db.resolve().as_posix()}?mode=ro", uri=True) as src, \
                sqlite3.connect(args.dry_run_copy) as dst:
            src.backup(dst)
        target = args.dry_run_copy
    report = run(target, args.source_db, args.key, args.glyph_remap)
    folder = args.report or args.db.parent / "migrations"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = f"d072-ligatures-{args.key}-{stamp}"
    (folder / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), "utf-8")
    (folder / f"{name}.md").write_text(summary_markdown(report), "utf-8")
    print(summary_markdown(report))
    return 0 if report.get("mode") == "committed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
