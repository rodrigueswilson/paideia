"""Bring the D-069 quote highlights in Zotero in line with a plan, through Zotero's local API (D-073).

This does what the pasted ``zotero-sync-highlights-*.js`` script does, from the same plan, without Run JavaScript:

- ``compare`` reads what Zotero holds and lists what a sync would add, update, leave and remove, and the problems
  that keep an item from being touched. It writes nothing; it is the dry run.
- ``apply`` writes those changes with the key from Zotero's standing grant for Paideia (D-036). It changes only
  items whose key is in the plan and that carry ``paideia-quote``; it creates an item only where its key is free and
  on the planned PDF attachment; every write carries the version it was read at, so an item changed in Zotero since
  is refused, not overwritten. It stops at the first failure. Each write is added to a record file as it happens.
- ``trial`` writes three accepted highlights again (delete, then create with the same key and data), to test the
  write path on highlights the owner can open and check.

The highlights are derived data: the plan can always make them again, and ``remove_all`` takes them all away.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import concept_review as R
from .quote_highlights import TAG

BATCH = 50  # objects per write request: the Zotero web API's limit, assumed for the local API


def item_json(h: dict) -> dict:
    """The Zotero item for one planned highlight, as the local API stores annotations."""
    return {
        "key": h["key"], "itemType": "annotation", "parentItem": h["attachmentKey"], "annotationType": "highlight",
        "annotationText": h["text"], "annotationComment": h["comment"], "annotationColor": h["color"],
        "annotationPageLabel": h["pageLabel"], "annotationSortIndex": h["sortIndex"],
        "annotationPosition": json.dumps(h["position"], separators=(",", ":")),
        "tags": [{"tag": t} for t in h["tags"]],
    }


def changes(h: dict, data: dict) -> dict:
    """The fields a sync changes on a highlight Zotero holds: colour, comment and tags, as the script does. Text and
    position cannot differ, because the key comes from the attachment, page and quote."""
    out = {}
    if data.get("annotationColor") != h["color"]:
        out["annotationColor"] = h["color"]
    if data.get("annotationComment") != h["comment"]:
        out["annotationComment"] = h["comment"]
    if sorted(t.get("tag") for t in data.get("tags", [])) != sorted(h["tags"]):
        out["tags"] = [{"tag": t} for t in h["tags"]]
    return out


def _flat(held: dict) -> dict[str, dict]:
    return {key: data for by_key in held.values() for key, data in by_key.items()}


def compare(result: dict, held: dict, lookup) -> dict:
    """What a sync would do. ``held`` is ``Readback._all()`` (the Paideia highlights Zotero holds, per attachment);
    ``lookup(key)`` gives the data of any Zotero item, or None when the key is free."""
    tagged = _flat(held)
    add, update, problems, same = [], [], [], 0
    pdf_ok: dict[str, bool] = {}
    for h in result["highlights"]:
        data = tagged.get(h["key"])
        if data is None:
            other = lookup(h["key"])
            if other is not None:
                problems.append(f"{h['key']}: key already used by another item; left alone")
                continue
            if h["attachmentKey"] not in pdf_ok:
                a = lookup(h["attachmentKey"])
                pdf_ok[h["attachmentKey"]] = bool(a and a.get("itemType") == "attachment"
                                                  and a.get("contentType") == "application/pdf")
            if not pdf_ok[h["attachmentKey"]]:
                problems.append(f"{h['key']}: no PDF attachment {h['attachmentKey']}")
                continue
            add.append(h)
        elif data.get("parentItem") != h["attachmentKey"] or data.get("itemType") != "annotation":
            problems.append(f"{h['key']}: key held by another attachment's item; left alone")
        else:
            change = changes(h, data)
            if change:
                update.append({"key": h["key"], "version": data["version"], "changes": change})
            else:
                same += 1
    remove = [{"key": r["key"], "version": tagged[r["key"]]["version"]}
              for r in result["remove"] if r["key"] in tagged and tagged[r["key"]].get("itemType") == "annotation"]
    return {"add": add, "update": update, "unchanged": same, "remove": remove, "problems": problems}


def summary(actions: dict) -> str:
    return (f"add {len(actions['add'])}, update {len(actions['update'])}, unchanged {actions['unchanged']}, "
            f"remove {len(actions['remove'])}, problems {len(actions['problems'])}")


class Record:
    """The write record beside the plan: every write as it happens, so a run that stops still leaves its trace."""

    def __init__(self, path: Path, plan_path: Path, mode: str):
        self.path = path
        self.data = {"decision": "D-073", "plan": str(plan_path), "mode": mode, "started_at": R.now(), "writes": []}
        self.save()

    def write(self, **entry):
        self.data["writes"].append({"at": R.now(), **entry})
        self.save()

    def finish(self, **fields):
        self.data.update(fields, finished_at=R.now())
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def _json(body) -> bytes:
    return json.dumps(body, ensure_ascii=False).encode()


def library_version(client) -> str:
    return client.request("/users/0/items?limit=1")[2]["Last-Modified-Version"]


def create(client, highlights: list[dict], record: Record) -> None:
    """Create highlights in batches. Each batch is refused if the library changed since its version was read, and
    must come back with exactly the keys sent."""
    version = library_version(client)
    for start in range(0, len(highlights), BATCH):
        batch = highlights[start:start + BATCH]
        _, result, headers = client.request("/users/0/items", "POST", _json([item_json(h) for h in batch]),
                                            {"Content-Type": "application/json",
                                             "If-Unmodified-Since-Version": str(version)})
        result = result if isinstance(result, dict) else {}
        made = {str(i): k for i, k in (result.get("success") or {}).items()}
        for i, h in enumerate(batch):
            record.write(action="add", key=h["key"], attachment=h["attachmentKey"], zotero_key=made.get(str(i)))
        wrong = [f"{h['key']} came back as {made.get(str(i))}" for i, h in enumerate(batch)
                 if made.get(str(i)) != h["key"]]
        if result.get("failed") or wrong:
            raise RuntimeError(f"Zotero refused or re-keyed highlights: failed={result.get('failed')} {wrong}")
        version = headers.get("Last-Modified-Version", version)


def apply(client, actions: dict, record: Record) -> dict:
    """Write the changes ``compare`` listed: creates, then updates, then removals. Stops at the first failure."""
    if actions["add"]:
        create(client, actions["add"], record)
    for u in actions["update"]:
        client.request(f"/users/0/items/{u['key']}", "PATCH", _json(u["changes"]),
                       {"Content-Type": "application/json", "If-Unmodified-Since-Version": str(u["version"])})
        record.write(action="update", key=u["key"], changes=u["changes"])
    for r in actions["remove"]:
        client.request(f"/users/0/items/{r['key']}", "DELETE", None,
                       {"If-Unmodified-Since-Version": str(r["version"])})
        record.write(action="remove", key=r["key"])
    return {"added": len(actions["add"]), "updated": len(actions["update"]), "unchanged": actions["unchanged"],
            "removed": len(actions["remove"]), "problems": actions["problems"]}


def trial_highlights(result: dict, count: int = 3) -> list[dict]:
    """The first three accepted highlights, as the D-069 trial script picks them."""
    return [h for h in result["highlights"] if h["state"] == "accepted"][:count]


def trial(client, result: dict, held: dict, lookup, record: Record) -> list[str]:
    """Write the trial highlights again through the API: a held one is deleted (only if it is the planned, tagged
    highlight on its attachment) and then created with the same key and data. Returns their keys."""
    tagged = _flat(held)
    chosen = trial_highlights(result)
    for h in chosen:
        data = tagged.get(h["key"])
        if data is None:
            if lookup(h["key"]) is not None:
                raise RuntimeError(f"{h['key']}: key already used by another item")
            continue
        if data.get("parentItem") != h["attachmentKey"] or data.get("itemType") != "annotation":
            raise RuntimeError(f"{h['key']}: key held by another attachment's item")
        client.request(f"/users/0/items/{h['key']}", "DELETE", None,
                       {"If-Unmodified-Since-Version": str(data["version"])})
        record.write(action="remove", key=h["key"], why="trial: written again")
    create(client, chosen, record)
    return [h["key"] for h in chosen]


def remove_all(client, result: dict, held: dict, record: Record) -> int:
    """Delete every highlight named in the plan (planned or to remove) that Zotero holds with ``paideia-quote``."""
    tagged = _flat(held)
    removed = 0
    for key in [h["key"] for h in result["highlights"]] + [r["key"] for r in result["remove"]]:
        data = tagged.get(key)
        if data and data.get("itemType") == "annotation" and TAG in {t.get("tag") for t in data.get("tags", [])}:
            client.request(f"/users/0/items/{key}", "DELETE", None,
                           {"If-Unmodified-Since-Version": str(data["version"])})
            record.write(action="remove", key=key, why="remove all")
            removed += 1
    return removed
