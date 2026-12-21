"""Retrieval layer (D-061): zones, search units (chunks and table rows), unit FTS and search.

The tables here are created only by ``ensure_schema`` on stores built for
retrieval, so opening any existing corpus store with ``store.connect`` is
unchanged. Every row is derived from ``nodes`` and the stored Docling export
and can be rebuilt. ``nodes.text`` stays verbatim: symbol-font repairs (see
``ipa_remap``) change only ``units.search_text``.
"""

from __future__ import annotations

import json
import re

from . import ipa_remap, page_breaks
from .search import sanitize
from .store import hash_value, stable_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_meta (
    document_id TEXT PRIMARY KEY REFERENCES documents(document_id),
    zotero_item_key TEXT NOT NULL,
    title TEXT, item_type TEXT, year INTEGER, doi TEXT,
    batch TEXT                                   -- owner-named group, e.g. an import batch
);
CREATE TABLE IF NOT EXISTS node_zones (
    node_id TEXT PRIMARY KEY REFERENCES nodes(node_id),
    extraction_id TEXT NOT NULL,
    zone TEXT NOT NULL CHECK(zone IN ('front','body','references','appendix','index','furniture')),
    lang TEXT NOT NULL CHECK(lang IN ('en','pt','mixed','und'))
);
CREATE INDEX IF NOT EXISTS idx_node_zones_extraction ON node_zones(extraction_id, zone);
CREATE TABLE IF NOT EXISTS units (
    unit_id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES extractions(extraction_id),
    kind TEXT NOT NULL CHECK(kind IN ('chunk','table_row')),
    ordinal INTEGER NOT NULL,
    zone TEXT NOT NULL,
    lang TEXT NOT NULL,
    heading_path TEXT NOT NULL,                  -- JSON list
    text TEXT NOT NULL,                          -- verbatim Docling text of the unit
    search_text TEXT NOT NULL,                   -- breadcrumb + text, with reviewed glyph repairs applied
    node_ids_json TEXT NOT NULL,                 -- [{node_id, start, end}] offsets into nodes.text when exact
    locators_json TEXT NOT NULL,                 -- [{node_id, page, bbox, charspan}]
    token_estimate INTEGER NOT NULL,
    has_table INTEGER NOT NULL CHECK(has_table IN (0,1)),
    UNIQUE(extraction_id, kind, ordinal)
);
CREATE TABLE IF NOT EXISTS unit_repairs (        -- every glyph substitution, for review
    unit_id TEXT NOT NULL REFERENCES units(unit_id),
    codepoint TEXT NOT NULL, replacement TEXT NOT NULL, count INTEGER NOT NULL,
    remap_sha256 TEXT NOT NULL,
    PRIMARY KEY(unit_id, codepoint)
);
CREATE VIRTUAL TABLE IF NOT EXISTS unit_fts USING fts5(
    unit_id UNINDEXED, extraction_id UNINDEXED, search_text,
    tokenize='porter unicode61 remove_diacritics 2'
);
"""

ZONES_STAGE, ZONES_VERSION = "zones", "4"
UNITS_STAGE, UNITS_VERSION = "units", "4"  # 4: page joins kept together (D-071)
REFERENCES = re.compile(r"^\s*(?:[\dIVX]+\.?\s*)?(references?|bibliography|works cited|literature cited|"
                        r"refer[eê]ncias(?: bibliogr[aá]ficas)?|bibliografia|referencias)\s*:?\s*$", re.I)
APPENDIX = re.compile(r"^\s*(?:[\dIVX]+\.?\s*)?(appendix|appendices|anexos?|ap[eê]ndices?|supplementary)\b", re.I)
ROMAN = re.compile(r"^[ivxlcdm]+$", re.I)
INDEX = re.compile(r"^\s*((name|subject|author|general|language)\s+)?index(es)?\s*$", re.I)
FRONT = re.compile(r"^\s*(abstract|resumo|resumen|r[ée]sum[ée]|key\s*words|keywords|palavras[- ]chave)\b", re.I)
PT_WORDS = frozenset("de que não uma para com os das dos em é da do como mais ou se foi são pelo pela nos nas entre".split())
EN_WORDS = frozenset("the of and to is that in for with are this was were by on as be which from".split())
ZONE_PARAMS = {"references": REFERENCES.pattern, "index": INDEX.pattern, "trailing_citations": 5, "appendix": APPENDIX.pattern, "front": FRONT.pattern,
               "lang_min_words": 8}
ORPHAN_LABELS = {"text", "section_header", "title", "list_item", "code", "paragraph", "footnote", "caption"}
ORPHAN_ORDINAL = 1_000_000
UNIT_PARAMS = {"orphan_min_chars": 40, "title_min_spread": 0.5, "chunker": "docling_core.HybridChunker", "max_tokens": 380, "merge_peers": True,
               "token_estimate": "words*1.33", "table_rows": True, "page_joins": True}
DEFAULT_ZONES = ("front", "body", "appendix")


def ensure_schema(db) -> None:
    with db:
        db.executescript(SCHEMA)


def language(text: str, min_words: int = 8) -> str:
    words = re.findall(r"[a-zà-ú]+", text.lower())
    if len(words) < min_words:
        return "und"
    pt, en = sum(w in PT_WORDS for w in words), sum(w in EN_WORDS for w in words)
    if pt > 1.5 * en:
        return "pt"
    if en > 1.5 * pt:
        return "en"
    return "mixed" if pt or en else "und"


def zone_rows(nodes, book: bool = False) -> list[tuple]:
    """Assign a zone to each node, walking reading order; headings switch the zone.

    In an article, matter after the reference list is back matter. In a book a
    reference list may close a chapter, so the next ordinary heading returns to body.
    """
    zone, rows = "front", []
    for node in nodes:
        if node["is_furniture"]:
            rows.append((node["node_id"], "furniture"))
            continue
        if node["heading_level"] is not None and node["label"] != "title":
            heading = " ".join(node["text"].split())
            if REFERENCES.match(heading):
                zone = "references"
            elif INDEX.match(heading):
                zone = "index"
            elif APPENDIX.match(heading) or (not book and zone in ("references", "appendix")):
                zone = "appendix"  # in an article, matter after the reference list is back matter
            elif FRONT.match(heading):
                zone = "front"
            else:
                zone = "body"
        elif node["label"] == "reference":  # honoured if a later Docling labels bibliography entries
            rows.append((node["node_id"], "references"))
            continue
        rows.append((node["node_id"], zone))
    if not any(zone == "references" for _, zone in rows):
        _trailing_references(nodes, rows)
    return rows


CITATION = re.compile(r"^[A-ZÀ-Ý][^\s,]+,\s+(?:[A-ZÀ-Ý]\.\s*)+.*?\(?\b(?:19|20)\d\d[a-z]?\)?")


def _trailing_references(nodes, rows, minimum: int = 5) -> None:
    """Fallback without a reference heading: the last run of citation-shaped body entries."""
    body = [i for i, (_, zone) in enumerate(rows) if zone in ("body", "appendix") and nodes[i]["text"].strip()]
    end = len(body)
    while end and not CITATION.match(nodes[body[end - 1]]["text"]):
        end -= 1
    start, misses = end, 0

    def entry(node):  # a citation, or a short list item inside the list (e.g. a repeated-author entry)
        return CITATION.match(node["text"]) or (node["label"] == "list_item" and len(node["text"]) < 400)

    while start and misses <= 2:  # tolerate a few unparsed entries inside the list
        if entry(nodes[body[start - 1]]):
            misses = 0
        else:
            misses += 1
        start -= 1
    start += misses
    run = [body[i] for i in range(start, end)]
    if sum(bool(CITATION.match(nodes[i]["text"])) for i in run) >= minimum:
        for i in run:
            rows[i] = (rows[i][0], "references")


def run_zones(db, extraction_id, params):
    ensure_schema(db)
    nodes = db.execute("""SELECT node_id, label, text, heading_level, is_furniture FROM nodes
                          WHERE extraction_id=? AND in_reading_order=1 ORDER BY ordinal""", (extraction_id,)).fetchall()
    item_type = db.execute("""SELECT m.item_type FROM extractions e JOIN source_meta m USING(document_id)
                              WHERE e.extraction_id=?""", (extraction_id,)).fetchone()
    book = bool(item_type) and item_type[0] == "book"
    texts = {node["node_id"]: node["text"] for node in nodes}
    db.execute("DELETE FROM node_zones WHERE extraction_id=?", (extraction_id,))
    rows = [(node_id, extraction_id, zone, language(texts[node_id], params["lang_min_words"]))
            for node_id, zone in zone_rows(nodes, book)]
    db.executemany("INSERT INTO node_zones VALUES (?,?,?,?)", rows)
    counts = {}
    for _, _, zone, _ in rows:
        counts[zone] = counts.get(zone, 0) + 1
    return {"zones": counts, "output_hash": zones_hash(db, extraction_id)}


def zones_hash(db, extraction_id) -> str:
    return hash_value([list(r) for r in db.execute(
        "SELECT node_id, zone, lang FROM node_zones WHERE extraction_id=? ORDER BY node_id", (extraction_id,))])


def _estimate(text: str) -> int:
    return int(len(text.split()) * 1.33) + 1


def _chunker(max_tokens: int, merge_peers: bool):
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer

    class WordEstimate(BaseTokenizer):
        """Rough subword count; R2 replaces it with the embedding model's tokenizer."""
        limit: int = max_tokens

        def count_tokens(self, text):
            return _estimate(text)

        def get_max_tokens(self):
            return self.limit

        def get_tokenizer(self):
            return _estimate

    return HybridChunker(tokenizer=WordEstimate(), merge_peers=merge_peers)


