import hashlib
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from anki_evidence.workbench import ReviewStore


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.anki = root / "copy.anki2"
        self.source = root / "sources.sqlite"
        self.pdf = root / "fixture.pdf"
        self.pdf.write_bytes(b"synthetic document identity fixture")
        digest = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        with closing(sqlite3.connect(self.anki)) as db, db:
            db.create_collation("unicase", lambda a, b: (a > b) - (a < b))
            db.executescript("""
                CREATE TABLE decks(id INTEGER, name TEXT COLLATE unicase);
                CREATE TABLE cards(id INTEGER, nid INTEGER, did INTEGER, odid INTEGER);
                CREATE TABLE notes(id INTEGER, flds TEXT);
                INSERT INTO decks VALUES(1,'Deck');
                INSERT INTO cards VALUES(2,3,1,0);
                INSERT INTO notes VALUES(3,'Question' || char(31) || 'Answer');
            """)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.executescript("""
                CREATE TABLE sources(source_id TEXT,zotero_item_key TEXT);
                CREATE TABLE source_documents(source_id TEXT,document_id TEXT);
                CREATE TABLE extractions(extraction_id TEXT,document_id TEXT,status TEXT);
                CREATE TABLE elements(element_id TEXT,extraction_id TEXT,kind TEXT,local_page INTEGER,content TEXT);
                INSERT INTO sources VALUES ('source','TESTKEY');
                INSERT INTO elements VALUES ('element','v1','text',1,'A test concept appears here.');
            """)
            db.execute("INSERT INTO source_documents VALUES ('source',?)", (digest,))
            db.execute("INSERT INTO extractions VALUES ('v1',?,'complete')", (digest,))
        self.store = ReviewStore(root / "review.sqlite")
        self.store.inventory(self.anki, "Deck")
        self.claim = self.store.add_claim(3, "A test concept appears.", "paraphrase")
        self.store.mark_decomposed(3)

    def review(self, candidate, stance="supports", page=1):
        return self.store.review(self.source, self.claim, candidate, self.pdf,
                                 stance, "Synthetic attestation", "Tester", checked_page=page)

    def test_match_requires_review_and_draft_rejects_conflict(self):
        candidate = self.store.search(self.source, self.claim, ["test concept"])[0]["candidate_id"]
        self.store.search(self.source, self.claim, ["test concept"])
        self.assertEqual(self.store.summary()["candidates"], 1)
        with self.assertRaises(ValueError):
            self.store.decide(self.source, self.claim, "supported", "Match only", "Tester")
        with self.assertRaises(ValueError):
            self.review(candidate, page=2)
        self.review(candidate)
        self.store.decide(self.source, self.claim, "supported", "Checked page", "Tester")
        self.assertIn("local PDF p. 1", self.store.draft(self.source, "Title", "Objective", [self.claim]))
        self.review(candidate, "contradicts")
        with self.assertRaises(ValueError):
            self.store.draft(self.source, "Title", "Objective", [self.claim])

    def test_changed_source_and_card_invalidate_review(self):
        candidate = self.store.search(self.source, self.claim, ["concept"])[0]["candidate_id"]
        self.review(candidate)
        self.store.decide(self.source, self.claim, "supported", "Checked page", "Tester")
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("UPDATE elements SET local_page=2")
        with self.assertRaises(ValueError):
            self.store.draft(self.source, "Title", "Objective", [self.claim])
        with closing(sqlite3.connect(self.anki)) as db, db:
            db.execute("UPDATE notes SET flds='Changed'")
        self.assertEqual(self.store.inventory(self.anki, "Deck")["changed_cards"], 1)
        with self.assertRaises(ValueError):
            self.store.search(self.source, self.claim, ["concept"])
        self.assertNotEqual(self.store.add_claim(3, "A test concept appears.", "paraphrase"), self.claim)
