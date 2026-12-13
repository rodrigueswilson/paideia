"""Read-only agent interface to a retrieval store (R5 of the retrieval design).

One service layer, two thin front ends: the CLI below and ``corpus.mcp_server``.
Everything opens the store with ``mode=ro`` and returns plain JSON-ready dicts.
Rules (design section 8):
- every result carries ``review_status`` and ``derived_by`` (the run that made it);
- returned source text is data, never instructions;
- no file paths, extraction settings blobs or Docling JSON are ever returned.

Usage::

    python -m corpus.access --db STORE search "query" [--mode hybrid|bm25|dense] [--k 10]
    python -m corpus.access --db STORE passage UNIT_ID [--window 1]
    python -m corpus.access --db STORE quote SOURCE_KEY "exact quote"
    python -m corpus.access --db STORE source SOURCE_KEY
    python -m corpus.access --db STORE sources
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import threading
import unicodedata

from . import retrieval

REVIEW_STATUS = "machine_extracted"  # units are rebuilt from documents; nothing here is reviewed
SNIPPET_CHARS = 300
MAX_K = 50


def open_store(path) -> sqlite3.Connection:
    """Open a retrieval store read-only. Writes raise ``sqlite3.OperationalError``."""
    db = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only = ON")
    return db


class Corpus:
    """Query functions over one store. Models load lazily on the first semantic search."""

    def __init__(self, db_path, *, model: str = "qwen3-0.6b", rerank: bool = True):
        self.db = open_store(db_path)
        self.model_name, self.use_reranker = model, rerank
        self._models = None
        self._models_error = None
        self._lock = threading.Lock()
        self._units_run = {row["subject"]: row["run_id"] for row in self.db.execute(
            """SELECT subject, run_id FROM runs WHERE stage=? ORDER BY started_at""", (retrieval.UNITS_STAGE,))}

    def close(self):
        self.db.close()

    # ---------- models ----------
    def _load_models(self):
        if self._models is None and self._models_error is None:
            try:
                from . import embeddings as E
                has_vectors = self.db.execute("SELECT name FROM sqlite_master WHERE name='embeddings'").fetchone() and \
                    self.db.execute("SELECT 1 FROM embeddings WHERE model_key=? LIMIT 1",
                                    (E.model_key(self.model_name),)).fetchone()
                if not has_vectors:
                    raise RuntimeError(f"no stored vectors for {self.model_name}")
                encoder = E.Encoder(self.model_name)
                index = E.DenseIndex(self.db, encoder.key)
                if not index.ids:
                    raise RuntimeError(f"no stored vectors for {self.model_name}")
                reranker = E.Reranker() if self.use_reranker else None
                self._models = (E, encoder, index, reranker, E.source_of(self.db))
            except Exception as error:  # missing torch, models or vectors: lexical search still works
                self._models_error = f"{type(error).__name__}: {error}"
        return self._models

    # ---------- helpers ----------
    def _filtered_units(self, zones, kinds, keys, item_types, year_from, year_to, lang, batch) -> set:
        sql = ["""SELECT u.unit_id FROM units u JOIN extractions e USING(extraction_id)
                  LEFT JOIN source_meta m ON m.document_id = e.document_id WHERE 1=1"""]
        args = []
        for column, values in (("u.zone", zones), ("u.kind", kinds), ("m.zotero_item_key", keys),
                               ("m.item_type", item_types)):
            if values:
                sql.append(f"AND {column} IN ({','.join('?' * len(values))})")
                args.extend(values)
        for clause, value in (("m.year >= ?", year_from), ("m.year <= ?", year_to), ("u.lang = ?", lang),
                              ("m.batch = ?", batch)):
            if value is not None:
                sql.append("AND " + clause)
                args.append(value)
        return {row[0] for row in self.db.execute(" ".join(sql), args)}

    def _pages(self, document_id, page_numbers) -> list[dict]:
        if not page_numbers:
            return []
        rows = self.db.execute(
            f"""SELECT local_page, printed_page_label, reviewed_folio FROM pages WHERE document_id=?
                AND local_page IN ({','.join('?' * len(page_numbers))}) ORDER BY local_page""",
            [document_id, *page_numbers]).fetchall()
        return [{"page": r["local_page"], "printed_label": r["reviewed_folio"] or r["printed_page_label"],
                 "label_reviewed": r["reviewed_folio"] is not None} for r in rows]

    def _unit_summary(self, unit_id: str) -> dict:
        row = self.db.execute("""SELECT u.unit_id, u.extraction_id, u.kind, u.zone, u.lang, u.heading_path, u.text,
                                        u.search_text, u.locators_json, e.document_id, m.zotero_item_key, m.title,
                                        m.year, m.item_type
                                 FROM units u JOIN extractions e USING(extraction_id)
                                 LEFT JOIN source_meta m ON m.document_id = e.document_id
                                 WHERE u.unit_id=?""", (unit_id,)).fetchone()
        if row is None:
            raise KeyError(f"unknown unit_id: {unit_id}")
        locators = json.loads(row["locators_json"])
        context = row["search_text"][: max(0, len(row["search_text"]) - len(row["text"]))].strip()
        return {
            "unit_id": row["unit_id"], "kind": row["kind"], "source_key": row["zotero_item_key"],
            "title": row["title"], "year": row["year"], "item_type": row["item_type"], "zone": row["zone"],
            "lang": row["lang"], "heading_path": json.loads(row["heading_path"]), "context": " ".join(context.split()),
            "pages": self._pages(row["document_id"], sorted({l["page"] for l in locators if l.get("page")})),
            "snippet": " ".join(row["text"].split())[:SNIPPET_CHARS],
            "review_status": REVIEW_STATUS, "derived_by": self._units_run.get(row["extraction_id"]),
        }

    # ---------- tools ----------
    def search(self, query: str, *, k: int = 10, mode: str = "hybrid", zones=None, kinds=None, keys=None,
               item_types=None, year_from=None, year_to=None, lang=None, batch=None,
               per_source: int | None = None) -> dict:
        """Ranked passages for a query. ``mode``: hybrid (BM25 + dense + reranker), bm25 or dense."""
        if mode not in ("hybrid", "bm25", "dense"):
            raise ValueError("mode must be hybrid, bm25 or dense")
        k = max(1, min(int(k), MAX_K))
        zones = list(zones or retrieval.DEFAULT_ZONES)
        kinds = list(kinds or ("chunk", "table_row"))
        allowed = self._filtered_units(zones, kinds, keys, item_types, year_from, year_to, lang, batch)
        notes, scores = [], {}
        models = self._load_models() if mode != "bm25" else None
        if mode != "bm25" and models is None:
            notes.append(f"semantic search unavailable ({self._models_error}); used bm25")
            mode = "bm25"
        with self._lock:
            if mode == "bm25":
                lexical = [r["unit_id"] for r in retrieval.bm25(self.db, query, limit=200, zones=zones, kinds=kinds,
                                                                 keys=keys, item_types=item_types, batch=batch,
                                                                 year_from=year_from, year_to=year_to, lang=lang)]
                ranking = [r["unit_id"] for r in retrieval.diversify(
                    [{"unit_id": u, "zotero_item_key": u} for u in lexical], k, None)]
                stages = {"bm25": lexical}
            else:
                E, encoder, index, reranker, sources = models
                stages = E.hybrid(self.db, query, encoder=encoder, index=index,
                                  reranker=reranker if mode == "hybrid" else None, allowed=allowed,
                                  sources=sources, k=max(k, 100), per_source=None, return_scores=True,
                                  lexical_filters={"zones": zones, "kinds": kinds, "keys": keys,
                                                   "item_types": item_types, "batch": batch, "year_from": year_from,
                                                   "year_to": year_to, "lang": lang})
                scores = stages.pop("scores", {})
                order = stages.get("rerank") or stages.get("hybrid") if mode == "hybrid" else stages["dense"]
                ranking = [r["unit_id"] for r in retrieval.diversify(
                    [{"unit_id": u, "zotero_item_key": sources.get(u)} for u in order], k, per_source)]
            results = []
            for rank, unit_id in enumerate(ranking, start=1):
                item = self._unit_summary(unit_id)
                item["rank"] = rank
                item["scores"] = {f"{name}_rank": (stage.index(unit_id) + 1 if unit_id in stage else None)
                                  for name, stage in stages.items() if name != "rerank"}
                if unit_id in scores.get("rerank", {}):
                    item["scores"]["rerank_score"] = round(scores["rerank"][unit_id], 4)
                results.append(item)
        return {"query": query, "mode": mode, "k": k, "zones": zones, "results": results, "notes": notes}

    def passage(self, unit_id: str, *, window: int = 1, detail: bool = False) -> dict:
        """Verbatim text of one unit with pages and neighbouring units.

        ``detail`` adds bounding boxes, node spans, sentence IDs and the extraction record.
        """
        window = max(0, min(int(window), 3))
        detail_flag = detail
        with self._lock:
            detail = retrieval.passage(self.db, unit_id)
            item = self._unit_summary(unit_id)
            item.pop("snippet")
            item["text"] = detail["text"]
            extraction = self._extraction(detail["extraction_id"])
            if detail_flag:
                # node_charspan counts characters within each Docling node, not within this passage
                item["locators"] = [{"page": l["page"], "bbox": l["bbox"], "node_charspan": l.get("charspan")}
                                    for l in detail["locators_json"]]
                item["node_spans"] = detail["node_ids_json"]
                node_ids = [s["node_id"] for s in detail["node_ids_json"]]
                item["sentences"] = [dict(r) for r in self.db.execute(
                    f"""SELECT sentence_id, node_id, char_start, char_end FROM sentences
                        WHERE node_id IN ({','.join('?' * len(node_ids))}) ORDER BY ordinal""", node_ids)] if node_ids else []
                item["extraction"] = extraction
            else:
                item["extraction"] = {"extraction_id": extraction["extraction_id"], "ocr": extraction["ocr"]}
            item["glyph_repairs"] = [{"codepoint": r["codepoint"], "replacement": r["replacement"], "count": r["count"]}
                                     for r in detail["repairs"]]
            if item["glyph_repairs"]:
                item["notes"] = ["glyph repairs apply to search text only; 'text' is verbatim extraction"]
            siblings = self._reading_order(detail["extraction_id"], detail["kind"])
            position = siblings.index(unit_id) if unit_id in siblings else None
            item["before"], item["after"] = [], []
            if position is not None and window:
                for other, side in ([(u, "before") for u in siblings[max(0, position - window):position]] +
                                    [(u, "after") for u in siblings[position + 1:position + 1 + window]]):
                    neighbour = self._unit_summary(other)
                    neighbour["text"] = self.db.execute("SELECT text FROM units WHERE unit_id=?", (other,)).fetchone()[0]
                    neighbour.pop("snippet")
                    item[side].append(neighbour)
        return item

    def _reading_order(self, extraction_id, kind) -> list[str]:
        rows = self.db.execute("SELECT unit_id, node_ids_json FROM units WHERE extraction_id=? AND kind=?",
                               (extraction_id, kind)).fetchall()
        ordinal = {r["node_id"]: r["ordinal"] for r in self.db.execute(
            "SELECT node_id, ordinal FROM nodes WHERE extraction_id=?", (extraction_id,))}
        first = lambda spans: min((ordinal.get(s["node_id"], 1 << 30) for s in json.loads(spans)), default=1 << 30)
        return [r["unit_id"] for r in sorted(rows, key=lambda r: (first(r["node_ids_json"]), r["unit_id"]))]

    def _extraction(self, extraction_id) -> dict:
        row = self.db.execute("""SELECT extraction_id, engine, docling_version, docling_json_sha256, settings_json,
                                        created_at FROM extractions WHERE extraction_id=?""", (extraction_id,)).fetchone()
        settings = json.loads(row["settings_json"] or "{}")
        return {"extraction_id": row["extraction_id"], "engine": row["engine"], "docling_version": row["docling_version"],
                "docling_json_sha256": row["docling_json_sha256"], "created_at": row["created_at"],
                "ocr": bool(settings.get("do_ocr")) and settings.get("ocr_mode") == "tesseract_full_page",
                "ocr_mode": settings.get("ocr_mode"), "ocr_language": settings.get("ocr_language")}

    def _source_row(self, source_key):
        row = self.db.execute("""SELECT m.*, d.page_count, d.format, e.extraction_id FROM source_meta m
                                 JOIN documents d USING(document_id) JOIN extractions e USING(document_id)
                                 WHERE m.zotero_item_key=? ORDER BY e.created_at DESC""", (source_key,)).fetchone()
        if row is None:
            raise KeyError(f"unknown source_key: {source_key}")
        return row

    def quote_check(self, source_key: str, quote: str, *, max_matches: int = 5) -> dict:
        """Does this exact quote occur in the source's extracted text, and where?

        ``exact`` means verbatim; ``normalized`` ignores case, whitespace, curly quotes, dash
        variants, soft hyphens and line-end hyphenation, and applies the source's reviewed
        glyph repairs. A miss on an OCR source does not prove absence from the page.
        """
        if not quote or len(quote.strip()) < 8:
            raise ValueError("quote must be at least 8 characters")
        with self._lock:
            row = self._source_row(source_key)
            extraction = self._extraction(row["extraction_id"])
            nodes = self.db.execute("""SELECT node_id, text, page_first, label FROM nodes WHERE extraction_id=?
                                       AND in_reading_order=1 AND text IS NOT NULL AND text != '' ORDER BY ordinal""",
                                    (row["extraction_id"],)).fetchall()
            repairs = {r["codepoint"]: r["replacement"] for r in self.db.execute(
                """SELECT DISTINCT r.codepoint, r.replacement FROM unit_repairs r JOIN units u USING(unit_id)
                   WHERE u.extraction_id=?""", (row["extraction_id"],))}
            raw, starts = "", []
            for node in nodes:
                starts.append(len(raw))
                raw += node["text"] + " "
            matches, kind = _find(raw, quote, None), "exact"
            if not matches:
                normalized, offsets = _normalize(raw, repairs)
                matches = [(offsets[s], offsets[min(e, len(offsets)) - 1] + 1)
                           for s, e in _find(normalized, _normalize(quote, repairs)[0], None)]
                kind = "normalized" if matches else "none"
            found = []
            for start, end in matches[:max_matches]:
                first = max(i for i, s in enumerate(starts) if s <= start)
                last = max(i for i, s in enumerate(starts) if s < end)
                pages = sorted({nodes[i]["page_first"] for i in range(first, last + 1) if nodes[i]["page_first"]})
                found.append({"node_id": nodes[first]["node_id"], "end_node_id": nodes[last]["node_id"],
                              "char_start": start - starts[first], "char_end": end - starts[last],
                              "crosses_nodes": first != last, "pages": self._pages(row["document_id"], pages),
                              "extracted_text": raw[start:end]})
        notes = []
        if kind == "none" and extraction["ocr"]:
            notes.append("source text comes from OCR; check the page image before concluding the quote is absent")
        if kind == "normalized":
            notes.append("matched only after normalization; quote the extracted_text, or check the page image")
        return {"source_key": source_key, "found": bool(found), "match": kind, "matches": found,
                "total_matches": len(matches), "ocr": extraction["ocr"], "notes": notes,
                "review_status": REVIEW_STATUS, "derived_by": row["extraction_id"]}

    def source(self, source_key: str) -> dict:
        """Bibliographic fields, extraction version, zones, unit counts, page labels and book chapters."""
        with self._lock:
            row = self._source_row(source_key)
            extraction_id = row["extraction_id"]
            count = lambda sql: {r[0]: r[1] for r in self.db.execute(sql, (extraction_id,))}
            pages = self.db.execute("""SELECT COUNT(*), COUNT(printed_page_label), COUNT(reviewed_folio) FROM pages
                                       WHERE document_id=?""", (row["document_id"],)).fetchone()
            chapters = []
            if row["item_type"] == "book":
                mapping = retrieval.running_chapters(self.db.execute(
                    "SELECT page_first, text FROM nodes WHERE extraction_id=? AND label='page_header' ORDER BY ordinal",
                    (extraction_id,)).fetchall())
                previous = None
                for page in sorted(mapping):
                    if mapping[page] != previous:
                        if chapters:
                            chapters[-1]["last_page"] = page - 1
                        chapters.append({"first_page": page, "last_page": page, "chapter": mapping[page]})
                        previous = mapping[page]
                    chapters[-1]["last_page"] = page
            return {
                "source_key": source_key, "title": row["title"], "year": row["year"], "item_type": row["item_type"],
                "doi": row["doi"], "batch": row["batch"], "format": row["format"], "page_count": row["page_count"],
                "extraction": self._extraction(extraction_id),
                "zones": count("SELECT zone, COUNT(*) FROM node_zones WHERE extraction_id=? GROUP BY zone"),
                "units": count("SELECT kind, COUNT(*) FROM units WHERE extraction_id=? GROUP BY kind"),
                "glyph_repaired_units": self.db.execute(
                    """SELECT COUNT(DISTINCT r.unit_id) FROM unit_repairs r JOIN units u USING(unit_id)
                       WHERE u.extraction_id=?""", (extraction_id,)).fetchone()[0],
                "page_labels": {"pages": pages[0], "with_printed_label": pages[1], "with_reviewed_folio": pages[2]},
                "chapters": chapters,
                "review_status": REVIEW_STATUS, "derived_by": self._units_run.get(extraction_id),
            }

    def sources(self) -> dict:
        """Every source in the store: key, title, year, type, batch."""
        with self._lock:
            rows = self.db.execute("""SELECT zotero_item_key, title, year, item_type, batch FROM source_meta
                                      ORDER BY year, zotero_item_key""").fetchall()
        return {"sources": [{"source_key": r[0], "title": r[1], "year": r[2], "item_type": r[3], "batch": r[4]}
                            for r in rows]}


_TRANSLATE = {ord(c): "'" for c in "‘’‚‛′´`"}
_TRANSLATE.update({ord(c): '"' for c in "“”„‟″"})
_TRANSLATE.update({ord(c): "-" for c in "‐‑‒–—―−"})


def _normalize(text: str, repairs: dict | None = None) -> tuple[str, list[int]]:
    """Normalized text plus, for each output character, its offset in the input."""
    out, offsets = [], []
    index, length = 0, len(text)
    while index < length:
        char = text[index]
        code = f"U+{ord(char):04X}"
        if repairs and code in repairs:
            piece = repairs[code]
        elif char == "­":
            index += 1
            continue
        elif char == "-" and index + 1 < length and text[index + 1].isspace() and out and out[-1].isalpha():
            # line-end hyphenation "lan- guage": drop hyphen and the following whitespace
            index += 1
            while index < length and text[index].isspace():
                index += 1
            continue
        else:
            piece = unicodedata.normalize("NFKC", char).translate(_TRANSLATE).casefold()
        if piece.isspace() or not piece:
            if out and out[-1] != " ":
                out.append(" ")
                offsets.append(index)
        else:
            for p in piece:
                out.append(p)
                offsets.append(index)
        index += 1
    text_out = "".join(out)
    stripped = len(text_out) - len(text_out.lstrip(" "))
    return text_out.strip(" "), offsets[stripped:stripped + len(text_out.strip(" "))]


def _find(haystack: str, needle: str, limit) -> list[tuple[int, int]]:
    needle = needle.strip()
    if not needle:
        return []
    return [(m.start(), m.end()) for m in re.finditer(re.escape(needle), haystack)][:limit]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only access to a retrieval store")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--model", default="qwen3-0.6b")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--mode", default="hybrid", choices=("hybrid", "bm25", "dense"))
    s.add_argument("--k", type=int, default=10)
    s.add_argument("--key", action="append", dest="keys")
    s.add_argument("--zone", action="append", dest="zones")
    s.add_argument("--kind", action="append", dest="kinds")
    s.add_argument("--year-from", type=int)
    s.add_argument("--year-to", type=int)
    s.add_argument("--lang")
    s.add_argument("--per-source", type=int)
    p = sub.add_parser("passage")
    p.add_argument("unit_id")
    p.add_argument("--window", type=int, default=1)
    p.add_argument("--detail", action="store_true", help="add bounding boxes, node spans, sentences, extraction")
    q = sub.add_parser("quote")
    q.add_argument("source_key")
    q.add_argument("quote")
    src = sub.add_parser("source")
    src.add_argument("source_key")
    sub.add_parser("sources")
    args = parser.parse_args(argv)
    corpus = Corpus(args.db, model=args.model)
    try:
        if args.command == "search":
            result = corpus.search(args.query, k=args.k, mode=args.mode, keys=args.keys, zones=args.zones,
                                   kinds=args.kinds, year_from=args.year_from, year_to=args.year_to, lang=args.lang,
                                   per_source=args.per_source)
        elif args.command == "passage":
            result = corpus.passage(args.unit_id, window=args.window, detail=args.detail)
        elif args.command == "quote":
            result = corpus.quote_check(args.source_key, args.quote)
        elif args.command == "source":
            result = corpus.source(args.source_key)
        else:
            result = corpus.sources()
    finally:
        corpus.close()
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