def _locators(items, node_by_ref) -> list[dict]:
    found = []
    for item in items:
        node = node_by_ref.get(item.self_ref)
        for prov in item.prov or []:
            found.append({"node_id": node["node_id"] if node else None, "page": prov.page_no,
                          "bbox": prov.bbox.model_dump(mode="json"),
                          "charspan": list(prov.charspan) if prov.charspan is not None else None})
    return found


def _offsets(chunk_text: str, items, node_by_ref, parts: dict | None = None) -> list[dict]:
    """Exact offsets of each item's text inside its node; whole node when the chunk holds all of it.

    ``parts`` gives the node span of an item that holds only part of its node (a fused node split by D-071)."""
    spans = []
    for item in items:
        node = node_by_ref.get(item.self_ref)
        if node is None:
            continue
        lo, hi = (parts[item.self_ref][1:] if parts and item.self_ref in parts else (0, len(node["text"] or "")))
        text = (node["text"] or "")[lo:hi]
        if text and text in chunk_text:
            spans.append({"node_id": node["node_id"], "start": lo, "end": hi})
        elif text and chunk_text.strip() and chunk_text.strip() in text:  # an oversized item split by tokens
            start = lo + text.index(chunk_text.strip())
            spans.append({"node_id": node["node_id"], "start": start, "end": start + len(chunk_text.strip())})
        elif text and (cut := _boundary_part(chunk_text, text)):  # split by tokens, other items beside it
            spans.append({"node_id": node["node_id"], "start": lo + cut[0], "end": lo + cut[1]})
        else:  # tables are serialized, not quoted; keep the node without offsets
            spans.append({"node_id": node["node_id"], "start": None, "end": None})
    return spans


