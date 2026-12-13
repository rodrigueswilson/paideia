import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from concept_graph.store import GraphStore, project_mentions


class ConceptGraphTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "source.sqlite"
        self.graph = GraphStore(Path(self.tmp.name) / "graph.sqlite")
        with closing(sqlite3.connect(self.src)) as db, db:
            db.executescript("""
                CREATE TABLE sources(source_id TEXT, title TEXT,
                                     zotero_library_id INTEGER, zotero_item_key TEXT);
                CREATE TABLE source_documents(source_id TEXT, document_id TEXT);
                CREATE TABLE extractions(extraction_id TEXT, document_id TEXT);
                CREATE TABLE elements(element_id TEXT, extraction_id TEXT, local_page INTEGER,
                                      content TEXT, kind TEXT);
                INSERT INTO sources VALUES ('s1','Synthetic classroom article',1,'ABC123');
                INSERT INTO source_documents VALUES ('s1','d1');
                INSERT INTO extractions VALUES ('x1','d1');
                INSERT INTO elements VALUES ('e1','x1',3,
                    'A synthetic passage mentions funds of knowledge and Pierre Bourdieu.', 'text');
                INSERT INTO elements VALUES ('e2','x1',4,
                    'A synthetic passage has no seeded concept.', 'text');
            """)

    def test_projection_is_idempotent_and_keeps_locators_without_passage_text(self):
        first = project_mentions(self.src, self.graph)
        second = project_mentions(self.src, self.graph)
        self.assertEqual(first, second)
        self.assertEqual(first["passage_nodes"], 1)
        self.assertEqual(first["mention_edges"], 2)
        result = self.graph.evidence_map("concept:funds_of_knowledge")
        self.assertEqual(result["passages"][0]["local_pdf_page"], 3)
        self.assertEqual(result["passages"][0]["element_id"], "e1")
        self.assertEqual(result["passages"][0]["zotero_item_key"], "ABC123")
        self.assertEqual(result["passages"][0]["review_status"], "candidate")
        with closing(sqlite3.connect(self.graph.path)) as db:
            labels = " ".join(row[0] for row in db.execute("SELECT label FROM nodes"))
        self.assertNotIn("synthetic passage", labels.lower())

    def test_external_link_stays_candidate(self):
        project_mentions(self.src, self.graph)
        self.graph.add_external_candidate("person:pierre_bourdieu", "wikidata", "Q123")
        self.graph.add_external_candidate("person:pierre_bourdieu", "wikidata", "Q123")
        with closing(sqlite3.connect(self.graph.path)) as db:
            rows = db.execute("SELECT match_status FROM external_candidates").fetchall()
        self.assertEqual(rows, [("candidate",)])

    def test_missing_source_does_not_create_candidate_data(self):
        with self.assertRaises(FileNotFoundError):
            project_mentions(Path(self.tmp.name) / "missing.sqlite", self.graph)
        with closing(sqlite3.connect(self.graph.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nodes").fetchone()[0], 0)

    def test_changed_extraction_requires_fresh_projection(self):
        project_mentions(self.src, self.graph)
        with closing(sqlite3.connect(self.src)) as db, db:
            db.execute("INSERT INTO elements VALUES ('e3','x1',5,'translanguaging','text')")
        with self.assertRaisesRegex(ValueError, "fresh derived graph"):
            project_mentions(self.src, self.graph)


if __name__ == "__main__":
    unittest.main()
