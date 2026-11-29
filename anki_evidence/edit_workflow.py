"""Rehearse, approve, and apply a private batch using Anki's installed backend."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import csv
from html import escape
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile

from .workbench import ReviewStore, digest, file_sha256, now, read_only

BACKEND_VERSION = "25.9.4"
STATE_QUERIES = {
    "notes": "SELECT id,guid,mid,flds,tags,flags,data FROM notes ORDER BY id",
    "cards": """SELECT id,nid,did,ord,type,queue,due,ivl,factor,reps,lapses,
                left,odue,odid,flags,data FROM cards ORDER BY id""",
    "reviews": "SELECT * FROM revlog ORDER BY id",
    "decks": "SELECT id,name,common,kind FROM decks ORDER BY id",
    "models": "SELECT id,name,config FROM notetypes ORDER BY id",
    "fields": "SELECT ntid,ord,name,config FROM fields ORDER BY ntid,ord",
    "templates": "SELECT ntid,ord,name,config FROM templates ORDER BY ntid,ord",
    "deck_config": "SELECT id,name,config FROM deck_config ORDER BY id",
}


def write_json(path, data):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def state(path):
    with closing(read_only(path)) as db:
        db.execute("BEGIN")
        return {name: db.execute(sql).fetchall() for name, sql in STATE_QUERIES.items()}


def backend():
    try:
        installed = version("anki")
    except PackageNotFoundError as exc:
        raise ValueError("Run with the installed Anki Python environment") from exc
    if installed != BACKEND_VERSION:
        raise ValueError(f"This workflow was verified with Anki {BACKEND_VERSION}, found {installed}")
    from anki.collection import Collection
    from anki.utils import guid64
    return Collection, guid64


def require_anki_closed():
    if os.name == "nt":
        result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], check=True, capture_output=True,
                                text=True, errors="replace")
        if any(row and row[0].casefold() in {"anki.exe", "anki-console.exe"}
               for row in csv.reader(result.stdout.splitlines())):
            raise ValueError("Close Anki before applying an edit batch")


def backup(source, target):
    with closing(read_only(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        dst.commit()


def inspect_deck(collection, deck):
    with closing(read_only(collection)) as db:
        match = db.execute("SELECT id FROM decks WHERE name COLLATE BINARY=?",
                           (deck.replace("::", "\x1f"),)).fetchone()
        if not match:
            raise ValueError("No exact deck match")
        rows = db.execute("""
            SELECT n.id,n.mid,n.flds FROM notes n JOIN cards c ON c.nid=n.id
            WHERE c.did=? AND c.odid=0
              AND (SELECT COUNT(*) FROM cards sibling WHERE sibling.nid=n.id)=1
            ORDER BY n.id
        """, match).fetchall()
        models = {}
        for mid, name in db.execute("SELECT ntid,name FROM fields ORDER BY ntid,ord"):
            models.setdefault(mid, []).append(name)
    return {"deck": deck, "eligible_notes": [
        {"note_id": nid, "expected_fingerprint": digest(fields), "current_fields": fields.split("\x1f")}
        for nid, mid, fields in rows if models.get(mid) == ["Front", "Back"]
    ]}


def make_plan(batch, before, guid64):
    if not isinstance(batch, dict) or batch.get("schema_version") != 1:
        raise ValueError("Expected batch schema_version 1")
    label = batch.get("deck")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("A deck name is required")
    names = [row[0] for row in before["decks"] if row[1] == label.replace("::", "\x1f")]
    if len(names) != 1:
        raise ValueError("Expected one exact deck match")
    deck = names[0]
    notes = {row[0]: row for row in before["notes"]}
    cards = {}
    for row in before["cards"]:
        cards.setdefault(row[1], []).append(row)
    seen = set()
    first_fields = {(row[2], row[3].split("\x1f")[0]) for row in notes.values()}
    rows = batch.get("edits")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide at least one edit")
    edits = []
    for item in rows:
        if not isinstance(item, dict) or item.get("action") not in {"update", "add"}:
            raise ValueError("Each edit must have action update or add")
        adding = item["action"] == "add"
        nid = item.get("from_note_id" if adding else "note_id")
        matches = cards.get(nid, []) if type(nid) is int else []
        if len(matches) != 1 or matches[0][2] != deck or matches[0][13] != 0:
            raise ValueError("Each target must have exactly one card in the selected regular deck")
        old = notes[nid]
        fields = [r[2] for r in before["fields"] if r[0] == old[2]]
        values = old[3].split("\x1f")
        if fields != ["Front", "Back"] or len(values) != 2:
            raise ValueError("Only single-card Front/Back note types are supported")
        if item.get("expected_fingerprint") != digest(old[3]):
            raise ValueError(f"Note {nid} changed since the proposed edit")
        accepted_fields = item.get("fields")
        if (not isinstance(accepted_fields, dict) or not accepted_fields
                or not set(accepted_fields) <= set(fields)
                or (adding and set(accepted_fields) != set(fields))
                or not all(isinstance(v, str) and v.strip() and "\x1f" not in v and "\x00" not in v
                           for v in accepted_fields.values())):
            raise ValueError("Supply nonempty plain text Front or Back fields, both for an add")
        revised = [escape(accepted_fields[f], quote=False).replace("\r\n", "\n").replace("\n", "<br>")
                   if f in accepted_fields else val for f, val in zip(fields, values)]
        if not adding and (nid in seen or revised == values):
            raise ValueError("Duplicate target or unchanged update")
        if adding:
            key = old[2], revised[0]
            if key in first_fields:
                raise ValueError("A split card must have a new Front for this note type")
            first_fields.add(key)
        else:
            seen.add(nid)
        claims = item.get("revised_claims")
        if (not isinstance(claims, list) or not claims
                or not all(isinstance(c, str) and c.strip() for c in claims)
                or len({c.strip() for c in claims}) != len(claims)):
            raise ValueError("Supply a distinct, nonempty list of revised claims for each edited note")
        edits.append({
            "action": item["action"], "from_note_id": nid, "guid": guid64() if adding else old[1],
            "before": values, "after": revised, "modified_fields": list(accepted_fields),
            "revised_claims": [c.strip() for c in claims],
        })
    return {"deck": label, "deck_name": label.replace("::", "\x1f"), "deck_id": deck, "edits": edits}


def write_notes(collection, plan, verify_open, verify_before):
    """Use Anki operations and undo completed steps if verification fails."""
    Collection, _ = backend()
    col = Collection(str(collection))
    undo = None
    mutated = False
    try:
        verify_before(col)
        updates, additions = [], []
        for edit in plan["edits"]:
            original = col.get_note(edit["from_note_id"])
            if list(original.fields) != edit["before"]:
                raise ValueError("A note changed before Anki opened it")
            if edit["action"] == "add":
                note = col.new_note(original.note_type())
                note.guid = edit["guid"]
                note.tags = list(original.tags)
                additions.append(note)
            else:
                note = original
                updates.append(note)
            note["Front"], note["Back"] = edit["after"]
        undo = col.add_custom_undo_entry("Paideia reviewed edits")
        if updates:
            col.update_notes(updates)
            mutated = True
        for note in additions:
            col.add_note(note, plan["deck_id"])
            mutated = True
        verify_open(col)
        col.merge_undo_entries(undo)
    except Exception:
        if mutated:
            col.merge_undo_entries(undo)
            col.undo()
        raise
    finally:
        col.close()


def verify(before, after, plan):
    expected = {edit["guid"]: edit for edit in plan["edits"]}
    if len(expected) != len(plan["edits"]):
        raise ValueError("Duplicate expected note GUID")
    old = {row[0]: row for row in before["notes"]}
    fresh = {row[0]: row for row in after["notes"]}
    additions = [edit for edit in expected.values() if edit["action"] == "add"]
    if not set(old) <= set(fresh) or len(fresh) != len(old) + len(additions):
        raise ValueError("Unexpected note additions or removals")
    seen = {}
    for row in fresh.values():
        nid, guid, mid, fields, tags, flags, data = row
        edit = expected.get(guid)
        if not edit:
            if old.get(nid) != row:
                raise ValueError("An unrelated note changed")
            continue
        original = old[edit["from_note_id"]]
        if guid in seen or fields != "\x1f".join(edit["after"]) or mid != original[2]:
            raise ValueError("Revised note content or identity did not match")
        if edit["action"] == "update":
            if nid != original[0] or (tags, flags, data) != original[4:]:
                raise ValueError("Existing note metadata changed")
        elif nid in old or sorted(tags.split()) != sorted(original[4].split()):
            raise ValueError("Split card metadata did not match")
        seen[guid] = nid
    if set(seen) != set(expected):
        raise ValueError("An approved edit is missing from the readback")
    prior_cards = {r[0]: r for r in before["cards"]}
    current_cards = {r[0]: r for r in after["cards"]}
    if any(current_cards.get(key) != row for key, row in prior_cards.items()):
        raise ValueError("Existing card IDs or scheduling changed")
    new_cards = [row for key, row in current_cards.items() if key not in prior_cards]
    if (len(new_cards) != len(additions)
            or {row[1] for row in new_cards} != {seen[edit["guid"]] for edit in additions}
            or any(row[2] != plan["deck_id"] or row[4:6] != (0, 0) for row in new_cards)):
        raise ValueError("Unexpected new cards or new-card scheduling state")
    if any(after[key] != before[key] for key in before if key not in {"notes", "cards"}):
        raise ValueError("Review history or collection structure changed")
    by_note = {row[1]: row[0] for row in current_cards.values() if row[1] in set(seen.values())}
    return [{"note_id": seen[e["guid"]], "card_id": by_note[seen[e["guid"]]],
             "before_fingerprint": digest("\x1f".join(e["before"])) if e["action"] == "update" else None,
             "fields": e["after"], "revised_claims": e["revised_claims"]} for e in plan["edits"]]


def perform(path, before, plan):
    def opened_state(col):
        return {name: [tuple(bytes(value) if isinstance(value, list) else value for value in row)
                       for row in col.db.all(sql)]
                for name, sql in STATE_QUERIES.items()}

    def check_before(col):
        if opened_state(col) != before:
            raise ValueError("Collection changed before Anki opened it")

    def check_open(col):
        verify(before, opened_state(col), plan)

    write_notes(path, plan, check_open, check_before)
    return verify(before, state(path), plan)


def rehearse(collection, batch, run):
    _, guid64 = backend()
    collection = collection.resolve(strict=True)
    run.mkdir(parents=True)
    snapshot = run / "before.anki2"
    backup(collection, snapshot)
    before = state(snapshot)
    plan = make_plan(load(batch), before, guid64)
    copy = run / "rehearsal.anki2"
    shutil.copyfile(snapshot, copy)
    result = perform(copy, before, plan)
    write_json(run / "rehearsal.json", {
        "collection": str(collection), "snapshot_sha256": file_sha256(snapshot),
        "rehearsal_copy_sha256": file_sha256(copy),
        "backend": BACKEND_VERSION, "plan": plan, "verified_edits": len(result), "rehearsed_at": now(),
    })
    return {"review": str(run / "rehearsal.json"), "sha256": file_sha256(run / "rehearsal.json"),
            "verified_edits": len(result)}


def approve(run, expected_sha, reviewer):
    rehearsal = run / "rehearsal.json"
    if not reviewer.strip() or expected_sha != file_sha256(rehearsal):
        raise ValueError("Enter a reviewer and the exact SHA-256 of the reviewed rehearsal")
    with (run / "approval.json").open("x", encoding="utf-8") as stream:
        json.dump({"rehearsal_sha256": expected_sha, "reviewer": reviewer.strip(), "approved_at": now()}, stream)


@contextmanager
def applying(collection):
    lock = collection.with_name(collection.name + ".paideia-edit.lock")
    with lock.open("x", encoding="utf-8") as stream:
        stream.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def apply(run, review_db):
    rehearsal = run / "rehearsal.json"
    approval = load(run / "approval.json")
    if approval["rehearsal_sha256"] != file_sha256(rehearsal):
        raise ValueError("The rehearsal changed after approval")
    record = load(rehearsal)
    snapshot = run / "before.anki2"
    if record["backend"] != BACKEND_VERSION or record["snapshot_sha256"] != file_sha256(snapshot):
        raise ValueError("The approved backend or backup changed")
    collection = Path(record["collection"])
    plan = record["plan"]
    copy = run / "rehearsal.anki2"
    if record["rehearsal_copy_sha256"] != file_sha256(copy):
        raise ValueError("The verified rehearsal copy changed")
    before = state(snapshot)
    verify(before, state(copy), plan)
    receipt = run / "applied.json"
    with applying(collection):
        if (run / "queued.json").exists():
            raise ValueError("This batch already has a queue receipt")
        if receipt.exists():
            current = load(receipt)
            if (current["approval_sha256"] != file_sha256(run / "approval.json")
                    or current["review_db"] != str(review_db.resolve())):
                raise ValueError("Resume with the originally approved run and review database")
            live = state(collection)
            notes = {row[0]: row for row in live["notes"]}
            card_ids = {(row[0], row[1]) for row in live["cards"]}
            if any(notes.get(r["note_id"], (None,) * 4)[3] != "\x1f".join(r["fields"])
                   or (r["card_id"], r["note_id"]) not in card_ids
                   for r in current["revisions"]):
                raise ValueError("An applied note changed before queueing")
            revisions = current["revisions"]
        else:
            require_anki_closed()
            if state(collection) != before:
                raise ValueError("Collection changed after rehearsal. Rehearse and approve a fresh batch.")
            store = ReviewStore(review_db)
            store.check_revision_targets(plan["deck_name"], [
                (e["from_note_id"], digest("\x1f".join(e["before"])))
                for e in plan["edits"] if e["action"] == "update"
            ])
            revisions = perform(collection, before, plan)
            write_json(receipt, {"approval_sha256": file_sha256(run / "approval.json"),
                                 "review_db": str(review_db.resolve()), "verified_at": now(),
                                 "revisions": revisions})
        claim_ids = ReviewStore(review_db).enqueue_revisions(plan["deck_name"], revisions)
        summary = {"review_db": str(review_db.resolve()), "edited_notes": len(revisions),
                   "claim_ids": claim_ids, "queued_at": now()}
        write_json(run / "queued.json", summary)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("--collection", required=True, type=Path)
    inspect.add_argument("--deck", required=True)
    preview = commands.add_parser("rehearse")
    preview.add_argument("--collection", required=True, type=Path)
    preview.add_argument("--batch", required=True, type=Path)
    approval = commands.add_parser("approve")
    approval.add_argument("--sha256", required=True)
    approval.add_argument("--reviewer", required=True)
    commit = commands.add_parser("apply")
    commit.add_argument("--review-db", required=True, type=Path)
    for command in (preview, approval, commit):
        command.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            result = inspect_deck(args.collection, args.deck)
        elif args.command == "rehearse":
            result = rehearse(args.collection, args.batch, args.run)
        elif args.command == "approve":
            approve(args.run, args.sha256, args.reviewer)
            result = {"approved": args.sha256}
        else:
            result = apply(args.run, args.review_db)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
