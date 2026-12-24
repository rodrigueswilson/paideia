"""Recorded concept merges, applied (D-075): which concept each concept now counts as, derived from the decisions.

The candidate rows are rebuilt whenever extraction runs again, and every decision is bound to their exact revisions
(D-042), so a merge is not written into ``concepts``, ``concept_definitions`` or ``concept_aliases``. It is resolved
here, on every read, from the latest ``concept_merge`` decisions that still count:

- Pairs decided ``merge`` join into groups; a chain (a = b, b = c) is one group.
- Each group has one kept concept, the **canonical** one: an accepted member first, then the member the most merge
  decisions named to keep, then the member with more quotes, then the label in alphabetical order.
- Every other member is **merged into** it. Its labels become the canonical concept's other labels, and its quotes
  count for it, each with its own quote decision.
- A merge decision on an older revision no longer counts (the pair changed), so its concepts fall apart again.

A pair decided ``reject`` whose two concepts still end up in one group, through other merges, is reported as a problem.
The group is still resolved, and the owner decides on the screen.

``reviewed`` gives the concepts after merging: every canonical concept that is accepted, with its other labels and the
accepted quotes of all its members. ``python -m corpus.concept_merging report`` lists the groups and problems;
``export`` writes the reviewed concepts to a JSON file. Both only read the store.
"""

from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from . import concept_review as R


class Resolution:
    def __init__(self, canonical: dict[str, str], groups: list[dict], problems: list[str]):
        self.canonical = canonical  # every concept in a group -> its group's kept concept
        self.groups = groups
        self.problems = problems

    def of(self, concept_id: str) -> str:
        return self.canonical.get(concept_id, concept_id)

    def members(self, concept_id: str) -> list[str]:
        """The concepts that count as this one (itself first), or just itself."""
        group = next((g for g in self.groups if g["canonical"] == self.of(concept_id)), None)
        return [group["canonical"], *group["merged"]] if group else [concept_id]


def _statuses(db) -> dict[str, str]:
    decided = R.latest(db, "concept")
    return {cid: R.state(decided.get(cid), rev) for cid, rev in db.execute("SELECT concept_id, revision FROM concepts")}


def resolve(db) -> Resolution:
    merges = [m for m in R.merge_queue(db)]
    decided = R.latest(db, "concept_merge")
    detail = {}
    if db.execute("SELECT 1 FROM pragma_table_info('decisions') WHERE name='detail_json'").fetchone():
        detail = {r[0]: json.loads(r[1] or "{}") for r in
                  db.execute("SELECT decision_id, detail_json FROM decisions WHERE target_kind='concept_merge'")}
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    joined = [m for m in merges if m["status"] == "merged"]
    for m in joined:
        parent[find(m["concept_a"])] = find(m["concept_b"])
    status = _statuses(db)
    labels = {cid: label for cid, label in db.execute("SELECT concept_id, pref_label FROM concepts")}
    quotes = dict(db.execute("SELECT concept_id, COUNT(*) FROM concept_definitions GROUP BY concept_id").fetchall())
    groups: dict[str, dict] = {}
    for m in joined:
        g = groups.setdefault(find(m["concept_a"]), {"members": set(), "votes": {}})
        g["members"] |= {m["concept_a"], m["concept_b"]}
        keep = detail.get(decided[m["merge_id"]]["decision_id"], {}).get("keep")
        if keep:
            g["votes"][keep] = g["votes"].get(keep, 0) + 1
    out, canonical = [], {}
    for g in groups.values():
        best = min(g["members"], key=lambda c: (status.get(c) != "accepted", -g["votes"].get(c, 0),
                                                -quotes.get(c, 0), labels[c].lower(), c))
        merged = sorted(g["members"] - {best}, key=lambda c: labels[c].lower())
        out.append({"canonical": best, "label": labels[best], "status": status.get(best, "candidate"),
                    "merged": merged, "merged_labels": [labels[c] for c in merged]})
        for c in g["members"]:
            canonical[c] = best
    out.sort(key=lambda g: g["label"].lower())
    problems = [f'"{m["label_a"]}" and "{m["label_b"]}" were decided different concepts, but other merges join them'
                for m in merges if m["status"] == "rejected" and m["concept_a"] in canonical
                and canonical.get(m["concept_b"]) == canonical[m["concept_a"]]]
    return Resolution(canonical, out, problems)


def reviewed(db, resolution: Resolution | None = None) -> list[dict]:
    """Accepted concepts after merging, each with its other labels and the accepted quotes of all its members."""
    res = resolution or resolve(db)
    status = _statuses(db)
    out = []
    for cid, label, scope in db.execute("SELECT concept_id, pref_label, scope_note FROM concepts ORDER BY concept_id"):
        if res.of(cid) != cid or status.get(cid) != "accepted":
            continue
        members = res.members(cid)
        names = {label.casefold()}
        other = []
        for m in members:
            rows = [r[0] for r in db.execute("SELECT pref_label FROM concepts WHERE concept_id=?", (m,))]
            rows += [r[0] for r in db.execute("SELECT label FROM concept_aliases WHERE concept_id=? ORDER BY label", (m,))]
            for name in rows:
                if name.casefold() not in names:
                    names.add(name.casefold())
                    other.append(name)
        quotes = []
        for m in members:
            for q in R.grouped_definitions(db, m):
                if q["status"] == "accepted":
                    quotes.append({"quote": q["quote"], "strength": q["strength"], "source": q["source"],
                                   "title": q["title"], "year": q["year"], "page": q["page"],
                                   "definition_ids": [d["definition_id"] for d in q["members"]], "from_concept": m})
        out.append({"concept_id": cid, "label": label, "other_labels": other, "scope_note": scope,
                    "merged": members[1:], "quotes": quotes})
    out.sort(key=lambda c: c["label"].lower())
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m corpus.concept_merging", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("report", "List the merge groups and any problems"),
                       ("export", "Write the reviewed concepts, merges applied, to a JSON file")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--db", required=True, type=Path)
        if name == "export":
            p.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        res = resolve(db)
        if args.command == "report":
            for g in res.groups:
                print(f'{g["label"]} [{g["status"]}] <- {"; ".join(g["merged_labels"])}')
            print(f"{len(res.groups)} groups, {sum(len(g['merged']) for g in res.groups)} concepts merged into "
                  f"another; {len(res.problems)} problems")
            for p in res.problems:
                print("  problem:", p)
            return
        concepts = reviewed(db, res)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"made_at": R.now(), "decision": "D-075", "concepts": concepts},
                                       ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        print(f"{len(concepts)} accepted concepts, {sum(len(c['quotes']) for c in concepts)} accepted quotes, "
              f"{sum(len(c['merged']) for c in concepts)} merged concepts folded in -> {args.out}")


if __name__ == "__main__":
    main()
