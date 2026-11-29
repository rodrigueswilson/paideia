import sqlite3
import unittest
from contextlib import closing

from anki_evidence.source_check import attachment_status


class AttachmentStatusTest(unittest.TestCase):
    def test_distinguishes_provenance_version_and_duplicate_bytes(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE sources(source_id TEXT,zotero_library_id INTEGER,zotero_item_key TEXT);
                CREATE TABLE source_documents(source_id TEXT,document_id TEXT,zotero_attachment_key TEXT);
                CREATE TABLE extractions(document_id TEXT,status TEXT);
                INSERT INTO sources VALUES ('s1',1,'first'),('s2',1,'second');
                INSERT INTO source_documents VALUES ('s1','sha1','att1'),('s2','sha2','att2');
                INSERT INTO extractions VALUES ('sha1','complete'),('sha2','pending');
            """)
            cases = [
                ("first", "att1", "sha1", "indexed"),
                ("first", "new", "sha1", "attachment_mapping_changed"),
                ("first", "att1", "sha3", "version_changed"),
                ("second", "att2", "sha2", "extraction_incomplete"),
                ("third", "att3", "sha1", "indexed_under_other_record"),
                ("third", "att3", "sha3", "needs_extraction"),
            ]
            for key, att, sha, expected in cases:
                with self.subTest(expected=expected):
                    self.assertEqual(attachment_status(db, {
                        "zotero_library_id": 1,
                        "zotero_item_key": key,
                        "zotero_attachment_key": att,
                        "source_sha256": sha,
                    }), expected)
