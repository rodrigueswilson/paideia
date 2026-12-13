"""Sentence stage: split body prose into sentences with exact offsets.

Docling often splits a paragraph at a page break into two text nodes (the
synthetic fixture shows this). A paragraph that ends without terminal
punctuation, followed on a later page by a node that starts in lower case, is
treated as one chain: sentences are split across the joint and a sentence
that spans it records both its start node and its end node.

Offsets always refer to the verbatim ``nodes.text``; ``sentences.text`` is the
normalized form of exactly that slice, so it can be re-derived and checked.

Page attribution inside one node uses Docling's per-page character spans.
Newer Docling removes a line-wrap hyphen when it merges a paragraph across a
page break but keeps counting the removed characters, so the spans overrun the
text. Such spans are repaired only when the repair is unique and confirmed by
the page's own PDF text: every segment must begin and end with letters found on
its page. Confirmed repairs are recorded as ``charspan_repaired``; anything
else falls back to the node's whole page range (``node_range``).
"""

from __future__ import annotations

from itertools import product
import json
import re

from . import text as textrules
from .store import stable_id

STAGE = "sentences"
VERSION = "3"
DEFAULT_PARAMS = {
    "prose_labels": ["text", "paragraph", "list_item", "caption", "footnote"],
    "continuable_labels": ["text", "paragraph"],
    "interrupting_labels": ["caption", "footnote"],
    "abbreviations": list(textrules.ABBREVIATIONS),
    "space_wraps": True,
    "max_removed_per_join": 3,
    "probe_letters": 24,
    "join_across_running_heads": True,
}
JOINT = "\n"


def _spans(node) -> list[tuple[int, int, int]] | None:
    boxes = json.loads(node["boxes_json"])
    if len(boxes) < 2 or any(box.get("charspan") is None for box in boxes):
        return None
    return [(box["charspan"][0], box["charspan"][1], box["page"]) for box in boxes]


def _valid(spans, length: int) -> bool:
    previous_end = 0
    for start, end, _ in spans:
        if not (previous_end <= start <= end <= length):
            return False
        previous_end = end
    return True


def letters(value: str) -> str:
    return re.sub(r"[^\w]|_|\d", "", value).casefold()


def _confirmed(text: str, spans, page_letters: dict, probe: int) -> bool:
    for start, end, page in spans:
        source = page_letters.get(page)
        segment = letters(text[start:end])
        if not source or not segment:
            return False
        if segment[:probe] not in source or segment[-probe:] not in source:
            return False
    return True


def _repaired(node, spans, page_letters: dict, params) -> list[tuple[int, int, int]] | None:
    """Shift page boundaries to undo characters removed at joins; None unless unique and confirmed."""
    text, joins = node["text"], len(spans) - 1
    overrun = spans[-1][1] - len(text)
    limit = params["max_removed_per_join"]
    if overrun <= 0 or overrun > limit * joins or joins > 4:
        return None
    found = set()
    for removed in product(range(limit + 1), repeat=joins):
        if sum(removed) != overrun:
            continue
        shifted, cumulative = [], 0
        for index, (start, end, page) in enumerate(spans):
            begin = start - cumulative
            if index < joins:
                cumulative += removed[index]
                finish = spans[index + 1][0] - cumulative
            else:
                finish = end - cumulative
            shifted.append((begin, finish, page))
        if _valid(shifted, len(text)) and _confirmed(text, shifted, page_letters, params["probe_letters"]):
            found.add(_by_page(text, shifted))
    # Repairs that differ only inside one page, or in which page a space belongs to, give the same pages.
    return list(found.pop()) if len(found) == 1 else None


def _by_page(text: str, spans) -> tuple[tuple[int, int, int], ...]:
    """Merge consecutive segments on the same page; move each page boundary past whitespace."""
    merged = []
    for start, end, page in spans:
        if merged and merged[-1][2] == page:
            merged[-1] = (merged[-1][0], end, page)
            continue
        if merged:
            while start < len(text) and text[start].isspace():
                start += 1
            merged[-1] = (merged[-1][0], start, merged[-1][2])
        merged.append((start, max(start, end), page))
    return tuple(merged)


