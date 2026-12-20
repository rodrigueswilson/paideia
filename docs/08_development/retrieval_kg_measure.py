"""Read-only measurements behind RETRIEVAL_KG_DESIGN_2026-12-13.md.

Opens the source store with ``mode=ro`` and builds only in-memory indexes.
Prints aggregate counts; never prints source text. Usage::

    python docs/08_development/retrieval_kg_measure.py SOURCE_DB MANIFEST [MANIFEST ...]

MANIFEST is a source_ingest manifest whose ``sources`` name the Zotero item
keys to profile (the interference set uses two). Requires docling-core
(installed with the pinned Docling) for the chunking measurement.
"""

from __future__ import annotations

import collections
import json
import re
import sqlite3
import statistics
import sys
import zlib

REFERENCE_HEADING = re.compile(r"\s*(\d+\.?\s*)?(references|bibliography|refer[eê]ncias|works cited|referencias)\b", re.I)
PRIVATE_USE = re.compile(r"[�-]")
WORD = re.compile(r"[^\W_]+", re.U)
PT = {"de", "que", "não", "uma", "para", "com", "os", "das", "dos", "em", "é", "da", "do", "como", "mais",
      "ou", "se", "foi", "são", "pelo", "pela", "nos", "nas", "entre"}
EN = {"the", "of", "and", "to", "is", "that", "in", "for", "with", "are", "this", "was", "were", "by", "on",
      "as", "be", "which", "from"}
QUERIES = ["epenthesis in -ed endings", "positive transfer of possessive determiners", "explicit L1 instruction",
           "cognate awareness and reading", "vowel epenthesis past tense", "interlingual homographs false cognates",
           "th sound substitution Brazilian learners"]


def extractions(db, keys):
    return db.execute(f"""SELECT s.zotero_item_key, e.extraction_id, e.docling_version,
               (SELECT 1 FROM docling_exports x WHERE x.extraction_id = e.extraction_id)
        FROM sources s JOIN source_documents sd USING(source_id)
        JOIN extractions e ON e.document_id = sd.document_id
        WHERE s.zotero_item_key IN ({','.join('?' * len(keys))})""", keys).fetchall()


def store_profile(db):
    print("store:", {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                     for t in ("sources", "extractions", "elements", "table_cells", "docling_exports")})
    print("docling versions:", db.execute("SELECT docling_version, COUNT(*) FROM extractions GROUP BY 1").fetchall())
    print("extractions without export:", db.execute("""SELECT COUNT(*) FROM extractions e WHERE NOT EXISTS
        (SELECT 1 FROM docling_exports x WHERE x.extraction_id = e.extraction_id)""").fetchone()[0])
    print("sources without page text:", db.execute("""SELECT COUNT(*) FROM sources s WHERE NOT EXISTS
        (SELECT 1 FROM source_pages p WHERE p.source_id = s.source_id)""").fetchone()[0])
    print("labels:", db.execute("SELECT label, COUNT(*) FROM elements GROUP BY 1 ORDER BY 2 DESC").fetchall())


