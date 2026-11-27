"""A rebuildable graph projection from source_ingest records.

Mentions are candidate links, never statements that a source supports a claim.
The projection stores locator metadata but no extracted source passage text.
"""

import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


# Small, transparent seed vocabulary for the first READ 520 source group.
# More terms and disambiguation require review; these are not automatic NER claims.
VOCABULARY = {
    "concept:funds_of_knowledge": ("concept", "funds of knowledge", ("funds of knowledge",)),
    "concept:funds_of_identity": ("concept", "funds of identity", ("funds of identity",)),
    "concept:translanguaging": ("concept", "translanguaging", ("translanguaging",)),
    "concept:biliteracy": ("concept", "biliteracy", ("biliteracy", "biliterate")),
    "concept:intersectionality": ("concept", "intersectionality", ("intersectionality", "intersectional")),
    "concept:cultural_hybridity": ("concept", "cultural hybridity", ("cultural hybridity", "hybridity")),
    "concept:deficit_thinking": ("concept", "deficit thinking", ("deficit thinking", "deficit model")),
    "concept:confianza": ("concept", "confianza", ("confianza",)),
    "person:pierre_bourdieu": ("person", "Pierre Bourdieu", ("Pierre Bourdieu", "Bourdieu")),
    "person:ofelia_garcia": ("person", "Ofelia García", ("Ofelia García", "Ofelia Garcia")),
    "person:carla_espana": ("person", "Carla España", ("Carla España", "Carla Espana")),
    "person:luis_moll": ("person", "Luis Moll", ("Luis Moll", "Luis C. Moll")),
}


def _id(*parts):
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _mentioned(text, aliases):
    return any(re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text, re.IGNORECASE)
               for alias in aliases)


class GraphStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS nodes (
                node_id TEXT PRIMARY KEY, kind TEXT NOT NULL
                    CHECK(kind IN ('concept','person','source','passage')),
                label TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS edges (
                edge_id TEXT PRIMARY KEY,
                from_id TEXT NOT NULL REFERENCES nodes(node_id),
                predicate TEXT NOT NULL CHECK(predicate IN ('HAS_PASSAGE','MENTIONS')),
                to_id TEXT NOT NULL REFERENCES nodes(node_id),
                review_status TEXT NOT NULL CHECK(review_status IN ('candidate','verified','rejected')),
                extraction_id TEXT, element_id TEXT, local_page INTEGER,
                origin TEXT NOT NULL,
                UNIQUE(from_id,predicate,to_id,element_id)
            );
            CREATE INDEX IF NOT EXISTS idx_edges_to ON edges(to_id,predicate,review_status);
            CREATE TABLE IF NOT EXISTS external_candidates (
                node_id TEXT NOT NULL REFERENCES nodes(node_id),
                provider TEXT NOT NULL CHECK(provider IN ('wikidata','google_kg')),
                external_id TEXT NOT NULL, match_status TEXT NOT NULL
                    CHECK(match_status IN ('candidate','verified','rejected')),
                checked_at TEXT NOT NULL, PRIMARY KEY(node_id,provider,external_id)
            );
            CREATE TABLE IF NOT EXISTS source_refs (
                node_id TEXT PRIMARY KEY REFERENCES nodes(node_id),
                zotero_library_id INTEGER NOT NULL, zotero_item_key TEXT NOT NULL,
                UNIQUE(zotero_library_id,zotero_item_key)
            );
            CREATE TABLE IF NOT EXISTS projection_meta (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
            """)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def evidence_map(self, entity_id):
        """Return candidate passages grouped by source; no support assertion."""
        with closing(self.connect()) as db:
            node = db.execute("SELECT kind,label FROM nodes WHERE node_id=?", (entity_id,)).fetchone()
            if node is None:
                raise KeyError(entity_id)
            rows = db.execute("""
                SELECT s.label, s.node_id, sr.zotero_library_id, sr.zotero_item_key,
                       e.local_page, e.element_id,
                       e.extraction_id, e.review_status
                FROM edges e JOIN nodes p ON p.node_id=e.from_id
                JOIN edges h ON h.to_id=p.node_id AND h.predicate='HAS_PASSAGE'
                JOIN nodes s ON s.node_id=h.from_id
                JOIN source_refs sr ON sr.node_id=s.node_id
                WHERE e.to_id=? AND e.predicate='MENTIONS'
                ORDER BY s.label, e.local_page, e.element_id
            """, (entity_id,)).fetchall()
        return {"entity_id": entity_id, "kind": node[0], "label": node[1],
                "passages": [dict(zip(("source", "source_id", "zotero_library_id", "zotero_item_key",
                                       "local_pdf_page", "element_id", "extraction_id", "review_status"),
                                      row)) for row in rows]}

    def add_external_candidate(self, node_id, provider, external_id):
        """Record an external entity suggestion, without asserting equivalence."""
        if provider not in {"wikidata", "google_kg"}:
            raise ValueError("Unsupported external provider")
        with closing(self.connect()) as db, db:
            if db.execute("SELECT 1 FROM nodes WHERE node_id=?", (node_id,)).fetchone() is None:
                raise KeyError(node_id)
            db.execute("INSERT OR IGNORE INTO external_candidates VALUES (?,?,?,?,?)",
                       (node_id, provider, external_id, "candidate",
                        datetime.now(timezone.utc).isoformat()))


def project_mentions(source_db, graph):
    """Read source_ingest SQLite and produce idempotent candidate graph edges."""
    source_db = Path(source_db)
    if not source_db.is_file():
        raise FileNotFoundError(source_db)
    uri = source_db.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as src, closing(graph.connect()) as dst, dst:
        src.execute("SELECT 1 FROM elements LIMIT 1")  # fail before any graph mutation
        identity_rows = src.execute("""
            SELECT sd.source_id, sd.document_id, x.extraction_id
            FROM source_documents sd JOIN extractions x ON x.document_id=sd.document_id
            ORDER BY sd.source_id, sd.document_id, x.extraction_id
        """).fetchall()
        element_count = src.execute("SELECT COUNT(*) FROM elements").fetchone()[0]
        fingerprint = _id(*(":".join(row) for row in identity_rows), str(element_count))
        existing = dst.execute("SELECT value FROM projection_meta WHERE key='source_fingerprint'").fetchone()
        if existing and existing[0] != fingerprint:
            raise ValueError("Source/extraction set changed; build a fresh derived graph database")
        dst.execute("INSERT OR IGNORE INTO projection_meta VALUES ('source_fingerprint',?)", (fingerprint,))
        dst.executemany("INSERT OR IGNORE INTO nodes VALUES (?,?,?)",
                        ((key, kind, label) for key, (kind, label, _) in VOCABULARY.items()))
        query = """
            SELECT s.source_id, s.title, s.zotero_library_id, s.zotero_item_key,
                   e.element_id, e.extraction_id,
                   e.local_page, e.content
            FROM sources s
            JOIN source_documents sd ON sd.source_id=s.source_id
            JOIN extractions x ON x.document_id=sd.document_id
            JOIN elements e ON e.extraction_id=x.extraction_id
            WHERE e.kind='text' AND e.content IS NOT NULL
        """
        examined = 0
        for source_id, title, library_id, item_key, element_id, extraction_id, page, content in src.execute(query):
            examined += 1
            matches = [key for key, (_, _, aliases) in VOCABULARY.items()
                       if _mentioned(content, aliases)]
            if not matches:
                continue
            source_node = "source:" + source_id
            passage_node = "passage:" + element_id
            dst.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?)", (source_node, "source", title))
            dst.execute("INSERT OR IGNORE INTO source_refs VALUES (?,?,?)",
                        (source_node, library_id, item_key))
            dst.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?)",
                        (passage_node, "passage", f"PDF page {page}" if page else "PDF page unknown"))
            dst.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?,?,?,?,?,?,?)",
                        (_id(source_node, "HAS_PASSAGE", passage_node), source_node, "HAS_PASSAGE",
                         passage_node, "candidate", extraction_id, element_id, page, "docling"))
            for key in matches:
                dst.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?,?,?,?,?,?,?)",
                            (_id(passage_node, "MENTIONS", key), passage_node, "MENTIONS",
                             key, "candidate", extraction_id, element_id, page, "term_match"))
        counts = dict(dst.execute("SELECT predicate,COUNT(*) FROM edges GROUP BY predicate"))
        return {"examined_text_elements": examined, "passage_nodes": counts.get("HAS_PASSAGE", 0),
                "mention_edges": counts.get("MENTIONS", 0), "status": "candidate_only"}
