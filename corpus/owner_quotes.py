"""Add a quote the owner chose as a candidate definition of a concept (D-070).

The owner may see that an extracted quote stops short, for example at the last word of a page, and give the
full quote. Code then checks it like any other quote:

- it must align exactly once in the named source: as plain text in one unit, across a page break, or across a
  page join, where a sentence runs on past a page's footnotes, sidebars or figures, possibly into another unit
  (``corpus.page_breaks``); never by guess;
- the concept's label or an alias must be in it.

The row stored is the source text, not the owner's copy: curly quotes, spacing and case come from the source.
It is written with origin ``owner`` and status ``candidate``; the review screen then shows it next to the
quote it extends, and the owner accepts or rejects it there (D-042, D-068). Nothing earlier is changed.

With ``--new-concept`` the quote starts a concept of its own, for example when two principles share one name and
the store's concept is the other one. The concept is a candidate with origin ``owner``, which no rebuild of the
pipeline or agent rows removes. Its label must be new; the name the source uses goes in ``--alias``.
Usage::

    python -m corpus.owner_quotes --db STORE --concept LABEL --source ZOTERO_KEY --quote "..."
        [--new-concept --alias NAME ... --scope "what tells it apart"]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys

from . import concept_verify as V
from . import page_breaks
from .concepts import _revision, norm_key
from .runner import Stage, run_stage
from .store import hash_value, now, stable_id

STAGE, VERSION = "owner_quote", "1"


class QuoteError(ValueError):
    pass


def find_concept(db, label: str) -> tuple[str, str, str]:
    """``(concept_id, pref_label, revision)`` of the one concept with this label, else of the one with this alias."""
    rows = db.execute("SELECT concept_id, pref_label, revision FROM concepts WHERE pref_label=?", (label,)).fetchall()
    if not rows:
        rows = db.execute("""SELECT DISTINCT c.concept_id, c.pref_label, c.revision FROM concepts c
                             JOIN concept_aliases a USING(concept_id) WHERE a.label=?""", (label,)).fetchall()
    if len(rows) != 1:
        raise QuoteError(f"{len(rows)} concepts are called {label!r}; give the exact label of one")
    return tuple(rows[0])


def align(db, source: str, quote: str) -> dict:
    """The one span of the source that the quote stands for: ``{unit_id, char_start, char_end, quote, skipped}``."""
    found = []
    for unit_id, text in db.execute("""SELECT u.unit_id, u.text FROM units u JOIN extractions e USING(extraction_id)
                                       JOIN source_meta m ON m.document_id=e.document_id
                                       WHERE m.zotero_item_key=? ORDER BY u.ordinal""", (source,)):
        at = V._locate(" ".join(quote.split()), text)
        if at:
            found.append({"unit_id": unit_id, "char_start": at[0], "char_end": at[1], "quote": text[at[0]:at[1]],
                          "skipped": []})
            continue
        crossed = page_breaks.locate(db, unit_id, quote, text)
        if crossed:
            found.append({"unit_id": unit_id, "char_start": crossed[0], "char_end": crossed[1], "quote": crossed[2],
                          "skipped": crossed[3]})
    for (extraction_id,) in db.execute("""SELECT DISTINCT e.extraction_id FROM extractions e
                                         JOIN source_meta m ON m.document_id=e.document_id
                                         WHERE m.zotero_item_key=?""", (source,)).fetchall():
        for joined in page_breaks.across(db, extraction_id, quote):
            if not any((f["unit_id"], f["char_start"]) == (joined["unit_id"], joined["char_start"]) for f in found):
                found.append(joined)
    if not found:
        raise QuoteError(f"the quote is not in the text of {source}, even across a page break or page join")
    if len(found) > 1:
        raise QuoteError(f"the quote is in {len(found)} places of {source}; give a longer quote")
    return found[0]


def _run(entry):
    def run(db, subject, params):
        new = entry.get("new")
        if new:
            db.execute("""INSERT INTO concepts (concept_id, pref_label, lang, scope_note, norm_key, origin, status,
                          revision, run_id, created_at) VALUES (?,?,'en',?,?,'owner','candidate',?,?,?)""",
                       (entry["concept_id"], entry["label"], new["scope"], norm_key(entry["label"]),
                        entry["concept_revision"], params["_run_id"], now()))
            for name in dict.fromkeys([entry["label"], *new["aliases"]]):
                db.execute("INSERT INTO concept_aliases VALUES (?,?,?,'en',?,'owner','candidate')",
                           (stable_id(entry["concept_id"], "alias", name), entry["concept_id"], name,
                            "preferred" if name == entry["label"] else "alternative"))
        db.execute("""INSERT OR REPLACE INTO concept_definitions (definition_id, concept_id, concept_revision, unit_id,
                      char_start, char_end, quote, strength, origin, search_rank, status, run_id)
                      VALUES (?,?,?,?,?,?,?,?,'owner',NULL,'candidate',?)""",
                   (subject, entry["concept_id"], entry["concept_revision"], entry["unit_id"], entry["char_start"],
                    entry["char_end"], entry["quote"], entry["strength"], params["_run_id"]))
        db.execute("DELETE FROM concept_definition_ends WHERE definition_id=?", (subject,))
        if entry.get("end_unit_id"):
            db.execute("INSERT INTO concept_definition_ends VALUES (?,?,?)",
                       (subject, entry["end_unit_id"], entry["end_char"]))
        return {"concept": entry["label"], "source": entry["source"], "skipped": entry["skipped"],
                "output_hash": _row_hash(db, subject)}
    return run


def _row_hash(db, definition_id: str) -> str:
    row = db.execute("""SELECT concept_id, unit_id, char_start, char_end, quote, strength FROM concept_definitions
                        WHERE definition_id=?""", (definition_id,)).fetchone()
    end = page_breaks.definition_end(db, definition_id)
    return hash_value((list(row) + ([list(end)] if end else [])) if row else None)


def _new_concept(db, label: str, aliases, scope: str) -> tuple[str, str, str]:
    """``(concept_id, label, revision)`` for a concept that does not exist yet; refuse a label already in use."""
    key = norm_key(label)
    if not key:
        raise QuoteError("the new concept needs a label")
    taken = db.execute("SELECT pref_label FROM concepts WHERE norm_key=?", (key,)).fetchone()
    if taken:
        raise QuoteError(f"there is already a concept called {taken[0]!r}; give the new one a label that differs")
    return stable_id("owner-concept", key), label, _revision(label, key, sorted(aliases), scope)


def add(db, concept: str, source: str, quote: str, strength: str = "defines", *, new: bool = False, aliases=(),
        scope: str = "") -> dict:
    """Check the quote and store it as an owner candidate definition, of a new concept with ``new``; return what
    was stored. A quote that fails a check stores nothing, so a new concept never exists without its quote."""
    if not new and (aliases or scope):
        raise QuoteError("aliases and a scope note are only for a new concept")
    V.ensure_schema(db)
    if strength not in ("defines", "partial"):
        raise QuoteError("strength must be 'defines' or 'partial'")
    concept_id, label, revision = _new_concept(db, concept, aliases, scope) if new else find_concept(db, concept)
    span = align(db, source, quote)
    forms = [label, *aliases,
             *[r[0] for r in db.execute("SELECT label FROM concept_aliases WHERE concept_id=?", (concept_id,))]]
    if not V.term_in_quote(forms, span["quote"]):
        raise QuoteError(f"neither {label!r} nor an alias of it is in the quote")
    definition_id = stable_id(concept_id, "owner-definition", span["unit_id"], span["char_start"])
    entry = {**span, "concept_id": concept_id, "concept_revision": revision, "label": label, "source": source,
             "strength": strength}
    if new:
        entry["new"] = {"aliases": list(aliases), "scope": scope or None}
    stage = Stage(STAGE, VERSION, _run(entry), {}, output_check=_row_hash)
    result = run_stage(db, stage, definition_id, hash_value([concept_id, span, strength]))
    return {**entry, "definition_id": definition_id, "run": result["status"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m corpus.owner_quotes", description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True)
    parser.add_argument("--concept", required=True, help="the concept's label (or an alias)")
    parser.add_argument("--source", required=True, help="the Zotero item key of the source")
    parser.add_argument("--quote", required=True)
    parser.add_argument("--strength", default="defines", choices=("defines", "partial"))
    parser.add_argument("--new-concept", action="store_true", help="create the concept, with this quote")
    parser.add_argument("--alias", action="append", default=[], help="another name of the new concept; repeatable")
    parser.add_argument("--scope", default="", help="scope note of the new concept: what tells it apart")
    args = parser.parse_args(argv)
    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    try:
        stored = add(db, args.concept, args.source, args.quote, args.strength, new=args.new_concept,
                     aliases=args.alias, scope=args.scope)
    except QuoteError as error:
        print(f"not added: {error}", file=sys.stderr)
        return 1
    print(f"{stored['run']}: owner quote for {stored['label']!r} in {args.source} ({stored['definition_id'][:12]})")
    if stored.get("new"):
        print(f"  new concept {stored['concept_id'][:12]}, a candidate until reviewed")
    print(f"  {stored['quote']}")
    if stored["skipped"]:
        print("  leaves out the page-break text: " + " | ".join(stored["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