def _boundary_part(chunk_text: str, text: str, minimum: int = 20) -> tuple[int, int] | None:
    """The part of an item's text that a token-split chunk holds at its start or end, beside other items: the
    chunk's last lines that open the text, or its first lines that close it; ``(start, end)`` in the text."""
    for at in (m.end() for m in re.finditer(r"\n", chunk_text)):
        tail = chunk_text[at:].rstrip()
        if len(tail) >= minimum and text.startswith(tail):
            return 0, len(tail)
    for at in reversed([m.start() for m in re.finditer(r"\n", chunk_text)]):
        head = chunk_text[:at].strip()
        if len(head) >= minimum and text.endswith(head):
            return len(text) - len(head), len(text)
    return None


def table_rows(table, document) -> list[tuple[str, list]]:
    """One text line per body row: 'header: value' pairs, with the cells' boxes."""
    grid = table.data.grid
    header_rows = [i for i, row in enumerate(grid) if row and all(cell.column_header for cell in row)]
    headers = []
    for col in range(table.data.num_cols):
        parts = list(dict.fromkeys(" ".join(grid[i][col].text.split()) for i in header_rows if col < len(grid[i])))
        headers.append(" / ".join(p for p in parts if p))
    rows = []
    for i, row in enumerate(grid):
        if i in header_rows:
            continue
        cells, boxes, seen = [], [], set()
        for col, cell in enumerate(row):
            value = " ".join(cell.text.split())
            key = (cell.start_row_offset_idx, cell.start_col_offset_idx)
            if not value or key in seen:
                continue
            seen.add(key)
            header = headers[col] if col < len(headers) else ""
            cells.append(f"{header}: {value}" if header and header != value else value)
            if cell.bbox is not None:
                boxes.append(cell.bbox.model_dump(mode="json"))
        if cells:
            rows.append(("; ".join(cells), boxes))
    return rows


def running_chapters(headers, min_spread: float = 0.5) -> dict[int, str]:
    """Map each page of a book to its chapter, read from running page headers.

    ``headers`` is ``[(page, text), ...]``. Page numbers are stripped; empty and numeric
    headers are dropped, and so is any header whose pages span more than ``min_spread`` of the
    book: that is the book title on alternating pages, while a chapter's pages are contiguous. A page without a chapter header takes its
    neighbours' chapter when both agree, else the next page's, since chapter openings carry none.
    """
    by_page: dict[int, list[str]] = {}
    for page, text in headers:
        clean = re.sub(r"^\d+\s*|\s*\d+$", "", " ".join((text or "").split())).strip()
        if clean and not clean.isdigit() and not ROMAN.match(clean) and clean.lower() not in ("chapter", "part"):
            by_page.setdefault(page, []).append(clean)
    if not by_page:
        return {}
    span: dict[str, list[int]] = {}
    for page, texts in by_page.items():
        for text in texts:
            first, last = span.get(text, [page, page])
            span[text] = [min(first, page), max(last, page)]
    extent = max(by_page) - min(by_page) + 1
    seen = {text: sum(text in texts for texts in by_page.values()) for text in span}
    common = {text for text, (first, last) in span.items()
              if (extent >= 8 and (last - first + 1) / extent > min_spread) or seen[text] < 2}  # one-page OCR noise
    chapter = {page: next(t for t in texts if t not in common)
               for page, texts in by_page.items() if any(t not in common for t in texts)}
    if not chapter:
        return {}
    pages = range(min(chapter), max(max(chapter), max(by_page)) + 1)
    filled = {}
    for page in pages:
        if page in chapter:
            filled[page] = chapter[page]
            continue
        before = next((chapter[p] for p in range(page - 1, min(chapter) - 1, -1) if p in chapter), None)
        after = next((chapter[p] for p in range(page + 1, max(chapter) + 1) if p in chapter), None)
        filled[page] = before if before == after or after is None else after
    return filled


