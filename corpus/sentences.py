"""Sentence stage: split body prose into sentences with exact offsets.

Docling often splits a paragraph at a page break into two text nodes (the
synthetic fixture shows this). A paragraph that ends without terminal
punctuation, followed on a later page by a node that starts in lower case, is
treated as one chain: sentences are split across the joint and a sentence
that spans it records both its start node and its end node.

Offsets always refer to the verbatim ``nodes.text``; ``sentences.text`` is the
normalized form of exactly that slice, so it can be re-derived and checked.
"""

from __future__ import annotations

import json

from . import text as textrules
from .store import stable_id

STAGE = "sentences"
VERSION = "1"
DEFAULT_PARAMS = {
    "prose_labels": ["text", "paragraph", "list_item", "caption", "footnote"],
    "continuable_labels": ["text", "paragraph"],
    "interrupting_labels": ["caption", "footnote"],
    "abbreviations": list(textrules.ABBREVIATIONS),
    "space_wraps": True,
}
JOINT = "\n"


def _charspans(node) -> list[tuple[int, int, int]] | None:
    """Return valid ``(start, end, page)`` partitions, or None to fall back to the node's pages."""
    boxes = json.loads(node["boxes_json"])
    if len(boxes) < 2 or any(box.get("charspan") is None for box in boxes):
        return None
    spans = [(box["charspan"][0], box["charspan"][1], box["page"]) for box in boxes]
    previous_end = 0
    for start, end, _ in spans:
        if not (previous_end <= start <= end <= len(node["text"])):
            return None
        previous_end = end
    return spans


def _segment_pages(node, start: int, end: int) -> tuple[list[int], str]:
    pages = json.loads(node["pages_json"])
    if not pages:
        return [], "none"
    spans = _charspans(node)
    if spans is None:
        return pages, "node_range"
    hit = [page for first, last, page in spans if first < end and start < last]
    return (list(dict.fromkeys(hit)), "charspan") if hit else (pages, "node_range")


def _can_continue(previous, node) -> bool:
    if previous["page_last"] is None or node["page_first"] is None or node["page_first"] <= previous["page_last"]:
        return False
    tail = previous["text"].rstrip()
    return textrules.ends_open(tail) and (textrules.starts_continuation(node["text"]) or tail.endswith("-"))


def chains(nodes, params) -> list[list]:
    """Group reading-order nodes into runs of text that belong to one paragraph."""
    prose, continuable = set(params["prose_labels"]), set(params["continuable_labels"])
    interrupting = set(params["interrupting_labels"])
    result, open_chain = [], None
    for node in nodes:
        if node["is_furniture"] or node["kind"] in ("picture", "table", "group"):
            continue
        label = node["label"]
        if node["kind"] == "text" and label in continuable and node["text"].strip():
            if open_chain and _can_continue(open_chain[-1], node):
                open_chain.append(node)
            else:
                open_chain = [node]
                result.append(open_chain)
            continue
        if node["kind"] == "text" and label in prose and node["text"].strip():
            result.append([node])
            if label in interrupting:
                continue
        open_chain = None
    return result


