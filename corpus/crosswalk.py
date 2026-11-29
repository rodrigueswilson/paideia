"""Sentence map between two extractions of the same PDF, e.g. before and after a Docling upgrade.

Sentence IDs depend on the extraction, so an upgrade gives every sentence a new
ID. The map lets a record that holds an old sentence ID find the new sentence(s)
without guessing:

- sentences are paired in reading order (``difflib`` over folded texts);
- ``identical``: same text; ``typographic``: same text once quotation marks,
  case and whitespace are folded (``scorer.typographic``);
- in the gaps, neighbouring sentences are joined on either side until both sides
  read the same: ``split`` (1 to n), ``merged`` (n to 1), ``regrouped`` (n to m);
- what is left is ``edited`` (a 1-to-1 pair of very similar texts), ``removed``
  or ``added``. These, and any group whose pages differ, are marked for review.

Old extractions are never changed or deleted; the map only adds rows.
"""

from __future__ import annotations

import difflib
import json

from .runner import Stage, run_stage
from .scorer import typographic
from .store import canonical, hash_value

STAGE = "map"
VERSION = "1"
DEFAULT_PARAMS = {"min_edited_ratio": 0.9, "max_group": 8}
REVIEW = {"edited", "removed", "added"}


def _key(text: str) -> str:
    return typographic(text)[0]


def sentences(db, extraction_id: str) -> list[dict]:
    rows = db.execute("SELECT sentence_id, text, pages_json FROM sentences WHERE extraction_id=? ORDER BY ordinal",
                      (extraction_id,)).fetchall()
    return [{"id": row[0], "text": row[1], "pages": json.loads(row[2]), "key": _key(row[1])} for row in rows]


def _group(old: list[dict], new: list[dict], relation: str | None = None) -> dict:
    if relation is None:
        relation = ("identical" if len(old) == len(new) == 1 and old[0]["text"] == new[0]["text"]
                    else "typographic" if len(old) == len(new) == 1
                    else "split" if len(old) == 1 else "merged" if len(new) == 1 else "regrouped")
    pages_agree = (None if not old or not new else
                   int({p for s in old for p in s["pages"]} == {p for s in new for p in s["pages"]}))
    return {"relation": relation, "from": [s["id"] for s in old], "to": [s["id"] for s in new],
            "pages_agree": pages_agree, "needs_review": int(relation in REVIEW or pages_agree == 0)}


def _regroup(old: list[dict], new: list[dict], params: dict) -> list[dict]:
    """Pair the sentences of one gap by joining neighbours until both sides read the same."""
    groups, i, j = [], 0, 0
    while i < len(old) and j < len(new):
        a, b, gi, gj = old[i]["key"], new[j]["key"], 1, 1
        while a != b and gi + gj <= params["max_group"]:
            if len(a) < len(b) and b.startswith(a) and i + gi < len(old):
                a += old[i + gi]["key"]
                gi += 1
            elif len(b) < len(a) and a.startswith(b) and j + gj < len(new):
                b += new[j + gj]["key"]
                gj += 1
            else:
                break
        if a == b:
            groups.append(_group(old[i:i + gi], new[j:j + gj]))
            i, j = i + gi, j + gj
        elif (k := _similar(old, i, new[j]["key"], params["min_edited_ratio"])) is not None:
            # a close variant of this new sentence is old[k]; the old sentences before it were removed
            groups += [_group([s], [], "removed") for s in old[i:k]] + [_group([old[k]], [new[j]], "edited")]
            i, j = k + 1, j + 1
        elif not _ahead(old, i, new[j]["key"]) and (
                _ahead(new, j, old[i]["key"]) or _similar(new, j + 1, old[i]["key"], params["min_edited_ratio"]) is not None):
            # this old sentence's counterpart comes later on the new side, so new[j] was added
            groups.append(_group([], [new[j]], "added"))
            j += 1
        else:
            groups.append(_group([old[i]], [], "removed"))
            i += 1
    groups += [_group([s], [], "removed") for s in old[i:]] + [_group([], [s], "added") for s in new[j:]]
    return groups


def _similar(side: list[dict], start: int, key: str, threshold: float) -> int | None:
    """First position from ``start`` whose folded text is at least ``threshold`` similar to ``key``."""
    for k in range(start, len(side)):
        matcher = difflib.SequenceMatcher(None, side[k]["key"], key, autojunk=False)
        if matcher.real_quick_ratio() >= threshold and matcher.quick_ratio() >= threshold \
                and matcher.ratio() >= threshold:
            return k
    return None


def _ahead(old: list[dict], i: int, key: str) -> bool:
    return any(s["key"] and (s["key"] == key or key.startswith(s["key"])) for s in old[i + 1:])