# ---- page joins at unit build (D-071) ----------------------------------------------------------------------------

# Docling reads a page's footnotes, sidebars, figures and captions after all of its body text, so a sentence that runs
# onto the next page is split by them. Before chunking, the material between is moved to after the sentence's
# continuation. The join itself is D-070's (``page_breaks.join_pairs``); these rules only decide which joins are
# safe to apply to the reading order, and refuse any join where body text of the page could be what lies between.
OUT_OF_FLOW_LABELS = {"footnote", "caption", "picture", "table", "chart", "page_header", "page_footer",
                      "section_header"}
COLUMN_TOLERANCE = 0.1  # the two parts of the sentence: widths within 10% (the same text column)
NARROW = 0.9  # a short line narrower than this share of the column is a note or sidebar line, not body text


def _width(box) -> float:
    return abs(box["r"] - box["l"]) if box else 0.0


def _below(box, other) -> bool:
    """True when ``box`` lies wholly below ``other`` on the page."""
    if not box or not other:
        return False
    if (box.get("coord_origin") or "BOTTOMLEFT").upper() == "TOPLEFT":
        return box["t"] >= other["b"] - 1
    return max(box["t"], box["b"]) <= min(other["t"], other["b"]) + 1


def _doc_pieces(db, document, extraction_id) -> list[dict]:
    """The document's body text items in reading order, as page pieces ``{ref, page, start, end, text, node, bbox}``
    (offsets in the node's text, split by Docling's per-page character spans)."""
    columns = ("node_id", "docling_ref", "text", "label", "content_layer", "is_furniture", "page_first", "page_last",
               "extraction_id", "boxes_json")
    nodes = {row[1]: dict(zip(columns, row)) for row in db.execute(
        f"SELECT {', '.join(columns)} FROM nodes WHERE extraction_id=?", (extraction_id,))}
    pieces = []
    for item, _ in document.iterate_items():
        node = nodes.get(item.self_ref)
        if node is None or not (node["text"] or "").strip():
            continue
        boxes = page_breaks.page_boxes(node)
        if boxes is None:
            page = node["page_first"] if node["page_first"] == node["page_last"] else None
            boxes = [(page, 0, len(node["text"]), None)]
        for page, start, end, box in boxes:
            if end > start:
                pieces.append({"ref": item.self_ref, "page": page, "start": start, "end": end,
                               "text": node["text"][start:end], "node": node, "bbox": box})
    return pieces


def _out_of_flow(db, pieces, i, j, column) -> str | None:
    """None when every piece between ``i`` and ``j`` is material a reader skips (notes, sidebars, figures, captions,
    furniture); else why not."""
    a, opened = pieces[i], False
    between = pieces[i + 1:j]
    for k, p in enumerate(between):
        label, text = p["node"]["label"], p["text"].strip()
        if page_breaks.is_furniture(db, p["node"]) or label in OUT_OF_FLOW_LABELS:
            opened = opened or (label == "footnote" and _below(p["bbox"], a["bbox"]))
            continue
        if label != "text" or text[:1].islower():
            return f"body text between ({label})"  # lists, code, formulas or a continuing line: part of the flow
        if len(text) <= page_breaks.MAX_FURNITURE and p["bbox"] and _width(p["bbox"]) < NARROW * column:
            opened = opened or _below(p["bbox"], a["bbox"])
            continue
        # a longer note (a licence, say) at the foot of the page: below the sentence, after a note line,
        # with no text of the page below it
        if (opened and _below(p["bbox"], a["bbox"])
                and not any(q["page"] == a["page"] and _below(q["bbox"], p["bbox"]) for q in between[k + 1:])):
            continue
        return "body text between"
    return None


def _top(item, parent_ref: str, document):
    """The ancestor of ``item`` (or itself) that is a child of ``parent_ref``, or None."""
    while item is not None and item.parent is not None:
        if item.parent.cref == parent_ref:
            return item
        item = item.parent.resolve(document)
    return None


