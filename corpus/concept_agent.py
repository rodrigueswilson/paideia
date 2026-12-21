"""Import code-checked agent concept entries (D-067) into the store as candidates.

An entry is one agent proposal that passed the code check: ``{label, aliases, unit_id, char_start, char_end,
quote, strength, note}``, read from ``checked_*.json`` files. The import:

- checks every quote again against the current unit text (exact offsets, else the R3 locator, else across a
  page break, D-070), that the label or an alias is in it, and its length; entries that fail are counted and
  left out;
- groups entries by normalized label, so the same concept found in several sources or book parts becomes one
  concept with several definitions;
- attaches a group to an existing seed or extracted concept with the same key, else creates a concept with
  origin ``agent``;
- proposes (never applies) a merge when an agent alias names another concept.

Everything is written as ``candidate``; no ``decisions`` rows are written (D-042). The stage replaces its own
earlier rows on rerun and never touches rows of the local pipeline. Usage::

    python -m corpus.concept_agent --db STORE FOLDER [FOLDER ...]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

from . import concept_verify as V
from . import page_breaks
from .concepts import _merge, _revision, norm_key
from .runner import Stage, run_stage
from .store import canonical, hash_value, now, stable_id

STAGE, VERSION = "concept_agent_import", "1"
PARAMS = {"max_quote": 500}
_PART = re.compile(r"_p\d+$")


def load_entries(folders) -> list[dict]:
    """All kept entries from ``checked_*.json`` in the folders; ``source`` is the Zotero key (book parts folded)."""
    entries = []
    for folder in folders:
        for path in sorted(Path(folder).glob("checked_*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for e in data["kept"]:
                entries.append({"label": e["label"], "aliases": list(e.get("aliases") or []), "unit_id": e["unit_id"],
                                "char_start": e["char_start"], "char_end": e["char_end"], "quote": e["quote"],
                                "strength": e["strength"], "note": e.get("note") or "",
                                "source": _PART.sub("", data["source"]), "batch": Path(folder).name})
    return entries


def recheck(db, entry, params) -> tuple[dict | None, str | None]:
    """The entry with offsets valid in the current store, or None and the reason it fails."""
    row = db.execute("SELECT text FROM units WHERE unit_id=?", (entry["unit_id"],)).fetchone()
    if row is None:
        return None, "unknown_unit"
    text = row[0]
    start, end = entry["char_start"], entry["char_end"]
    quote = text[start:end]
    if quote != entry["quote"] and page_breaks.stored_quote(db, entry["unit_id"], start, end, text)[0] != entry["quote"]:
        at = V._locate(" ".join(entry["quote"].split()), text)
        if at:
            start, end = at[0], at[1]
            quote = text[start:end]
        else:
            crossed = page_breaks.locate(db, entry["unit_id"], entry["quote"], text)
            if not crossed:
                return None, "not_in_unit"
            start, end, quote = crossed[0], crossed[1], crossed[2]
    elif quote != entry["quote"]:
        quote = entry["quote"]  # stored as the reader sees it, across a page break
    if not V.term_in_quote([entry["label"], *entry["aliases"]], quote):
        return None, "term_missing"
    if not len(entry["label"]) + 8 < len(quote) <= params["max_quote"]:
        return None, "length"
    if entry["strength"] not in ("defines", "partial"):
        return None, "strength"
    return {**entry, "char_start": start, "char_end": end, "quote": quote}, None


def clear(db) -> None:
    """Remove this stage's earlier rows (agent concepts, definitions, aliases and alias merges). An agent concept
    that holds an owner quote (D-070) stays, so the quote keeps its concept; the import attaches to it again."""
    agent = [r[0] for r in db.execute("""SELECT concept_id FROM concepts c WHERE origin='agent' AND NOT EXISTS
                                         (SELECT 1 FROM concept_definitions d WHERE d.concept_id=c.concept_id
                                          AND d.origin='owner')""")]
    runs = [r[0] for r in db.execute("SELECT run_id FROM runs WHERE stage=?", (STAGE,))]
    db.executemany("DELETE FROM concept_merges WHERE run_id=?", [(r,) for r in runs])
    db.execute("DELETE FROM concept_definitions WHERE origin='agent'")
    db.execute("DELETE FROM concept_aliases WHERE origin='agent'")
    for column in ("concept_a", "concept_b"):
        db.executemany(f"DELETE FROM concept_merges WHERE {column}=?", [(c,) for c in agent])
    db.executemany("DELETE FROM concepts WHERE concept_id=?", [(c,) for c in agent])


def run_import(entries):
    def run(db, subject, params):
        clear(db)
        counts = {"entries": len(entries), "kept": 0, "dropped": {}, "concepts_new": 0, "concepts_attached": 0,
                  "definitions": 0, "alias_merges": 0}
        groups: dict[str, list[dict]] = {}
        for entry in entries:
            checked, reason = recheck(db, entry, params)
            if checked is None:
                counts["dropped"][reason] = counts["dropped"].get(reason, 0) + 1
                continue
            counts["kept"] += 1
            groups.setdefault(norm_key(checked["label"]), []).append(checked)
        existing = {}
        for row in db.execute("SELECT concept_id, norm_key, origin, revision FROM concepts "
                              "ORDER BY origin='extracted' DESC, concept_id"):  # the reviewed queue's concept first
            existing.setdefault(row[1], (row[0], row[3]))
        run_id = params["_run_id"]
        for key, members in sorted(groups.items()):
            forms: dict[str, int] = {}
            for m in members:
                forms[m["label"]] = forms.get(m["label"], 0) + 1
            if key in existing:
                concept_id, revision = existing[key]
                counts["concepts_attached"] += 1
            else:
                label = max(forms, key=lambda f: (forms[f], f.islower(), -len(f)))
                members.sort(key=lambda m: (m["strength"] != "defines", m["source"], m["unit_id"], m["char_start"]))
                concept_id = stable_id("agent-concept", key)
                revision = _revision(label, key, sorted((m["unit_id"], m["char_start"]) for m in members))
                stats = {"sources": len({m["source"] for m in members}), "definitions": len(members),
                         "source_keys": sorted({m["source"] for m in members}),
                         "notes": sorted({m["note"] for m in members if m["note"]})[:5]}
                db.execute("INSERT INTO concepts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (concept_id, label, "en", members[0]["quote"], key, "agent", "candidate", revision,
                            canonical(stats), None, run_id, now()))
                existing[key] = (concept_id, revision)
                counts["concepts_new"] += 1
            labels = set(forms) | {a for m in members for a in m["aliases"]}
            for form in sorted(labels):
                kind = "alternative" if form in forms else "hidden"
                db.execute("INSERT OR IGNORE INTO concept_aliases VALUES (?,?,?,?,?,?,?)",
                           (stable_id(concept_id, "alias", form), concept_id, form, "en", kind, "agent", "candidate"))
            seen = set()
            for m in members:
                if (m["unit_id"], m["char_start"]) in seen:
                    continue
                seen.add((m["unit_id"], m["char_start"]))
                db.execute("INSERT INTO concept_definitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (stable_id(concept_id, "agent-definition", m["unit_id"], m["char_start"]), concept_id,
                            revision, m["unit_id"], m["char_start"], m["char_end"], m["quote"], m["strength"],
                            "agent", None, "candidate", run_id))
                counts["definitions"] += 1
        for key, members in sorted(groups.items()):
            concept_id = existing[key][0]
            for alias in sorted({a for m in members for a in m["aliases"]}):
                other = existing.get(norm_key(alias))
                if other and other[0] != concept_id:
                    method = "abbreviation" if alias.isupper() or re.fullmatch(r"[A-Z0-9]{2,6}", alias) else "string"
                    _merge(db, concept_id, other[0], method, 1.0, run_id)
                    counts["alias_merges"] += 1
        return {**counts, "output_hash": import_hash(db)}

    return run


def import_hash(db, subject="agent") -> str:
    return hash_value([
        [list(r) for r in db.execute("SELECT concept_id, revision FROM concepts WHERE origin='agent' ORDER BY concept_id")],
        [list(r) for r in db.execute("""SELECT concept_id, unit_id, char_start, char_end, strength FROM concept_definitions
                                        WHERE origin='agent' ORDER BY definition_id""")],
        [list(r) for r in db.execute("SELECT alias_id FROM concept_aliases WHERE origin='agent' ORDER BY alias_id")],
        [list(r) for r in db.execute("""SELECT merge_id FROM concept_merges WHERE run_id IN
                                        (SELECT run_id FROM runs WHERE stage=?) ORDER BY merge_id""", (STAGE,))]])


def import_entries(db, entries, params=None, *, force=False) -> dict:
    V.ensure_schema(db)
    params = {**PARAMS, **(params or {})}
    stage = Stage(STAGE, VERSION, run_import(entries), params, output_check=import_hash)
    units = sorted({e["unit_id"] for e in entries})
    texts = [list(r) for r in db.execute(f"SELECT unit_id, text FROM units WHERE unit_id IN ({','.join('?' * len(units))})",
                                         units)] if units else []
    return run_stage(db, stage, "agent", hash_value([entries, texts]), force=force)


def queue(db) -> list:
    """Agent definitions with their concepts, full definitions first, then by number of defining sources."""
    return db.execute("""SELECT c.concept_id, c.pref_label, c.origin AS concept_origin, d.unit_id, d.quote, d.strength,
                                d.char_start, d.char_end
                         FROM concept_definitions d JOIN concepts c USING(concept_id)
                         WHERE d.origin='agent' AND d.status='candidate'
                         ORDER BY d.strength='defines' DESC, c.pref_label, d.definition_id""").fetchall()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m corpus.concept_agent", description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True)
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args(argv)
    entries = load_entries(args.folders)
    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    result = import_entries(db, entries)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