def subset_profile(db, rows):
    totals, private_use, portuguese = collections.Counter(), {}, collections.Counter()
    mem = sqlite3.connect(":memory:")
    mem.execute("CREATE VIRTUAL TABLE f USING fts5(key UNINDEXED, zone UNINDEXED, text,"
                " tokenize='porter unicode61 remove_diacritics 2')")
    for key, extraction_id, _version, _export in rows:
        zone = "body"
        for kind, label, content in db.execute("""SELECT kind, label, content FROM elements
                                                  WHERE extraction_id = ? ORDER BY rowid""", (extraction_id,)):
            if label == "section_header":
                zone = "reference" if REFERENCE_HEADING.match(content) else "body"
            if kind != "text" or label in ("page_header", "page_footer") or not content.strip():
                continue
            totals[f"{zone}_elements"] += 1
            totals[f"{zone}_chars"] += len(content)
            mem.execute("INSERT INTO f VALUES (?,?,?)", (key, zone, content))
            pua = len(PRIVATE_USE.findall(content))
            if pua:
                private_use[key] = private_use.get(key, 0) + pua
            words = re.findall(r"[a-zà-ú]+", content.lower())
            if len(words) >= 8 and sum(w in PT for w in words) > 1.5 * sum(w in EN for w in words):
                portuguese[key] += len(content)
                totals["portuguese_chars"] += len(content)
        for (content,) in db.execute("""SELECT c.content FROM table_cells c JOIN elements e ON e.element_id = c.table_id
                                        WHERE e.extraction_id = ?""", (extraction_id,)):
            if content and content.strip():
                totals["cells"] += 1
                totals["cell_chars"] += len(content)
                mem.execute("INSERT INTO f VALUES (?,?,?)", (key, "cell", content))
    print("subset totals:", dict(totals))
    print("sources with private-use glyphs (count >= 5):", {k: v for k, v in private_use.items() if v >= 5})
    print("sources with Portuguese passages:", len(portuguese))
    for query in QUERIES:
        terms = WORD.findall(query)
        for joiner in (" AND ", " OR "):
            expression = joiner.join(f'"{t}"' for t in terms)
            top = mem.execute("SELECT key, zone FROM f WHERE f MATCH ? ORDER BY bm25(f) LIMIT 10",
                              (expression,)).fetchall()
            hits = mem.execute("SELECT COUNT(*) FROM f WHERE f MATCH ?", (expression,)).fetchone()[0]
            print(f"BM25 {query!r} {joiner.strip()}: hits={hits} top10_zones="
                  f"{dict(collections.Counter(z for _, z in top))} top10_sources={len({k for k, _ in top})}")


def chunk_profile(db, rows):
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
    from docling_core.types.doc import DoclingDocument

    def estimate(text):  # rough subword count; avoids downloading a tokenizer
        return int(len(text.split()) * 1.33) + 1

    class WordEstimate(BaseTokenizer):
        max_tokens: int = 380

        def count_tokens(self, text):
            return estimate(text)

        def get_max_tokens(self):
            return self.max_tokens

        def get_tokenizer(self):
            return estimate

    chunker = HybridChunker(tokenizer=WordEstimate(), merge_peers=True)
    sizes, per_doc, stats = [], [], collections.Counter()
    for _key, extraction_id, _version, has_export in rows:
        if not has_export:
            stats["skipped_no_export"] += 1
            continue
        blob = db.execute("SELECT export_zlib FROM docling_exports WHERE extraction_id = ?", (extraction_id,)).fetchone()[0]
        chunks = list(chunker.chunk(DoclingDocument.model_validate_json(zlib.decompress(blob))))
        per_doc.append(len(chunks))
        for chunk in chunks:
            sizes.append(len(chunk.text.split()))
            provenance = [p for item in chunk.meta.doc_items for p in item.prov]
            stats["without_provenance"] += not provenance
            stats["multi_page"] += len({p.page_no for p in provenance}) > 1
            stats["without_headings"] += not chunk.meta.headings
            stats["with_table"] += any(str(item.label.value) == "table" for item in chunk.meta.doc_items)
    print("chunks:", sum(per_doc), "median per doc:", statistics.median(per_doc),
          "words p10..p90:", [round(x) for x in statistics.quantiles(sizes, n=10)], "max:", max(sizes), dict(stats))


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    db = sqlite3.connect(f"file:{argv[0]}?mode=ro", uri=True)
    keys = []
    for path in argv[1:]:
        with open(path, encoding="utf-8") as handle:
            keys += [s["zotero_item_key"] for s in json.load(handle)["sources"]]
    rows = extractions(db, keys)
    print("subset sources:", len(rows))
    store_profile(db)
    subset_profile(db, rows)
    chunk_profile(db, rows)


if __name__ == "__main__":
    main(sys.argv[1:])
