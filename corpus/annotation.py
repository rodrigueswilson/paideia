"""Full-paragraph annotation sample for the reference set (proposal section 6).

Coverage needs every checkable claim of a paragraph, not just one target per
passage. ``sample`` picks paragraph units per split, reproducibly:

- the paragraphs that hold the anchors of the reference set's frozen items of
  that split (all of them for ``held_out``; a seeded subset for ``tuning``),
  so the earlier methods' candidates can be scored on the same paragraphs;
- plus a seeded random sample of other prose paragraphs with at least
  ``min_sentences`` sentences, which no earlier method was aimed at.

No paragraph is in both splits. ``template`` writes the private worksheet
(numbered sentences with their IDs) that an annotator fills in; ``merge`` adds
the finished items to a copy of the reference set. Both files contain source
text and belong under the Git-ignored ``data/`` directory.
"""

from __future__ import annotations

import json
from pathlib import Path
import random

from . import candidates, scorer

KIND = "paragraph_claim"


def _units(db) -> list[dict]:
    units = []
    for (extraction_id,) in db.execute("SELECT extraction_id FROM extractions ORDER BY extraction_id"):
        for unit in candidates.paragraph_units(db, extraction_id):
            units.append({**unit, "extraction_id": extraction_id})
    return units


def sample(db, reference: dict, *, seed: int, targets: dict[str, int | None], random_counts: dict[str, int],
           min_sentences: int = 2) -> dict:
    units = _units(db)
    position = {sentence_id: index for index, unit in enumerate(units) for sentence_id, _text in unit["sentences"]}
    index = scorer.SentenceIndex.from_store(db)
    anchored: dict[str, set[int]] = {}
    for item in reference["items"]:
        if item.get("kind") == KIND:
            continue
        aligned, _ = scorer.align_spans(index, item.get("spans"))
        for sentence_id in list(item.get("support") or []) + aligned:
            if sentence_id in position:
                anchored.setdefault(item["split"], set()).add(position[sentence_id])
    rng = random.Random(seed)
    chosen: dict[str, list[int]] = {}
    taken: set[int] = set()
    for split in sorted(targets):
        pool = sorted(anchored.get(split, set()) - taken)
        limit = targets[split]
        picked = pool if limit is None or limit >= len(pool) else sorted(rng.sample(pool, limit))
        chosen[split] = picked
        taken.update(pool)  # every anchored paragraph of a split stays out of the other split
    labels = {row[0]: row[1] for row in db.execute("SELECT node_id, label FROM nodes")}
    others = [i for i, unit in enumerate(units) if i not in taken and labels.get(unit["node_id"]) == "text"
              and len(unit["sentences"]) >= min_sentences]
    for split in sorted(random_counts):
        picked = sorted(rng.sample([i for i in others if i not in taken], random_counts[split]))
        chosen[split] = sorted(chosen.get(split, []) + picked)
        taken.update(picked)
    return {"seed": seed, "targets": targets, "random_counts": random_counts, "min_sentences": min_sentences,
            "paragraphs": {split: [{"node_id": units[i]["node_id"], "extraction_id": units[i]["extraction_id"],
                                    "anchored": i in anchored.get(split, set()),
                                    "sentences": len(units[i]["sentences"])} for i in picked]
                           for split, picked in chosen.items()}}


def template(db, chosen: dict) -> dict:
    """Worksheet: each sampled paragraph with its heading path and numbered sentences."""
    units = {unit["node_id"]: unit for unit in _units(db)}
    sheet = []
    for split, rows in chosen["paragraphs"].items():
        for number, row in enumerate(rows, 1):
            unit = units[row["node_id"]]
            sheet.append({"paragraph": f"{split}-{number:02d}", "split": split, "node_id": row["node_id"],
                          "anchored": row["anchored"], "heading_path": unit["heading_path"],
                          "sentences": [{"n": n, "sentence_id": sentence_id, "text": text}
                                        for n, (sentence_id, text) in enumerate(unit["sentences"], 1)],
                          "claims": []})
    return {"schema": "paideia.corpus.paragraph-annotation/1", "sample": {key: chosen[key] for key in
            ("seed", "targets", "random_counts", "min_sentences")}, "paragraphs": sheet}


def merge(reference: dict, sheet: dict) -> dict:
    """Reference set plus one item per annotated claim (kind ``paragraph_claim``).

    A claim is ``{"claim", "spans": [{"n", "quote"}], "attribution", "qualifiers"?}``,
    with ``n`` the sentence number in its paragraph.
    """
    items = [item for item in reference["items"] if item.get("kind") != KIND]
    paragraphs = []
    for paragraph in sheet["paragraphs"]:
        by_number = {row["n"]: row for row in paragraph["sentences"]}
        paragraphs.append({"id": paragraph["paragraph"], "split": paragraph["split"],
                           "node_id": paragraph["node_id"], "anchored": paragraph["anchored"],
                           "claims": len(paragraph["claims"])})
        for number, claim in enumerate(paragraph["claims"], 1):
            spans = []
            for span in claim["spans"]:
                row = by_number[span["n"]]
                if span["quote"] not in row["text"]:
                    raise ValueError(f"{paragraph['paragraph']} claim {number}: quote not in sentence {span['n']}")
                spans.append({"sentence_id": row["sentence_id"], "quote": span["quote"]})
            item = {"id": f"{paragraph['paragraph']}/{number}", "split": paragraph["split"], "kind": KIND,
                    "paragraph": paragraph["paragraph"], "node_id": paragraph["node_id"],
                    "claim": claim["claim"], "spans": spans,
                    "attribution": claim.get("attribution") or {"type": "own"}}
            if claim.get("qualifiers"):
                item["qualifiers"] = claim["qualifiers"]
            items.append(item)
    out = {key: value for key, value in reference.items() if key != "items"}
    out["paragraph_annotation"] = {"sample": sheet["sample"], "paragraphs": paragraphs}
    out["items"] = items
    return out


def write_new(path: Path, value: dict) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