def _charspans(node, page_letters=None, params=None) -> tuple[list[tuple[int, int, int]] | None, str]:
    """Return ``(start, end, page)`` partitions and their basis, or ``(None, "node_range")``."""
    spans = _spans(node)
    if spans is None:
        return None, "node_range"
    if _valid(spans, len(node["text"])):
        return spans, "charspan"
    repaired = _repaired(node, spans, page_letters or {}, {**DEFAULT_PARAMS, **(params or {})})
    return (repaired, "charspan_repaired") if repaired else (None, "node_range")


def _segment_pages(node, start: int, end: int, page_letters=None, params=None) -> tuple[list[int], str]:
    pages = json.loads(node["pages_json"])
    if not pages:
        return [], "none"
    spans, basis = _charspans(node, page_letters, params)
    if spans is None:
        return pages, "node_range"
    hit = [page for first, last, page in spans if first < end and start < last]
    return (list(dict.fromkeys(hit)), basis) if hit else (pages, "node_range")


def _can_continue(previous, node, after_furniture: bool = False) -> bool:
    """Whether ``node`` continues the paragraph that ``previous`` leaves open.

    Normally ``node`` must start on a later page. The one same-page case: ``previous``
    already runs onto that page and only page furniture (running heads, folios) lies
    between the two, as when Docling 2.154.0 ends a page-crossing paragraph at the
    new page's running head.
    """
    if previous["page_last"] is None or node["page_first"] is None:
        return False
    same_page_break = (after_furniture and node["page_first"] == previous["page_last"]
                       and previous["page_first"] is not None and previous["page_first"] < previous["page_last"])
    if node["page_first"] <= previous["page_last"] and not same_page_break:
        return False
    tail = previous["text"].rstrip()
    return textrules.ends_open(tail) and (textrules.starts_continuation(node["text"]) or tail.endswith("-"))


def chains(nodes, params) -> list[list]:
    """Group reading-order nodes into runs of text that belong to one paragraph."""
    prose, continuable = set(params["prose_labels"]), set(params["continuable_labels"])
    interrupting = set(params["interrupting_labels"])
    result, open_chain, after_furniture = [], None, False
    for node in nodes:
        if node["is_furniture"]:
            after_furniture = True
            continue
        if node["kind"] in ("picture", "table", "group"):
            continue
        skipped_furniture, after_furniture = after_furniture and params["join_across_running_heads"], False
        label = node["label"]
        if node["kind"] == "text" and label in continuable and node["text"].strip():
            if open_chain and _can_continue(open_chain[-1], node, skipped_furniture):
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


def sentence_rows(nodes, extraction_id: str, params: dict | None = None,
                  page_texts: dict[int, str] | None = None) -> list[dict]:
    """Split chains into sentences; ``page_texts`` (page number to PDF text) confirms span repairs."""
    params = {**DEFAULT_PARAMS, **(params or {})}
    page_letters = {page: letters(value) for page, value in (page_texts or {}).items()}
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
                segment_pages, basis = _segment_pages(node, segment_start, segment_end, page_letters, params)
                pages.extend(segment_pages)
                bases_used.append(basis)
            pages = sorted(dict.fromkeys(pages))
            basis = ("none" if not pages else
                     "node_range" if "node_range" in bases_used or "none" in bases_used else
                     "charspan_repaired" if "charspan_repaired" in bases_used else "charspan")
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


def page_texts(db, extraction_id: str) -> dict[int, str]:
    return {row[0]: row[1] for row in db.execute(
        """SELECT local_page, pdf_text FROM pages WHERE document_id=
           (SELECT document_id FROM extractions WHERE extraction_id=?)""", (extraction_id,))}


def run(db, extraction_id, params):
    rows = sentence_rows(load_nodes(db, extraction_id), extraction_id, params, page_texts(db, extraction_id))
    store_sentences(db, extraction_id, rows)
    return {"sentences": len(rows), "crossing_page": sum(row["crosses_page"] for row in rows),
            "crossing_node": sum(row["crosses_node"] for row in rows),
            "repaired_spans": sum(row["page_basis"] == "charspan_repaired" for row in rows),
            "output_hash": current_hash(db, extraction_id)}
