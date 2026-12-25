"""Import of code-checked agent concept entries (D-067) on a synthetic store."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_agent as A
from corpus import concept_verify as V
from corpus import concepts as C
from corpus import store

TEXT_1 = ("Crosslinguistic influence (CLI) refers to the influence of one language on another. "
          "Transfer is a common cover term for it.")
TEXT_2 = "In this paper, crosslinguistic influence means any effect of a known language on a new one."


def entry(label, unit, quote, text, *, aliases=(), strength="defines", source="AAAA0001"):
    start = text.index(quote)
    return {"label": label, "aliases": list(aliases), "unit_id": unit, "char_start": start,
            "char_end": start + len(quote), "quote": quote, "strength": strength, "note": "",
            "source": source, "batch": "test"}


class AgentImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.db = store.connect(Path(self.tmp.name) / "s.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE units (unit_id TEXT PRIMARY KEY, text TEXT NOT NULL)")  # what the import reads
        self.db.executemany("INSERT INTO units VALUES (?,?)", [("u1", TEXT_1), ("u2", TEXT_2)])
        V.ensure_schema(self.db)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_same_label_from_two_sources_is_one_concept_with_two_definitions(self):
        entries = [
            entry("crosslinguistic influence", "u1", "Crosslinguistic influence (CLI) refers to the influence of one "
                  "language on another", TEXT_1, aliases=["CLI"]),
            entry("Crosslinguistic influences", "u2", "crosslinguistic influence means any effect of a known "
                  "language on a new one", TEXT_2, strength="partial", source="BBBB0002"),
        ]
        result = A.import_entries(self.db, entries)
        self.assertEqual(result["summary"]["concepts_new"], 1)
        rows = self.db.execute("SELECT * FROM concept_definitions WHERE origin='agent'").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["status"] for r in rows}, {"candidate"})
        concept = self.db.execute("SELECT * FROM concepts WHERE origin='agent'").fetchone()
        self.assertEqual((concept["status"], concept["pref_label"]), ("candidate", "crosslinguistic influence"))
        self.assertEqual(json.loads(concept["stats_json"])["sources"], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)
        for r in rows:
            text = self.db.execute("SELECT text FROM units WHERE unit_id=?", (r["unit_id"],)).fetchone()[0]
            self.assertEqual(text[r["char_start"]:r["char_end"]], r["quote"])

    def test_bad_entries_are_dropped_with_a_reason(self):
        good = entry("transfer", "u1", "Transfer is a common cover term for it", TEXT_1)
        invented = {**good, "label": "transfer", "quote": "Transfer is the copying of rules", "char_start": 0,
                    "char_end": 5}
        missing = entry("interference", "u1", "Transfer is a common cover term for it", TEXT_1)
        unknown = {**good, "unit_id": "nope"}
        result = A.import_entries(self.db, [good, invented, missing, unknown])
        self.assertEqual(result["summary"]["kept"], 1)
        self.assertEqual(result["summary"]["dropped"], {"not_in_unit": 1, "term_missing": 1, "unknown_unit": 1})

    def test_match_attaches_to_an_extracted_concept_and_rerun_replaces_own_rows(self):
        self.db.execute("INSERT INTO concepts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("c-local", "transfer", "en", None, C.norm_key("transfer"), "extracted", "candidate", "r1",
                         "{}", None, "run-local", store.now()))
        self.db.execute("INSERT INTO concept_definitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("d-local", "c-local", "r1", "u1", 0, 10, TEXT_1[:10], "partial", "search", 1, "candidate",
                         "run-local"))
        self.db.commit()
        good = entry("transfer", "u1", "Transfer is a common cover term for it", TEXT_1, aliases=["CLI"])
        first = A.import_entries(self.db, [good])
        self.assertEqual((first["summary"]["concepts_new"], first["summary"]["concepts_attached"]), (0, 1))
        self.assertEqual(self.db.execute("SELECT concept_id FROM concept_definitions WHERE origin='agent'").fetchone()[0],
                         "c-local")
        self.assertEqual(A.import_entries(self.db, [good])["status"], "skipped")
        A.import_entries(self.db, [good], force=True)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions WHERE origin='agent'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions WHERE origin='search'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT origin FROM concepts WHERE concept_id='c-local'").fetchone()[0],
                         "extracted")

    def test_alias_naming_another_concept_proposes_a_merge_only(self):
        entries = [
            entry("crosslinguistic influence", "u1", "Crosslinguistic influence (CLI) refers to the influence of one "
                  "language on another", TEXT_1, aliases=["CLI", "transfer"]),
            entry("transfer", "u1", "Transfer is a common cover term for it", TEXT_1),
        ]
        A.import_entries(self.db, entries)
        merges = self.db.execute("SELECT * FROM concept_merges").fetchall()
        self.assertEqual(len(merges), 1)
        self.assertEqual((merges[0]["status"], merges[0]["method"]), ("candidate", "string"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concepts WHERE origin='agent'").fetchone()[0], 2)

    def test_local_queue_and_local_rerun_leave_agent_rows_alone(self):
        A.import_entries(self.db, [entry("transfer", "u1", "Transfer is a common cover term for it", TEXT_1)])
        self.assertEqual(V.queue(self.db), [])
        self.db.execute("DELETE FROM concept_definitions WHERE status='candidate' AND origin IN ('local','search')")
        self.assertEqual(len(A.queue(self.db)), 1)

    def test_graph_shows_agent_concepts_with_alias_edges(self):
        from corpus import concept_graph as G
        entries = [
            entry("crosslinguistic influence", "u1", "Crosslinguistic influence (CLI) refers to the influence of one "
                  "language on another", TEXT_1, aliases=["transfer"]),
            entry("transfer", "u1", "Transfer is a common cover term for it", TEXT_1, strength="partial"),
        ]
        A.import_entries(self.db, entries)
        locators = json.dumps([{"page": 1, "charspan": None}])
        self.db.executescript(f"""
            CREATE TABLE source_meta (document_id TEXT, zotero_item_key TEXT, title TEXT, item_type TEXT, year TEXT,
                                      doi TEXT, batch TEXT);
            INSERT INTO source_meta VALUES ('doc1', 'AAAA0001', 'Transfer Book', 'book', '2008', NULL, NULL);
            INSERT INTO documents (document_id, format, byte_size, page_count, first_seen)
                VALUES ('doc1', 'pdf', 1, 30, 'now');
            INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json, docling_json_sha256,
                                     created_at) VALUES ('x1', 'doc1', 'docling', 'converted', '{{}}', 'h', 'now');
            ALTER TABLE units ADD COLUMN extraction_id TEXT DEFAULT 'x1';
            ALTER TABLE units ADD COLUMN node_ids_json TEXT DEFAULT '[]';
            ALTER TABLE units ADD COLUMN locators_json TEXT DEFAULT '{locators}';""")
        graph = G.build_graph(self.db)
        self.assertEqual(sorted(c["label"] for c in graph["concepts"]), ["crosslinguistic influence", "transfer"])
        self.assertEqual({d["origin"] for c in graph["concepts"] for d in c["definitions"]}, {"agent"})
        self.assertIn("related", {e["kind"] for e in graph["edges"]})  # a non-abbreviation alias is not "same"

    def test_old_check_constraints_are_widened_in_place(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE concepts (concept_id TEXT PRIMARY KEY, origin TEXT NOT NULL "
                   "CHECK(origin IN ('seed','extracted')))")
        db.execute("CREATE INDEX concepts_origin ON concepts(origin)")
        db.execute("INSERT INTO concepts VALUES ('a','seed')")
        self.assertTrue(C.widen_check(db, "concepts", "origin IN ('seed','extracted')",
                                      "origin IN ('seed','extracted','agent')"))
        db.execute("INSERT INTO concepts VALUES ('b','agent')")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM concepts").fetchone()[0], 2)
        self.assertIsNotNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='concepts_origin'").fetchone())
        self.assertFalse(C.widen_check(db, "concepts", "origin IN ('seed','extracted')", "x"))


if __name__ == "__main__":
    unittest.main()
