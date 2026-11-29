"""FTS5 keyword search over sentences, ranked by BM25.

User text is never passed to FTS5 as query syntax. ``sanitize`` keeps only
word tokens, quotes each one, and joins them with AND (default) or OR, so
operators, column filters and unbalanced quotes in the input cannot change the
query or raise a syntax error.
"""

from __future__ import annotations

import json
import re

STAGE = "index"
VERSION = "1"
DEFAULT_PARAMS = {"tokenizer": "porter unicode61 remove_diacritics 2"}

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
MAX_TERMS = 32


def sanitize(query: str, *, mode: str = "all", prefix: bool = False) -> str:
    if mode not in {"all", "any"}:
        raise ValueError("mode must be 'all' or 'any'")
    terms = list(dict.fromkeys(WORD.findall(query or "")))[:MAX_TERMS]
    if not terms:
        return ""
    quoted = [f'"{term}"' + ("*" if prefix else "") for term in terms]
    return (" AND " if mode == "all" else " OR ").join(quoted)


def build_index(db, extraction_id: str) -> int:
    db.execute("DELETE FROM sentence_fts WHERE extraction_id=?", (extraction_id,))
    db.execute("""INSERT INTO sentence_fts (sentence_id, extraction_id, text)
                  SELECT sentence_id, extraction_id, text FROM sentences WHERE extraction_id=?
                  ORDER BY ordinal""", (extraction_id,))
    return db.execute("SELECT COUNT(*) FROM sentence_fts WHERE extraction_id=?", (extraction_id,)).fetchone()[0]


def search(db, query: str, *, limit: int = 10, mode: str = "all", prefix: bool = False,
           extraction_id: str | None = None) -> list[dict]:
    expression = sanitize(query, mode=mode, prefix=prefix)
    if not expression:
        return []
    limit = max(1, min(int(limit), 200))
    sql = """SELECT f.sentence_id, bm25(sentence_fts) AS score,
                    snippet(sentence_fts, 2, '[', ']', ' ... ', 12) AS snippet,
                    s.text, s.extraction_id, s.page_first, s.page_last, s.crosses_page, n.heading_path
             FROM sentence_fts f JOIN sentences s ON s.sentence_id = f.sentence_id
             JOIN nodes n ON n.node_id = s.node_id
             WHERE sentence_fts MATCH ?"""
    args = [expression]
    if extraction_id:
        sql += " AND f.extraction_id = ?"
        args.append(extraction_id)
    sql += " ORDER BY score, s.extraction_id, s.ordinal LIMIT ?"
    args.append(limit)
    return [{**dict(row), "heading_path": json.loads(row["heading_path"])} for row in db.execute(sql, args)]


def current_hash(db, extraction_id: str) -> str:
    from .store import hash_value
    return hash_value([list(row) for row in db.execute(
        "SELECT sentence_id, text FROM sentence_fts WHERE extraction_id=? ORDER BY sentence_id", (extraction_id,))])


def run(db, extraction_id, params):
    if params.get("tokenizer") != DEFAULT_PARAMS["tokenizer"]:
        raise ValueError("The FTS5 tokenizer is fixed by the store schema")
    count = build_index(db, extraction_id)
    return {"indexed": count, "output_hash": current_hash(db, extraction_id)}