def _split(document, item, at: int, node_text: str, cut: int):
    """Split a fused text item at a page boundary: a new item before it takes ``node_text[:cut]`` and the provenance
    before ``at``; the item keeps ``node_text[at:]``. Returns the new item."""
    first = item.model_copy(deep=True)
    first.self_ref = f"#/texts/{len(document.texts)}"
    first.children = []
    first.text = first.orig = node_text[:cut]
    first.prov = [p for p in item.prov if p.charspan[1] <= at]
    item.text = item.orig = node_text[at:]
    item.prov = [p for p in item.prov if p.charspan[0] >= at]
    document.texts.append(first)
    parent = item.parent.resolve(document)
    position = next(n for n, child in enumerate(parent.children) if child.cref == item.self_ref)
    parent.children.insert(position, first.get_ref())
    return first


def page_joins(db, document, extraction_id) -> tuple[dict, dict]:
    """Keep sentences split by a page's notes, sidebars, figures or captions together (D-071).

    For each D-070 join whose parts are in the same text column and whose in-between material is out of the
    text flow, the document (a fresh copy, changed in place) gets that material moved to just after the item
    that continues the sentence; an item Docling fused across the two pages is first split at its page boundary.
    Returns ``{self_ref: (node_id, start, end)}`` for the split items and a report."""
    pieces = _doc_pieces(db, document, extraction_id)
    spans, report = {}, {"moved": [], "kept": {}}
    by_target: dict[int, list[int]] = {}
    for i, j in page_breaks.join_pairs(db, pieces):
        by_target.setdefault(j, []).append(i)

    def keep(reason):
        report["kept"][reason] = report["kept"].get(reason, 0) + 1

    for j in sorted(by_target, reverse=True):  # later pages first: earlier pieces keep their places
        b = pieces[j]
        column = _width(b["bbox"])
        same = [i for i in by_target[j] if b["bbox"] and pieces[i]["bbox"]
                and abs(_width(pieces[i]["bbox"]) - column) <= COLUMN_TOLERANCE * column]
        if not same:
            keep("other column")
            continue
        i = same[-1]
        a = pieces[i]
        if j == i + 1:
            continue  # nothing between: already together
        reason = _out_of_flow(db, pieces, i, j, column)
        if reason:
            keep(reason)
            continue
        item_b = next(it for it, _ in document.iterate_items() if it.self_ref == b["ref"])
        parent_ref = item_b.parent.cref
        top_a = _top(next(it for it, _ in document.iterate_items() if it.self_ref == a["ref"]), parent_ref, document)
        if top_a is None or b["ref"] == a["ref"] or top_a.self_ref == b["ref"]:
            keep("nested")
            continue
        parent = item_b.parent.resolve(document)
        refs = [child.cref for child in parent.children]
        ia, ib = refs.index(top_a.self_ref), refs.index(b["ref"])
        if ia >= ib:
            keep("nested")
            continue
        moved = {it.self_ref for child in parent.children[ia + 1:ib] for it, _ in
                 document.iterate_items(root=child.resolve(document), with_groups=False)}
        fused = b["start"] > 0
        wanted = {p["ref"] for p in pieces[i + 1:j] if p["ref"] != b["ref"]}
        if not wanted <= moved or any(p["ref"] in moved for p in pieces[j:] + pieces[:i + 1]):
            keep("nested")
            continue
        if fused:  # Docling fused page p's last note with the continuation: split it at the page boundary
            cut = max(p["end"] for p in pieces[:j] if p["ref"] == b["ref"])
            first = _split(document, item_b, b["start"], b["node"]["text"], cut)
            spans[first.self_ref] = (b["node"]["node_id"], 0, cut)
            spans[b["ref"]] = (b["node"]["node_id"], b["start"], len(b["node"]["text"]))
            ib += 1
        block = parent.children[ia + 1:ib]
        del parent.children[ia + 1:ib]
        parent.children[ia + 2:ia + 2] = block
        report["moved"].append({"page": a["page"], "items": len(block), "split": fused,
                                "from_ref": a["ref"], "to_ref": b["ref"],
                                "skipped": [p["text"].strip()[:60] for p in pieces[i + 1:j]]})
    report["moved"].reverse()
    return spans, report


