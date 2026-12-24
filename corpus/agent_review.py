"""Agent review of the open R3 concepts (D-074).

- ``export`` writes evidence packs, one file per batch of open concepts in the review screen's order. Each concept
  comes with its label, aliases, scope note and quotes. Each quote has its source, page, strength, the text around
  it in its unit, and ``page_checked``: whether the D-069 highlight plan found it exactly once on its PDF page in the
  Zotero copy. Packs go to Git-ignored ``data/retrieval/agent-review/``. Nothing is written to the store.
- ``record`` reads an agent's verdicts for a batch and records them through ``concept_review.review_concept``, the
  only writer, as reviewer ``agent``. Without ``--apply`` it is a dry run that checks every verdict against the
  current store. It refuses a verdict whose concept changed or is no longer open, a quote accept on a quote that is
  not page-checked, and a decision on a quote someone already decided. Before the first write of a day it copies
  the store to ``interference.pre-agent-review-<date>.sqlite``. Every write goes into a record file, and the result
  is read back.

Verdict file: ``{"batch": ..., "verdicts": [{"concept_id", "revision", "decision": "accept"|"reject"|"defer",
"reason": <reject code>, "rationale", "quotes": {<quote id>: "accept"|"reject"}}]}``. A quote id is the first
definition id of the grouped quote on the screen; its decision covers every definition in the group.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from . import concept_review as R

REVIEWER = "agent"
CONTEXT = 400  # letters of unit text shown before and after a quote


def page_checked_ids(plan: dict) -> set[str]:
    """Definition ids whose quote the highlight plan placed exactly once on its PDF page."""
    return {d for h in plan["highlights"] for d in h.get("definitionIds", [])}


def _context(db, unit_id: str, start: int, end: int) -> dict:
    row = db.execute("SELECT * FROM units WHERE unit_id=?", (unit_id,)).fetchone()
    row = dict(zip(row.keys(), row))
    text = row.get("text") or ""
    return {"before": text[max(0, start - CONTEXT):start], "after": text[end:end + CONTEXT],
            "heading": row.get("heading_path")}


def pack(db, concept_id: str, checked: set[str]) -> dict:
    c = R.concept_detail(db, concept_id)
    quotes = []
    for g in c["definitions"]:
        members = g["members"]
        quotes.append({
            "quote_id": members[0]["definition_id"], "quote": g["quote"], "strength": g["strength"],
            "found_by": g["found_by"], "source": g["source"], "title": g["title"], "year": g["year"],
            "page": g["page"], "status": g["status"],
            "page_checked": any(m["definition_id"] in checked for m in members),
            "left_out_at_page_break": g["skipped"], **_context(db, g["unit_id"], g["char_start"], g["char_end"]),
        })
    return {"concept_id": concept_id, "revision": c["revision"], "label": c["pref_label"], "origin": c["origin"],
            "aliases": c["aliases"], "scope_note": c["scope_note"], "status": c["status"], "quotes": quotes}


def open_concepts(db) -> list[dict]:
    return [c for c in R.concept_queue(db) if c["status"] == "candidate"]


def export(db, plan: dict, out: Path, size: int, start: int = 0, batches: int | None = None) -> list[Path]:
    checked = page_checked_ids(plan)
    todo = open_concepts(db)[start:]
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, i in enumerate(range(0, len(todo), size)):
        if batches is not None and n >= batches:
            break
        name = f"batch-{(start + i) // size + 1:03d}"
        concepts = [pack(db, c["concept_id"], checked) for c in todo[i:i + size]]
        path = out / f"{name}.json"
        path.write_text(json.dumps({"batch": name, "made_at": R.now(), "decision": "D-074", "concepts": concepts},
                                   ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def check(db, verdicts: list[dict], checked: set[str]) -> tuple[list[dict], list[str]]:
    """The verdicts that can be recorded, as ``review_concept`` arguments, and the problems with the others."""
    ready, problems = [], []
    for v in verdicts:
        cid = v.get("concept_id")
        c = R.concept_detail(db, cid) if cid else None
        if c is None:
            problems.append(f"{cid}: no such concept")
            continue
        label = c["pref_label"]
        if c["revision"] != v.get("revision"):
            problems.append(f"{label}: changed since the pack was made")
            continue
        if c["status"] != "candidate":
            problems.append(f"{label}: no longer open ({c['status']})")
            continue
        if v.get("decision") not in ("accept", "reject", "defer"):
            problems.append(f"{label}: unknown decision {v.get('decision')!r}")
            continue
        if not (v.get("rationale") or "").strip():
            problems.append(f"{label}: no rationale")
            continue
        if v["decision"] == "reject" and v.get("reason") not in R.REJECT_REASONS:
            problems.append(f"{label}: reject without a reason code")
            continue
        groups = {g["members"][0]["definition_id"]: g for g in c["definitions"]}
        definitions, bad = {}, []
        for qid, choice in (v.get("quotes") or {}).items():
            g = groups.get(qid)
            if g is None or choice not in ("accept", "reject"):
                bad.append(f"{qid}: unknown quote or choice")
                continue
            if g["status"] != "candidate":
                continue  # already decided (by the owner or earlier): left as it is
            if choice == "accept" and not any(m["definition_id"] in checked for m in g["members"]):
                bad.append(f"{qid}: accept on a quote that is not page-checked")
                continue
            for m in g["members"]:
                definitions[m["definition_id"]] = (choice, m["revision"])
        if bad:
            problems.append(f"{label}: " + "; ".join(bad))
            continue
        if v["decision"] == "accept":
            held = any(g["status"] == "accepted" for g in c["definitions"])
            if not held and not any(choice == "accept" for choice, _ in definitions.values()):
                problems.append(f"{label}: accept without an accepted quote")
                continue
        ready.append({"concept_id": cid, "label": label, "revision": c["revision"], "decision": v["decision"],
                      "definitions": definitions, "rationale": v["rationale"].strip(), "reason": v.get("reason", "")})
    return ready, problems


def backup(db_path: Path, tag: str = "agent-review") -> Path:
    target = db_path.with_name(f"interference.pre-{tag}-{datetime.now():%Y%m%d}.sqlite")
    if not target.exists():
        with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
    return target


def record(db, ready: list[dict], log_path: Path) -> list[dict]:
    log = []
    for r in ready:
        ids = R.review_concept(db, concept_id=r["concept_id"], revision=r["revision"], decision=r["decision"],
                               definitions=r["definitions"], reviewer=REVIEWER, rationale=r["rationale"],
                               reason=r["reason"] if r["decision"] == "reject" else "")
        log.append({"concept_id": r["concept_id"], "label": r["label"], "decision": r["decision"],
                    "quotes": {k: v[0] for k, v in r["definitions"].items()}, "decision_ids": ids})
        log_path.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return log


def readback(db, log: list[dict]) -> dict:
    states = {"accept": "accepted", "reject": "rejected", "defer": "deferred"}
    wrong = [e["label"] for e in log
             if R.concept_detail(db, e["concept_id"])["status"] != states[e["decision"]]]
    return {"recorded": len(log), "state_matches": len(log) - len(wrong), "wrong": wrong}


# ---- merge proposals (D-074 extension) ------------------------------------------------------------------------

def _side(db, concept_id: str) -> dict:
    c = R.concept_detail(db, concept_id)
    quotes = sorted(c["definitions"], key=lambda g: (g["status"] != "accepted", g["strength"] != "defines",
                                                      len(g["quote"])))[:3]
    return {"concept_id": concept_id, "label": c["pref_label"], "status": c["status"], "origin": c["origin"],
            "aliases": c["aliases"], "scope_note": c["scope_note"], "n_quotes": len(c["definitions"]),
            "quotes": [{"quote": g["quote"][:400], "status": g["status"], "title": g["title"], "year": g["year"]}
                       for g in quotes]}


def export_merges(db, out: Path, size: int) -> list[Path]:
    todo = [m for m in R.merge_queue(db) if m["status"] == "candidate"]
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, i in enumerate(range(0, len(todo), size)):
        name = f"merges-{n + 1:03d}"
        items = [{"merge_id": m["merge_id"], "revision": m["revision"], "method": m["method"],
                  "relation": m["relation"], "score": m["score"], "a": _side(db, m["concept_a"]),
                  "b": _side(db, m["concept_b"])} for m in todo[i:i + size]]
        path = out / f"{name}.json"
        path.write_text(json.dumps({"batch": name, "made_at": R.now(), "decision": "D-074", "merges": items},
                                   ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def check_merges(db, verdicts: list[dict]) -> tuple[list[dict], list[str]]:
    queue = {m["merge_id"]: m for m in R.merge_queue(db)}
    ready, problems = [], []
    for v in verdicts:
        m = queue.get(v.get("merge_id"))
        if m is None:
            problems.append(f"{v.get('merge_id')}: no such merge proposal")
            continue
        name = f"{m['label_a']} / {m['label_b']}"
        if m["revision"] != v.get("revision"):
            problems.append(f"{name}: changed since the pack was made")
        elif m["status"] != "candidate":
            problems.append(f"{name}: no longer open ({m['status']})")
        elif v.get("decision") not in ("merge", "reject", "defer"):
            problems.append(f"{name}: unknown decision {v.get('decision')!r}")
        elif not (v.get("rationale") or "").strip():
            problems.append(f"{name}: no rationale")
        elif v["decision"] == "merge" and v.get("keep") not in (m["concept_a"], m["concept_b"]):
            problems.append(f"{name}: merge without a kept concept of the pair")
        else:
            ready.append({"merge_id": m["merge_id"], "label": name, "revision": m["revision"],
                          "decision": v["decision"], "keep": v.get("keep", "") if v["decision"] == "merge" else "",
                          "rationale": v["rationale"].strip()})
    return ready, problems


def record_merges(db, ready: list[dict], log_path: Path) -> list[dict]:
    log = []
    for r in ready:
        decision_id = R.review_merge(db, merge_id=r["merge_id"], revision=r["revision"], decision=r["decision"],
                                     reviewer=REVIEWER, keep=r["keep"], rationale=r["rationale"])
        log.append({**r, "decision_id": decision_id})
        log_path.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return log


def readback_merges(db, log: list[dict]) -> dict:
    states = {"merge": "merged", "reject": "rejected", "defer": "deferred"}
    queue = {m["merge_id"]: m for m in R.merge_queue(db)}
    wrong = [e["label"] for e in log if queue[e["merge_id"]]["status"] != states[e["decision"]]]
    return {"recorded": len(log), "state_matches": len(log) - len(wrong), "wrong": wrong}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("export", help="Write evidence packs for open concepts (read-only)")
    e.add_argument("--db", required=True, type=Path)
    e.add_argument("--plan", required=True, type=Path, help="The latest D-069 highlight plan")
    e.add_argument("--out", required=True, type=Path)
    e.add_argument("--size", type=int, default=25)
    e.add_argument("--start", type=int, default=0, help="Skip this many open concepts")
    e.add_argument("--batches", type=int)
    r = sub.add_parser("record", help="Check, and with --apply record, an agent's verdicts")
    r.add_argument("--db", required=True, type=Path)
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--verdicts", required=True, type=Path)
    r.add_argument("--apply", action="store_true")
    em = sub.add_parser("export-merges", help="Write evidence packs for open merge proposals (read-only)")
    em.add_argument("--db", required=True, type=Path)
    em.add_argument("--out", required=True, type=Path)
    em.add_argument("--size", type=int, default=30)
    rm = sub.add_parser("record-merges", help="Check, and with --apply record, an agent's merge verdicts")
    rm.add_argument("--db", required=True, type=Path)
    rm.add_argument("--verdicts", required=True, type=Path)
    rm.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "export-merges":
        with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for path in export_merges(db, args.out, args.size):
                print(path)
        return
    if args.command == "record-merges":
        verdicts = json.loads(args.verdicts.read_text(encoding="utf-8"))["verdicts"]
        mode = "rw" if args.apply else "ro"
        with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode={mode}", uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            ready, problems = check_merges(db, verdicts)
            count = {d: sum(x["decision"] == d for x in ready) for d in ("merge", "reject", "defer")}
            print(f"{'Recording' if args.apply else 'Dry run, nothing written'}: {len(ready)} of {len(verdicts)} "
                  f"merge proposals {count}; {len(problems)} problems")
            for p in problems:
                print("  problem:", p)
            if not args.apply:
                return
            print("Backup:", backup(args.db, "agent-merges"))
            log_path = args.verdicts.with_name(args.verdicts.stem + "-recorded.json")
            log = record_merges(db, ready, log_path)
            print(json.dumps(readback_merges(db, log)), "\nRecord:", log_path)
        return
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    if args.command == "export":
        with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for path in export(db, plan, args.out, args.size, args.start, args.batches):
                print(path)
        return
    verdicts = json.loads(args.verdicts.read_text(encoding="utf-8"))["verdicts"]
    mode = "rw" if args.apply else "ro"
    with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode={mode}", uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        ready, problems = check(db, verdicts, page_checked_ids(plan))
        count = {d: sum(x["decision"] == d for x in ready) for d in ("accept", "reject", "defer")}
        quotes = {d: sum(c == d for x in ready for c, _ in x["definitions"].values()) for d in ("accept", "reject")}
        print(f"{'Recording' if args.apply else 'Dry run, nothing written'}: {len(ready)} of {len(verdicts)} "
              f"concepts {count}; definitions {quotes}; {len(problems)} problems")
        for p in problems:
            print("  problem:", p)
        if not args.apply:
            return
        print("Backup:", backup(args.db))
        log_path = args.verdicts.with_name(args.verdicts.stem + "-recorded.json")
        log = record(db, ready, log_path)
        print(json.dumps(readback(db, log)), "\nRecord:", log_path)


if __name__ == "__main__":
    main()
