"""Side-by-side structure metrics for two extractions (Docling upgrade trial, plan section 6A-B).

The report holds counts and rates only. Sentence texts that differ between the
two extractions are written only when ``details`` is given, to a private file.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from statistics import median


def only_extraction(db, document_id: str | None = None) -> str:
    sql, args = "SELECT extraction_id FROM extractions", ()
    if document_id:
        sql, args = sql + " WHERE document_id=?", (document_id,)
    rows = [row[0] for row in db.execute(sql, args)]
    if len(rows) != 1:
        raise ValueError(f"{len(rows)} extractions in the store; name one")
    return rows[0]


def metrics(db, extraction_id: str) -> dict:
    row = db.execute("SELECT document_id, docling_version, origin FROM extractions WHERE extraction_id=?",
                     (extraction_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown extraction")
    nodes = db.execute("SELECT * FROM nodes WHERE extraction_id=?", (extraction_id,)).fetchall()
    headings = [node for node in nodes if node["heading_level"] is not None]
    sentences = db.execute("SELECT * FROM sentences WHERE extraction_id=?", (extraction_id,)).fetchall()
    conversions = [json.loads(run["summary_json"] or "{}") for run in db.execute(
        """SELECT summary_json FROM runs WHERE stage='convert' AND subject=? AND status='complete'""",
        (row["document_id"],))]
    conversions = [run for run in conversions if run.get("extraction_id") == extraction_id and run.get("converted")]
    pages = db.execute("SELECT page_count FROM documents WHERE document_id=?", (row["document_id"],)).fetchone()[0]
    seconds = [run["conversion_seconds"] for run in conversions if "conversion_seconds" in run]
    return {
        "extraction_id": extraction_id, "document_id": row["document_id"], "docling_version": row["docling_version"],
        "origin": row["origin"], "pages": pages,
        "nodes": len(nodes), "nodes_by_label": dict(sorted(Counter(node["label"] for node in nodes).items())),
        "furniture": sum(node["is_furniture"] for node in nodes),
        "outside_reading_order": sum(not node["in_reading_order"] for node in nodes),
        "multi_page_nodes": sum((node["page_first"] or 0) != (node["page_last"] or 0) for node in nodes),
        "headings": len(headings),
        "heading_depths": dict(sorted(Counter(node["heading_level"] for node in headings).items())),
        "heading_level_basis": dict(sorted(Counter(json.loads(node["detail_json"]).get("heading_level_basis")
                                                   for node in headings).items())),
        "sentences": len(sentences),
        "sentences_crossing_page": sum(sentence["crosses_page"] for sentence in sentences),
        "sentences_rejoined_across_nodes": sum(sentence["crosses_node"] for sentence in sentences),
        "page_basis": dict(sorted(Counter(sentence["page_basis"] for sentence in sentences).items())),
        "conversion_seconds_median": round(median(seconds), 3) if seconds else None,
        "conversion_seconds_per_page": round(median(seconds) / pages, 3) if seconds and pages else None,
        "peak_memory_bytes": max((run.get("peak_memory_bytes") or 0 for run in conversions), default=None) or None,
        "network_attempts": sum(run.get("network_attempts", 0) for run in conversions) if conversions else None,
    }


def _texts(db, extraction_id: str) -> list[str]:
    return [row[0] for row in db.execute("SELECT text FROM sentences WHERE extraction_id=? ORDER BY ordinal",
                                         (extraction_id,))]


def compare(db_a, db_b, *, extraction_a=None, extraction_b=None, details: Path | None = None) -> dict:
    extraction_a = extraction_a or only_extraction(db_a)
    extraction_b = extraction_b or only_extraction(db_b)
    a, b = metrics(db_a, extraction_a), metrics(db_b, extraction_b)
    if a["document_id"] != b["document_id"]:
        raise ValueError("The two extractions are of different documents")
    texts_a, texts_b = _texts(db_a, extraction_a), _texts(db_b, extraction_b)
    set_a, set_b = set(texts_a), set(texts_b)
    only_a = [text for text in texts_a if text not in set_b]
    only_b = [text for text in texts_b if text not in set_a]
    report = {
        "document_id": a["document_id"], "a": a, "b": b,
        "sentence_agreement": {
            "a_found_in_b": round(sum(text in set_b for text in texts_a) / len(texts_a), 4) if texts_a else None,
            "b_found_in_a": round(sum(text in set_a for text in texts_b) / len(texts_b), 4) if texts_b else None,
            "only_in_a": len(only_a), "only_in_b": len(only_b)},
    }
    if details is not None:
        details = Path(details)
        details.parent.mkdir(parents=True, exist_ok=True)
        with details.open("x", encoding="utf-8") as stream:  # never overwrite an earlier report
            json.dump({"document_id": a["document_id"], "only_in_a": only_a, "only_in_b": only_b},
                      stream, ensure_ascii=False, indent=2)
        report["details_written"] = True
    return report