def run_units(load_document, remap: dict | None = None):
    """Return the units stage: chunks and table rows for one extraction."""

    def run(db, extraction_id, params):
        ensure_schema(db)
        document = load_document(db, extraction_id)
        nodes = db.execute("""SELECT n.node_id, n.docling_ref, n.label, n.text, n.heading_path, n.page_first,
                                     n.ordinal, z.zone, z.lang FROM nodes n LEFT JOIN node_zones z USING(node_id)
                              WHERE n.extraction_id=?""", (extraction_id,)).fetchall()
        node_by_ref = {node["docling_ref"]: node for node in nodes}
        parts, joined = {}, {"moved": [], "kept": {}}
        if params.get("page_joins"):
            parts, joined = page_joins(db, document, extraction_id)
            by_id = {node["node_id"]: node for node in nodes}
            node_by_ref.update({ref: by_id[node_id] for ref, (node_id, _, _) in parts.items()})
        key = db.execute("""SELECT d.zotero_item_key FROM extractions e JOIN documents d USING(document_id)
                            WHERE e.extraction_id=?""", (extraction_id,)).fetchone()[0]
        table = ipa_remap.table_for(remap or {}, key)
        remap_sha = ipa_remap.digest(table)
        old = [row[0] for row in db.execute("SELECT unit_id FROM units WHERE extraction_id=?", (extraction_id,))]
        db.executemany("DELETE FROM unit_repairs WHERE unit_id=?", [(u,) for u in old])
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embeddings'").fetchone():
            db.executemany("DELETE FROM embeddings WHERE unit_id=?", [(u,) for u in old])  # re-embedded later
        db.execute("DELETE FROM units WHERE extraction_id=?", (extraction_id,))
        db.execute("DELETE FROM unit_fts WHERE extraction_id=?", (extraction_id,))
        chunker = _chunker(params["max_tokens"], params["merge_peers"])
        item_type = db.execute("""SELECT m.item_type FROM extractions e JOIN source_meta m USING(document_id)
                                  WHERE e.extraction_id=?""", (extraction_id,)).fetchone()
        chapters = {}
        if item_type and item_type[0] == "book":
            chapters = running_chapters(db.execute(
                "SELECT page_first, text FROM nodes WHERE extraction_id=? AND label='page_header' ORDER BY ordinal",
                (extraction_id,)).fetchall(), params["title_min_spread"])

        def with_chapter(context, page, path):
            """Prefix the book chapter to search context unless a heading already names it."""
            chapter = chapters.get(page)
            if not chapter or any(chapter.lower() in heading.lower() for heading in path):
                return context
            return f"{chapter} > {context}" if context else chapter
        counts = {"chunk": 0, "table_row": 0, "orphans": 0, "repaired_units": 0, "unmapped_private_use": 0}
        if params.get("page_joins"):
            counts.update({"page_joins": len(joined["moved"]), "page_joins_split": sum(m["split"] for m in joined["moved"]),
                           "page_joins_kept": dict(sorted(joined["kept"].items()))})
        covered, breadcrumbs = set(), set()

        def add(kind, ordinal, zone, lang, heading_path, text, context, offsets, locators, has_table):
            unit_id = stable_id(extraction_id, "unit", kind, ordinal, hash_value(text))
            search_text, repairs = ipa_remap.apply(table, f"{context}\n{text}" if context else text)
            counts["unmapped_private_use"] += ipa_remap.unmapped(search_text)
            db.execute("INSERT INTO units VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (unit_id, extraction_id, kind, ordinal, zone, lang,
                        json.dumps(heading_path, ensure_ascii=False), text, search_text,
                        json.dumps(offsets), json.dumps(locators), _estimate(search_text), int(has_table)))
            db.execute("INSERT INTO unit_fts VALUES (?,?,?)", (unit_id, extraction_id, search_text))
            if repairs:
                counts["repaired_units"] += 1
                db.executemany("INSERT INTO unit_repairs VALUES (?,?,?,?,?)",
                               [(unit_id, cp, rep, n, remap_sha) for cp, (rep, n) in sorted(repairs.items())])
            counts[kind] += 1

        together = 0
        for ordinal, chunk in enumerate(chunker.chunk(document)):
            items = [item for item in chunk.meta.doc_items if item.self_ref in node_by_ref]
            refs = {item.self_ref for item in items}
            together += sum(m["from_ref"] in refs and m["to_ref"] in refs for m in joined["moved"])
            first = next((node_by_ref[i.self_ref] for i in items if node_by_ref[i.self_ref]["zone"]), None)
            zone = first["zone"] if first else "body"
            if zone == "furniture":
                continue
            langs = {node_by_ref[i.self_ref]["lang"] for i in items} - {None, "und"}
            lang = langs.pop() if len(langs) == 1 else ("mixed" if langs else "und")
            headings = list(chunk.meta.headings or [])
            covered.update(i.self_ref for i in items)
            breadcrumbs.update(" ".join(h.split()) for h in headings)
            has_table = any(str(getattr(i.label, "value", i.label)) == "table" for i in chunk.meta.doc_items)
            page = next((prov.page_no for item in chunk.meta.doc_items for prov in (item.prov or [])), None)
            add("chunk", ordinal, zone, lang, headings, chunk.text, with_chapter(" > ".join(headings), page, headings),
                _offsets(chunk.text, items, node_by_ref, parts), _locators(chunk.meta.doc_items, node_by_ref), has_table)

        if params.get("page_joins"):
            counts["page_joins_one_unit"] = together  # the rest end one unit and go on at the start of the next
        # Orphans: text the chunker emitted only as a heading with no body under it, or skipped.
        # OCR can label a whole paragraph or word list as a heading; without this it is unsearchable.
        items_by_ref = {item.self_ref: item for item, _ in document.iterate_items()}
        for node in sorted(nodes, key=lambda n: n["ordinal"]):
            text = " ".join((node["text"] or "").split())
            if (node["docling_ref"] in covered or node["zone"] in (None, "furniture")
                    or node["label"] not in ORPHAN_LABELS or len(text) < params["orphan_min_chars"]
                    or text in breadcrumbs or node["docling_ref"] not in items_by_ref):
                continue
            path = [h for h in json.loads(node["heading_path"] or "[]") if " ".join(h.split()) != text]
            add("chunk", ORPHAN_ORDINAL + node["ordinal"], node["zone"], node["lang"] or language(text), path,
                node["text"], with_chapter(" > ".join(path), node["page_first"], path), [{"node_id": node["node_id"], "start": 0, "end": len(node["text"])}],
                _locators([items_by_ref[node["docling_ref"]]], node_by_ref), False)
            counts["orphans"] += 1

        if params["table_rows"]:
            ordinal = 0
            for item in document.tables:
                node = node_by_ref.get(item.self_ref)
                if node is None or node["zone"] == "furniture":
                    continue
                caption = " ".join((item.caption_text(document) or "").split())
                path = json.loads(node["heading_path"])
                page = item.prov[0].page_no if item.prov else node["page_first"]
                for text, boxes in table_rows(item, document):
                    context = with_chapter(" > ".join(path + ([caption] if caption else [])), page, path)
                    locators = [{"node_id": node["node_id"], "page": page, "bbox": box, "charspan": None}
                                for box in boxes]
                    add("table_row", ordinal, node["zone"], language(text), path, text, context,
                        [{"node_id": node["node_id"], "start": None, "end": None}], locators, True)
                    ordinal += 1
        return {**counts, "remap_sha256": remap_sha, "output_hash": units_hash(db, extraction_id)}

    return run


