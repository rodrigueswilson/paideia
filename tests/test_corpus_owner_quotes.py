"""An owner quote that starts a concept of its own (D-070 extension)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_agent as A
from corpus import concept_review as R
from corpus import concepts as C
from corpus import owner_quotes as O
from corpus import store
from tests.test_corpus_concept_review import QUOTE, make_store

RUNS = store.SCHEMA[store.SCHEMA.index("CREATE TABLE IF NOT EXISTS runs"):].split("\n);", 1)[0] + "\n)"
LABEL = "negative transfer (other sense)"


class NewConceptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        path = Path(self.tmp.name) / "store.sqlite"
        make_store(path)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(RUNS + """;
            ALTER TABLE units ADD COLUMN ordinal INTEGER DEFAULT 0;
            ALTER TABLE units ADD COLUMN search_text TEXT;""")
        R.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def add(self, label=LABEL, quote=QUOTE, **options):
        options = {"new": True, "aliases": ["negative transfer"], "scope": "the other sense", **options}
        return O.add(self.db, label, "AAAA0001", quote, **options)

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM concepts").fetchone()[0]

    def test_the_quote_starts_a_separate_open_concept(self):
        before = [tuple(r) for r in self.db.execute("SELECT * FROM concept_definitions WHERE concept_id='c1'")]
        stored = self.add()
        concept = R.concept_detail(self.db, stored["concept_id"])
        self.assertEqual((concept["pref_label"], concept["origin"], concept["status"], concept["scope_note"],
                          concept["aliases"]), (LABEL, "owner", "candidate", "the other sense", ["negative transfer"]))
        self.assertEqual([(g["quote"], g["found_by"], g["status"]) for g in concept["definitions"]],
                         [(QUOTE, ["owner"], "candidate")])
        self.assertEqual([tuple(r) for r in self.db.execute("SELECT * FROM concept_definitions WHERE concept_id='c1'")],
                         before)
        self.assertIn(stored["concept_id"], [c["concept_id"] for c in R.concept_queue(self.db)])

    def test_a_second_quote_joins_it_and_leaves_its_revision(self):
        first = self.add()
        second = O.add(self.db, LABEL, "BBBB0002", QUOTE, "partial")
        self.assertEqual((second["concept_id"], second["concept_revision"]),
                         (first["concept_id"], first["concept_revision"]))
        self.assertEqual(len(R.grouped_definitions(self.db, first["concept_id"])), 2)

    def test_a_label_in_use_or_a_failed_quote_creates_nothing(self):
        before = self.count()
        with self.assertRaisesRegex(O.QuoteError, "already a concept"):
            self.add(label="Negative Transfers")  # same grouping key as c1
        with self.assertRaisesRegex(O.QuoteError, "not in the text"):
            self.add(quote="Negative transfer is something this source never says.")
        with self.assertRaisesRegex(O.QuoteError, "alias of it is in the quote"):
            self.add(label="unrelated words", aliases=[])
        with self.assertRaisesRegex(O.QuoteError, "only for a new concept"):
            self.add(label="negative transfer", new=False)
        self.assertEqual(self.count(), before)

    def test_agent_and_pipeline_rebuilds_keep_the_concept(self):
        stored = self.add()
        A.clear(self.db)
        C.build_concepts(self.db, "run")
        self.assertIsNone(R.concept_detail(self.db, "c1"))  # the rebuild did replace the pipeline's concepts
        kept = R.concept_detail(self.db, stored["concept_id"])
        self.assertEqual((kept["aliases"], len(kept["definitions"])), (["negative transfer"], 1))


class OriginTest(unittest.TestCase):
    def test_a_store_made_before_accepts_owner_concepts_and_keeps_its_rows(self):
        db = sqlite3.connect(":memory:")
        old = "origin IN ('seed','extracted','agent')"
        db.executescript(C.SCHEMA.replace("origin IN ('seed','extracted','agent','owner')", old))
        row = "INSERT INTO concepts VALUES (?,'x','en',NULL,?,?,'candidate','r',NULL,NULL,NULL,'now')"
        db.execute(row, ("a", "a", "agent"))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(row, ("b", "b", "owner"))
        db.commit()
        C.ensure_schema(db)
        db.execute(row, ("b", "b", "owner"))
        self.assertEqual([r[0] for r in db.execute("SELECT concept_id FROM concepts ORDER BY 1")], ["a", "b"])
        db.close()


if __name__ == "__main__":
    unittest.main()