def sentence_rows(nodes, extraction_id: str, params: dict | None = None) -> list[dict]:
    params = {**DEFAULT_PARAMS, **(params or {})}
    found = []
    for chain in chains(nodes, params):
        bases, parts, position = [], [], 0
        for node in chain:
            bases.append(position)
            parts.append(node["text"])
            position += len(node["text"]) + len(JOINT)
        virtual = JOINT.join(parts)

        def locate(offset, *, end=False):
            probe = offset - 1 if end else offset
            index = max(i for i, base in enumerate(bases) if base <= probe)
            return index, offset - bases[index]

        for start, end in textrules.sentence_spans(virtual, params["abbreviations"]):
            first, local_start = locate(start)
            last, local_end = locate(end, end=True)
            pages, bases_used = [], []
            for index in range(first, last + 1):
                node = chain[index]
                segment_start = local_start if index == first else 0
                segment_end = local_end if index == last else len(node["text"])
                segment_pages, basis = _segment_pages(node, segment_start, segment_end)
                pages.extend(segment_pages)
                bases_used.append(basis)
            pages = sorted(dict.fromkeys(pages))
            basis = ("none" if not pages else
                     "charspan" if all(b == "charspan" for b in bases_used) else "node_range")
            start_node, end_node = chain[first], chain[last]
            found.append({
                "sentence_id": stable_id(extraction_id, "sentence", start_node["node_id"], local_start,
                                         end_node["node_id"], local_end),
                "extraction_id": extraction_id,
                "sort": (start_node["ordinal"], local_start),
                "node_id": start_node["node_id"], "char_start": local_start,
                "end_node_id": end_node["node_id"], "char_end": local_end,
                "node_ids_json": json.dumps([node["node_id"] for node in chain[first:last + 1]]),
                "text": textrules.normalize(virtual[start:end], space_wraps=params["space_wraps"]),
                "page_first": pages[0] if pages else None, "page_last": pages[-1] if pages else None,
                "pages_json": json.dumps(pages), "page_basis": basis,
                "crosses_page": int(len(pages) > 1), "crosses_node": int(first != last),
            })
    found.sort(key=lambda row: row.pop("sort"))
    for ordinal, row in enumerate(found):
        row["ordinal"] = ordinal
    return found


COLUMNS = ("sentence_id", "extraction_id", "ordinal", "node_id", "char_start", "end_node_id", "char_end",
           "node_ids_json", "text",
           "page_first", "page_last", "pages_json", "page_basis", "crosses_page", "crosses_node")


def load_nodes(db, extraction_id: str):
    return db.execute("""SELECT * FROM nodes WHERE extraction_id=? AND in_reading_order=1
                         ORDER BY ordinal""", (extraction_id,)).fetchall()


def store_sentences(db, extraction_id: str, rows: list[dict]) -> None:
    # The FTS index is left alone: the index stage rebuilds it whenever the sentences change.
    db.execute("DELETE FROM sentences WHERE extraction_id=?", (extraction_id,))
    placeholders = ",".join("?" for _ in COLUMNS)
    db.executemany(f"INSERT INTO sentences ({','.join(COLUMNS)}) VALUES ({placeholders})",
                   [tuple(row[column] for column in COLUMNS) for row in rows])


def raw_slice(db, sentence) -> str:
    """Rebuild the verbatim source text a sentence row was taken from."""
    node_ids = json.loads(sentence["node_ids_json"])
    texts = []
    for node_id in node_ids:
        texts.append(db.execute("SELECT text FROM nodes WHERE node_id=?", (node_id,)).fetchone()[0])
    if len(texts) == 1:
        return texts[0][sentence["char_start"]:sentence["char_end"]]
    return JOINT.join([texts[0][sentence["char_start"]:], *texts[1:-1], texts[-1][:sentence["char_end"]]])


def verify(db, extraction_id: str, params: dict | None = None) -> list[str]:
    """Return IDs of sentences whose stored text no longer matches their offsets."""
    params = {**DEFAULT_PARAMS, **(params or {})}
    bad = []
    for row in db.execute("SELECT * FROM sentences WHERE extraction_id=? ORDER BY ordinal", (extraction_id,)):
        if textrules.normalize(raw_slice(db, row), space_wraps=params["space_wraps"]) != row["text"]:
            bad.append(row["sentence_id"])
    return bad


def current_hash(db, extraction_id: str) -> str:
    from .store import hash_value
    return hash_value([list(row) for row in db.execute(
        f"SELECT {','.join(COLUMNS)} FROM sentences WHERE extraction_id=? ORDER BY ordinal", (extraction_id,))])


def run(db, extraction_id, params):
    rows = sentence_rows(load_nodes(db, extraction_id), extraction_id, params)
    store_sentences(db, extraction_id, rows)
    return {"sentences": len(rows), "crossing_page": sum(row["crosses_page"] for row in rows),
            "crossing_node": sum(row["crosses_node"] for row in rows),
            "output_hash": current_hash(db, extraction_id)}
