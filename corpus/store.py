"""Schema and connection helpers for the single-file corpus store."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from source_ingest.pipeline import stable_id  # same content-addressed IDs as the ingest store

SCHEMA_VERSION = 5
# Version 2 adds the 'charspan_repaired' page basis and extractions.dependencies_json.
# Version 3 adds the sentence map between extractions (sentence_map, sentence_map_members).
# Version 4 adds phase 2 claim candidates (candidates, candidate_checks, model_calls).
# Version 5 adds pre-filtered paragraph units (skipped_units) and candidates.context_sources_json.
# Older stores are upgraded in place; their rows are kept unchanged.

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,              -- SHA-256 of the PDF bytes
    format TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    page_count INTEGER NOT NULL,
    zotero_library_id INTEGER, zotero_item_key TEXT,
    first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extractions (
    extraction_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(document_id),
    engine TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('converted','imported_json','ingest_export')),
    settings_json TEXT NOT NULL,
    docling_version TEXT,
    docling_json_sha256 TEXT NOT NULL,
    docling_json BLOB,                         -- zlib-compressed export, kept so structure can be rebuilt
    created_at TEXT NOT NULL,
    dependencies_json TEXT                     -- installed Docling dependency closure; NULL unless converted here
);
CREATE TABLE IF NOT EXISTS pages (               -- rows from source_ingest.page_map
    document_id TEXT NOT NULL REFERENCES documents(document_id),
    local_page INTEGER NOT NULL CHECK(local_page >= 1),
    book_pdf_page INTEGER CHECK(book_pdf_page >= 1),
    printed_page_label TEXT,
    label_source TEXT NOT NULL CHECK(label_source IN
        ('parent_pdf_label','attachment_pdf_label','manifest_offset','unavailable')),
    parent_document_id TEXT,
    reviewed_folio TEXT, folio_review_id TEXT,  -- from a reviewed folio plan, when one applies
    width REAL, height REAL,
    pdf_text TEXT NOT NULL,
    pdf_text_sha256 TEXT NOT NULL,
    PRIMARY KEY(document_id, local_page)
);
CREATE TABLE IF NOT EXISTS nodes (
    node_id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES extractions(extraction_id),
    docling_ref TEXT NOT NULL,
    parent_id TEXT REFERENCES nodes(node_id),
    ordinal INTEGER NOT NULL,                  -- reading order from iterate_items()
    depth INTEGER NOT NULL,
    in_reading_order INTEGER NOT NULL CHECK(in_reading_order IN (0,1)),
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    content_layer TEXT,
    is_furniture INTEGER NOT NULL CHECK(is_furniture IN (0,1)),
    heading_level INTEGER,
    heading_path TEXT NOT NULL,                -- JSON list of enclosing heading texts
    text TEXT NOT NULL,                        -- Docling text, verbatim
    page_first INTEGER, page_last INTEGER,
    pages_json TEXT NOT NULL,                  -- every provenance page, in order
    boxes_json TEXT NOT NULL,                  -- [{page, bbox, charspan}] for every provenance entry
    detail_json TEXT NOT NULL,
    UNIQUE(extraction_id, docling_ref),
    UNIQUE(extraction_id, ordinal)
);
CREATE INDEX IF NOT EXISTS idx_nodes_parent ON nodes(parent_id);
CREATE INDEX IF NOT EXISTS idx_nodes_page ON nodes(extraction_id, page_first);
CREATE TABLE IF NOT EXISTS sentences (
    sentence_id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES extractions(extraction_id),
    ordinal INTEGER NOT NULL,
    node_id TEXT NOT NULL REFERENCES nodes(node_id),
    char_start INTEGER NOT NULL,               -- offset in nodes.text of node_id
    end_node_id TEXT NOT NULL REFERENCES nodes(node_id),
    char_end INTEGER NOT NULL,                 -- exclusive offset in nodes.text of end_node_id
    node_ids_json TEXT NOT NULL,               -- every node the sentence covers, in order
    text TEXT NOT NULL,                        -- normalized: line-wrap repair, collapsed whitespace
    page_first INTEGER, page_last INTEGER,
    pages_json TEXT NOT NULL,
    page_basis TEXT NOT NULL CHECK(page_basis IN ('charspan','charspan_repaired','node_range','none')),
    crosses_page INTEGER NOT NULL CHECK(crosses_page IN (0,1)),
    crosses_node INTEGER NOT NULL CHECK(crosses_node IN (0,1)),
    UNIQUE(extraction_id, ordinal)
);
CREATE INDEX IF NOT EXISTS idx_sentences_node ON sentences(node_id);
CREATE VIRTUAL TABLE IF NOT EXISTS sentence_fts USING fts5(
    sentence_id UNINDEXED, extraction_id UNINDEXED, text,
    tokenize='porter unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS sentence_map (           -- corpus.crosswalk: sentences of one extraction in another
    from_extraction_id TEXT NOT NULL,          -- may live in another store, so no foreign key
    to_extraction_id TEXT NOT NULL,
    group_no INTEGER NOT NULL,                 -- reading-order position of the group
    relation TEXT NOT NULL CHECK(relation IN ('identical','typographic','split','merged','regrouped',
                                              'edited','removed','added')),
    from_ids_json TEXT NOT NULL,
    to_ids_json TEXT NOT NULL,
    pages_agree INTEGER CHECK(pages_agree IN (0,1)),
    needs_review INTEGER NOT NULL CHECK(needs_review IN (0,1)),
    run_id TEXT NOT NULL,
    PRIMARY KEY(from_extraction_id, to_extraction_id, group_no)
);
CREATE TABLE IF NOT EXISTS sentence_map_members (
    from_extraction_id TEXT NOT NULL,
    to_extraction_id TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('from','to')),
    sentence_id TEXT NOT NULL,
    group_no INTEGER NOT NULL,
    PRIMARY KEY(from_extraction_id, to_extraction_id, side, sentence_id)
);
CREATE INDEX IF NOT EXISTS idx_sentence_map_members ON sentence_map_members(sentence_id);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL,
    subject TEXT NOT NULL,                     -- what the stage ran on, e.g. an extraction ID
    input_hash TEXT NOT NULL,
    method_hash TEXT NOT NULL,
    model_id TEXT,                             -- model of a model-backed stage (phase 2); NULL otherwise
    params_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','complete','failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    output_hash TEXT,
    summary_json TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_key ON runs(stage, subject, input_hash, method_hash, status);
CREATE TABLE IF NOT EXISTS candidates (          -- phase 2: drafted claims; never approved or published here
    candidate_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,                      -- the 'candidates' run that wrote the row
    extraction_id TEXT NOT NULL REFERENCES extractions(extraction_id),
    node_id TEXT NOT NULL REFERENCES nodes(node_id),   -- the paragraph unit (start node of its sentences)
    ordinal INTEGER NOT NULL,                  -- order within the run
    claim TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('aligned','rejected')),
    reject_reason TEXT,                        -- why code rejected the claim (no aligned span, unknown sentence...)
    sentence_ids_json TEXT NOT NULL,           -- supporting sentences, in reading order
    spans_json TEXT NOT NULL,                  -- [{sentence_id, quote, start, end, mode}] offsets into sentences.text
    attribution_json TEXT NOT NULL,            -- {"type": "own"|"reported", "citations": [...]}
    qualifier_flags_json TEXT NOT NULL,        -- cues in the spans missing from the claim (proposal 4.4)
    attribution_flags_json TEXT NOT NULL,      -- attribution rule findings (proposal 4.4)
    trace_json TEXT NOT NULL,                  -- the select / disambiguate step output for the source sentence(s)
    context_flags_json TEXT NOT NULL DEFAULT '[]',  -- the claim does not stand alone (pronoun or connective opener)
    context_sources_json TEXT NOT NULL DEFAULT '{}',  -- where words outside the spans came from (proposal W3)
    UNIQUE(run_id, ordinal)
);
CREATE INDEX IF NOT EXISTS idx_candidates_run ON candidates(run_id, status);
CREATE TABLE IF NOT EXISTS skipped_units (       -- paragraph units the deterministic pre-filter skipped (W1)
    run_id TEXT NOT NULL,                      -- the 'candidates' run that skipped the unit
    node_id TEXT NOT NULL REFERENCES nodes(node_id),
    reason TEXT NOT NULL,                      -- e.g. 'reference_entry', 'instruction'
    PRIMARY KEY(run_id, node_id)
);
CREATE TABLE IF NOT EXISTS candidate_checks (    -- independent checks; scores sort the queue and approve nothing
    candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id),
    check_name TEXT NOT NULL,                  -- e.g. 'support'
    run_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    score REAL NOT NULL,
    detail_json TEXT NOT NULL,
    PRIMARY KEY(candidate_id, check_name, run_id)
);
CREATE TABLE IF NOT EXISTS model_calls (         -- cache of deterministic local model calls, by request hash
    request_sha256 TEXT PRIMARY KEY,
    model_id TEXT NOT NULL,
    response_json TEXT NOT NULL,
    duration_ms INTEGER,
    created_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def hash_value(value) -> str:
    return sha256(canonical(value).encode()).hexdigest()


def connect(path) -> sqlite3.Connection:
    """Open (and create if needed) a corpus store."""
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            db.executescript(SCHEMA)
            row = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row is None:
                db.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
            elif int(row[0]) == 1:
                _upgrade_from_1(db)
            elif int(row[0]) in (2, 3, 4):  # versions 3 to 5 add tables (the schema script creates them) and columns
                db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),))
            elif int(row[0]) != SCHEMA_VERSION:
                raise ValueError(f"Unsupported corpus store schema version {row[0]}")
            # stores created by earlier phase 2 development builds lack this column
            if "context_flags_json" not in {r[1] for r in db.execute("PRAGMA table_info(candidates)")}:
                db.execute("ALTER TABLE candidates ADD COLUMN context_flags_json TEXT NOT NULL DEFAULT '[]'")
            if "context_sources_json" not in {r[1] for r in db.execute("PRAGMA table_info(candidates)")}:
                db.execute("ALTER TABLE candidates ADD COLUMN context_sources_json TEXT NOT NULL DEFAULT '{}'")
    except Exception:
        db.close()
        raise
    return db


def _upgrade_from_1(db) -> None:
    """Add extractions.dependencies_json and widen the sentences.page_basis check.

    SQLite cannot alter a CHECK, so the sentences table is rebuilt.
    """
    if "dependencies_json" not in {row[1] for row in db.execute("PRAGMA table_info(extractions)")}:
        db.execute("ALTER TABLE extractions ADD COLUMN dependencies_json TEXT")
    start = SCHEMA.index("CREATE TABLE IF NOT EXISTS sentences")
    definition = SCHEMA[start:SCHEMA.index(");", start) + 2].replace(
        "CREATE TABLE IF NOT EXISTS sentences", "CREATE TABLE sentences_v2")
    db.execute("PRAGMA foreign_keys=OFF")
    db.execute(definition)
    db.execute("INSERT INTO sentences_v2 SELECT * FROM sentences")
    db.execute("DROP TABLE sentences")
    db.execute("ALTER TABLE sentences_v2 RENAME TO sentences")
    db.execute("CREATE INDEX IF NOT EXISTS idx_sentences_node ON sentences(node_id)")
    db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),))
    db.execute("PRAGMA foreign_keys=ON")


def summary(db) -> dict:
    return {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            for name in ("documents", "extractions", "pages", "nodes", "sentences", "runs", "candidates",
                         "candidate_checks", "skipped_units")}


__all__ = ["connect", "stable_id", "hash_value", "canonical", "now", "summary", "SCHEMA_VERSION"]