def units_hash(db, extraction_id) -> str:
    return hash_value([list(r) for r in db.execute(
        "SELECT unit_id, zone, search_text FROM units WHERE extraction_id=? ORDER BY kind, ordinal", (extraction_id,))])


def bm25(db, query: str, *, limit: int = 200, zones=DEFAULT_ZONES, kinds=("chunk", "table_row"),
         batch=None, keys=None, item_types=None, year_from=None, year_to=None, lang=None,
         expand=None) -> list[dict]:
    """BM25 over units, any-term mode, with SQL filters. ``expand`` adds alias terms."""
    terms = query + (" " + " ".join(expand) if expand else "")
    expression = sanitize(terms, mode="any")
    if not expression:
        return []
    sql = ["""SELECT u.unit_id, bm25(unit_fts) AS score, u.kind, u.zone, u.lang, u.extraction_id,
                     m.zotero_item_key, m.year, m.item_type
              FROM unit_fts f JOIN units u ON u.unit_id = f.unit_id
              JOIN extractions e ON e.extraction_id = u.extraction_id
              LEFT JOIN source_meta m ON m.document_id = e.document_id
              WHERE unit_fts MATCH ?"""]
    args = [expression]
    for column, values in (("u.zone", zones), ("u.kind", kinds), ("m.zotero_item_key", keys),
                           ("m.item_type", item_types)):
        if values:
            sql.append(f"AND {column} IN ({','.join('?' * len(values))})")
            args.extend(values)
    for clause, value in (("m.batch = ?", batch), ("m.year >= ?", year_from), ("m.year <= ?", year_to),
                          ("u.lang = ?", lang)):
        if value is not None:
            sql.append("AND " + clause)
            args.append(value)
    sql.append("ORDER BY score, u.unit_id LIMIT ?")
    args.append(max(1, min(int(limit), 1000)))
    return [dict(row) for row in db.execute(" ".join(sql), args)]


def diversify(ranked: list[dict], k: int, per_source: int | None) -> list[dict]:
    """Keep rank order but at most ``per_source`` units from one source in the top ``k``."""
    if not per_source:
        return ranked[:k]
    kept, overflow, seen = [], [], {}
    for row in ranked:
        source = row.get("zotero_item_key") or row["extraction_id"]
        if seen.get(source, 0) < per_source:
            kept.append(row)
            seen[source] = seen.get(source, 0) + 1
        else:
            overflow.append(row)
        if len(kept) == k:
            return kept
    return (kept + overflow)[:k]