def map_extractions(old: list[dict], new: list[dict], params: dict | None = None) -> list[dict]:
    """Groups covering every sentence of both lists exactly once, in reading order."""
    params = {**DEFAULT_PARAMS, **(params or {})}
    matcher = difflib.SequenceMatcher(None, [s["key"] for s in old], [s["key"] for s in new], autojunk=False)
    groups = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            groups += [_group([old[i]], [new[j]]) for i, j in zip(range(i1, i2), range(j1, j2))]
        else:
            groups += _regroup(old[i1:i2], new[j1:j2], params)
    return groups


def counts(groups: list[dict]) -> dict:
    by_relation = {}
    for group in groups:
        by_relation[group["relation"]] = by_relation.get(group["relation"], 0) + 1
    return {"groups": len(groups), "by_relation": dict(sorted(by_relation.items())),
            "needs_review": sum(group["needs_review"] for group in groups),
            "from_sentences_mapped": sum(len(g["from"]) for g in groups if g["to"]),
            "from_sentences": sum(len(g["from"]) for g in groups)}


def build_map(db, from_extraction_id: str, to_extraction_id: str, *, from_db=None, params=None,
              force: bool = False) -> dict:
    """Map the sentences of ``from_extraction_id`` (in ``from_db``, default ``db``) to ``to_extraction_id``.

    The map is stored in ``db``, beside the target extraction, and recorded as a ``map`` run.
    """
    params = {**DEFAULT_PARAMS, **(params or {})}
    old, new = sentences(from_db or db, from_extraction_id), sentences(db, to_extraction_id)
    if not old or not new:
        raise ValueError("Both extractions need sentences; run the sentence stage first")

    def run(store, _subject, stage_params):
        groups = map_extractions(old, new, stage_params)
        store.execute("DELETE FROM sentence_map WHERE from_extraction_id=? AND to_extraction_id=?",
                      (from_extraction_id, to_extraction_id))
        store.execute("DELETE FROM sentence_map_members WHERE from_extraction_id=? AND to_extraction_id=?",
                      (from_extraction_id, to_extraction_id))
        run_id = store.execute("SELECT run_id FROM runs WHERE status='running' AND stage=? AND subject=? "
                               "ORDER BY rowid DESC LIMIT 1", (STAGE, _subject)).fetchone()[0]
        for number, group in enumerate(groups):
            store.execute("INSERT INTO sentence_map VALUES (?,?,?,?,?,?,?,?,?)",
                          (from_extraction_id, to_extraction_id, number, group["relation"], canonical(group["from"]),
                           canonical(group["to"]), group["pages_agree"], group["needs_review"], run_id))
            store.executemany("INSERT INTO sentence_map_members VALUES (?,?,?,?,?)",
                              [(from_extraction_id, to_extraction_id, side, sentence_id, number)
                               for side in ("from", "to") for sentence_id in group[side]])
        return {**counts(groups), "output_hash": hash_value(groups)}

    def stored(store, _subject):
        return hash_value([{"relation": r[0], "from": json.loads(r[1]), "to": json.loads(r[2]),
                            "pages_agree": r[3], "needs_review": r[4]} for r in store.execute(
            """SELECT relation, from_ids_json, to_ids_json, pages_agree, needs_review FROM sentence_map
               WHERE from_extraction_id=? AND to_extraction_id=? ORDER BY group_no""",
            (from_extraction_id, to_extraction_id))])

    stage = Stage(STAGE, VERSION, run, params, output_check=stored)
    subject = hash_value({"from": from_extraction_id, "to": to_extraction_id})
    inputs = hash_value([[[s["id"], s["text"], s["pages"]] for s in old], [[s["id"], s["text"], s["pages"]] for s in new]])
    result = run_stage(db, stage, subject, inputs, force=force)
    return {"from_extraction_id": from_extraction_id, "to_extraction_id": to_extraction_id, **result}


def follow(db, sentence_id: str, to_extraction_id: str) -> dict | None:
    """Where an old sentence went: its group's relation, new sentence IDs and review flag."""
    row = db.execute("""SELECT m.relation, m.to_ids_json, m.from_ids_json, m.pages_agree, m.needs_review
                        FROM sentence_map_members x JOIN sentence_map m
                          ON m.from_extraction_id=x.from_extraction_id AND m.to_extraction_id=x.to_extraction_id
                         AND m.group_no=x.group_no
                        WHERE x.side='from' AND x.sentence_id=? AND x.to_extraction_id=?""",
                     (sentence_id, to_extraction_id)).fetchone()
    if row is None:
        return None
    return {"relation": row[0], "to": json.loads(row[1]), "group_from": json.loads(row[2]),
            "pages_agree": None if row[3] is None else bool(row[3]), "needs_review": bool(row[4])}
