"""Corpus store tests with the real, pinned Docling stack on synthetic fixtures only.

Skipped when docling-core is not installed. Full conversion of the synthetic
PDF runs only when PAIDEIA_DOCLING_CONVERT=1, because it loads Docling's
locally cached layout models (offline; nothing is downloaded or uploaded).
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from corpus import build as builder
from corpus import convert, sentences
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf

FIXTURES = Path(__file__).parent / "fixtures"
DOCLING_JSON = FIXTURES / "corpus_synthetic.docling.json"
HAS_CORE = importlib.util.find_spec("docling_core") is not None
CONVERT = os.environ.get("PAIDEIA_DOCLING_CONVERT") == "1" and importlib.util.find_spec("docling") is not None


def expectations(test, db, extraction_id):
    nodes = db.execute("SELECT * FROM nodes WHERE extraction_id=? ORDER BY ordinal", (extraction_id,)).fetchall()
    test.assertEqual(sum(row["is_furniture"] for row in nodes), 4)
    headings = [(row["text"], row["heading_level"]) for row in nodes if row["heading_level"] is not None]
    test.assertEqual(headings, [("Chapter 1 Memory and Practice", 1), ("1.1 Retrieval", 2), ("1.2 Feedback", 2)])
    test.assertEqual(json.loads(nodes[-2]["heading_path"]), ["Chapter 1 Memory and Practice", "1.2 Feedback"])
    rows = db.execute("SELECT * FROM sentences WHERE extraction_id=? ORDER BY ordinal", (extraction_id,)).fetchall()
    test.assertEqual(len(rows), 8)
    crossing = [row for row in rows if row["crosses_page"]]
    test.assertEqual(len(crossing), 1)
    test.assertTrue(crossing[0]["text"].endswith("a single long learning session, according to Ostrom and Pell (2010)."))
    test.assertEqual(sentences.verify(db, extraction_id), [])


@unittest.skipUnless(HAS_CORE, "docling-core is not installed")
class DoclingDocumentTest(unittest.TestCase):
    def test_structure_from_saved_docling_export(self):
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            result = builder.build(Path(folder) / "c.sqlite", pdf, docling_json=DOCLING_JSON)
            db = connect(Path(folder) / "c.sqlite")
            try:
                row = db.execute("SELECT origin, docling_version FROM extractions").fetchone()
                self.assertEqual(tuple(row), ("imported_json", None))
                expectations(self, db, result["extraction_id"])
            finally:
                db.close()


@unittest.skipUnless(CONVERT, "set PAIDEIA_DOCLING_CONVERT=1 with Docling 2.82.0 installed")
class DoclingConversionTest(unittest.TestCase):
    def test_convert_synthetic_pdf_offline(self):
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            db_path = Path(folder) / "c.sqlite"
            result = builder.build(db_path, pdf)
            self.assertTrue(result["stages"][1]["converted"])
            again = builder.build(db_path, pdf)
            self.assertEqual({stage["status"] for stage in again["stages"]}, {"skipped"})
            db = connect(db_path)
            try:
                settings = json.loads(db.execute("SELECT settings_json FROM extractions").fetchone()[0])
                self.assertFalse(settings["enable_remote_services"])
                self.assertEqual(result["extraction_id"],
                                 convert.extraction_for_conversion(result["document_id"], "2.82.0", settings))
                expectations(self, db, result["extraction_id"])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