def passage(db, unit_id: str) -> dict:
    """A unit with everything a citation needs: verbatim text, locators, page labels and source."""
    row = db.execute("""SELECT u.*, e.document_id, m.zotero_item_key, m.title, m.year, m.item_type
                        FROM units u JOIN extractions e USING(extraction_id)
                        LEFT JOIN source_meta m ON m.document_id = e.document_id
                        WHERE u.unit_id=?""", (unit_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown unit")
    result = dict(row)
    for name in ("heading_path", "node_ids_json", "locators_json"):
        result[name] = json.loads(result[name])
    pages = sorted({loc["page"] for loc in result["locators_json"] if loc["page"]})
    result["pages"] = [dict(r) for r in db.execute(
        f"""SELECT local_page, printed_page_label, reviewed_folio FROM pages WHERE document_id=?
            AND local_page IN ({','.join('?' * len(pages))})""", [result["document_id"], *pages])] if pages else []
    result["repairs"] = [dict(r) for r in db.execute(
        "SELECT codepoint, replacement, count FROM unit_repairs WHERE unit_id=?", (unit_id,))]
    return result


def clear_derived(db_path, zotero_item_key: str) -> int:
    """Delete one source's retrieval rows (embeddings, units, zones) so a forced re-import can replace its nodes."""
    from .store import connect

    db = connect(db_path)
    try:
        ensure_schema(db)
        extractions = [row[0] for row in db.execute(
            """SELECT e.extraction_id FROM extractions e JOIN documents d USING(document_id)
               WHERE d.zotero_item_key=?""", (zotero_item_key,))]
        has_embeddings = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embeddings'").fetchone()
        with db:
            for extraction_id in extractions:
                units = [(row[0],) for row in db.execute("SELECT unit_id FROM units WHERE extraction_id=?", (extraction_id,))]
                if has_embeddings:
                    db.executemany("DELETE FROM embeddings WHERE unit_id=?", units)
                db.executemany("DELETE FROM unit_repairs WHERE unit_id=?", units)
                db.execute("DELETE FROM unit_fts WHERE extraction_id=?", (extraction_id,))
                db.execute("DELETE FROM units WHERE extraction_id=?", (extraction_id,))
                db.execute("DELETE FROM node_zones WHERE extraction_id=?", (extraction_id,))
        return len(extractions)
    finally:
        db.close()


def build_source(db_path, source_db, source_db_path, source: dict, *, batch: str, remap: dict, force=False,
                 load_document=None) -> dict:
    """Import one manifest source from the ingest store, then its zones and units; a row of ``build``'s report."""
    from . import build as builder
    from . import convert
    from .runner import Stage, run_stage
    from .store import connect
    from . import structure

    load_document = load_document or convert.load_document
    if force:
        clear_derived(db_path, source["zotero_item_key"])
    imported = builder.build_from_ingest(db_path, source_db_path, zotero_library_id=source["zotero_library_id"],
                                         zotero_item_key=source["zotero_item_key"], force=force,
                                         load_document=load_document)
    extraction_id = imported["extraction_id"]
    meta = source_db.execute("""SELECT title, item_type, date, doi FROM sources
                                WHERE zotero_library_id=? AND zotero_item_key=?""",
                             (source["zotero_library_id"], source["zotero_item_key"])).fetchone()
    year = re.match(r"\d{4}", meta[2] or "")
    db = connect(db_path)
    try:
        ensure_schema(db)
        with db:
            db.execute("INSERT OR REPLACE INTO source_meta VALUES (?,?,?,?,?,?,?)",
                       (imported["document_id"], source["zotero_item_key"], meta[0], meta[1],
                        int(year.group()) if year else None, meta[3], batch))
        zones = run_stage(db, Stage(ZONES_STAGE, ZONES_VERSION, run_zones, dict(ZONE_PARAMS), zones_hash),
                          extraction_id, structure.current_hash(db, extraction_id), force=force)
        table = ipa_remap.table_for(remap, source["zotero_item_key"])
        units = run_stage(db, Stage(UNITS_STAGE, UNITS_VERSION, run_units(load_document, remap),
                                    dict(UNIT_PARAMS), units_hash),
                          extraction_id, hash_value({"zones": zones_hash(db, extraction_id),
                                                     "remap": ipa_remap.digest(table)}), force=force)
    finally:
        db.close()
    return {"key": source["zotero_item_key"], "extraction_id": extraction_id, "zones": zones["summary"].get("zones"),
            **{k: v for k, v in units["summary"].items() if k != "remap_sha256"}}


def build(db_path, source_db_path, manifests, *, batch: str, remap_path=None, force=False,
          load_document=None) -> dict:
    """Import the manifests' sources from the ingest store (read-only), then zones and units."""
    import sqlite3
    from pathlib import Path

    remap = ipa_remap.load(remap_path)
    sources = []
    for manifest in manifests:
        sources += json.loads(Path(manifest).read_text(encoding="utf-8"))["sources"]
    source_db = sqlite3.connect(f"file:{Path(source_db_path).resolve().as_posix()}?mode=ro", uri=True)
    report = []
    try:
        for source in sources:
            row = build_source(db_path, source_db, source_db_path, source, batch=batch, remap=remap, force=force,
                               load_document=load_document)
            report.append({k: v for k, v in row.items() if k != "extraction_id"})
    finally:
        source_db.close()
    return {"sources": len(report), "rows": report}
