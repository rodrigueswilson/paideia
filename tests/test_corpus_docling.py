"""Corpus store tests with the real, pinned Docling stack on synthetic fixtures only.

Skipped when docling-core is not installed. Full conversion of the synthetic
PDF runs only when PAIDEIA_DOCLING_CONVERT=1, because it loads Docling's
locally cached layout models (offline; nothing is downloaded or uploaded).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from corpus import build as builder
from corpus import convert, sentences, trial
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
            result = builder.build(Path(folder) / "c.sqlite", pdf, docling_json=DOCLING_JSON, without_folios=True)
            db = connect(Path(folder) / "c.sqlite")
            try:
                row = db.execute("SELECT origin, docling_version FROM extractions").fetchone()
                self.assertEqual(tuple(row), ("imported_json", None))
                expectations(self, db, result["extraction_id"])
            finally:
                db.close()


@unittest.skipUnless(HAS_CORE and importlib.util.find_spec("docling") is not None, "Docling is not installed")
class IngestStoreImportTest(unittest.TestCase):
    """source_ingest saves the Docling export; corpus rebuilds from it without the PDF or Docling."""

    def test_import_from_ingest_store_matches_direct_build(self):
        from docling_core.types.doc import DoclingDocument
        from types import SimpleNamespace
        from source_ingest.pipeline import ingest, prepare
        from test_source_ingest import FakeZotero

        document = DoclingDocument.model_validate_json(DOCLING_JSON.read_bytes())
        converter = SimpleNamespace(convert=lambda path: SimpleNamespace(
            status=SimpleNamespace(value="success"), document=document))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pdf = root / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            zotero = FakeZotero(pdf)
            manifest = prepare(["SRC12345"], client=zotero)
            manifest["approved_local_only"] = True
            manifest["sources"][0].update(original_pdf_start=31, printed_page_start=7)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            ingest(manifest_path, root / "sources.sqlite", commit=True, client=zotero, converter=converter,
                   without_folios=True)

            with self.assertRaisesRegex(ValueError, "2 pages of this source have no reviewed printed folio"):
                builder.build_from_ingest(root / "corpus.sqlite", root / "sources.sqlite",
                                          zotero_library_id=42, zotero_item_key="SRC12345")
            imported = builder.build_from_ingest(root / "corpus.sqlite", root / "sources.sqlite",
                                                 zotero_library_id=42, zotero_item_key="SRC12345",
                                                 without_folios=True)
            again = builder.build_from_ingest(root / "corpus.sqlite", root / "sources.sqlite",
                                              zotero_library_id=42, zotero_item_key="SRC12345",
                                              without_folios=True)
            direct = builder.build(root / "direct.sqlite", pdf, docling_json=DOCLING_JSON, without_folios=True)
            db, other = connect(root / "corpus.sqlite"), connect(root / "direct.sqlite")
            try:
                self.assertEqual(db.execute("SELECT origin FROM extractions").fetchone()[0], "ingest_export")
                self.assertEqual(imported["extraction_id"],
                                 convert.extraction_for_conversion(imported["document_id"], importlib.metadata.version("docling"),
                                                                   dict(convert.OPTIONS)))
                self.assertEqual({stage["status"] for stage in again["stages"]}, {"skipped"})
                pages = [tuple(row) for row in db.execute(
                    "SELECT local_page, book_pdf_page, printed_page_label, label_source FROM pages ORDER BY local_page")]
                self.assertEqual(pages, [(1, 31, "7", "manifest_offset"), (2, 32, "8", "manifest_offset")])
                expectations(self, db, imported["extraction_id"])
                columns = "text, page_first, page_last, crosses_page, crosses_node, char_start, char_end"
                self.assertEqual(
                    [tuple(row) for row in db.execute(f"SELECT {columns} FROM sentences ORDER BY ordinal")],
                    [tuple(row) for row in other.execute(f"SELECT {columns} FROM sentences ORDER BY ordinal")])
                self.assertEqual(direct["store"]["sentences"], imported["store"]["sentences"])
            finally:
                db.close()
                other.close()


@unittest.skipUnless(CONVERT, "set PAIDEIA_DOCLING_CONVERT=1 with the pinned Docling installed")
class DoclingConversionTest(unittest.TestCase):
    def test_convert_synthetic_pdf_offline(self):
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            db_path = Path(folder) / "c.sqlite"
            result = builder.build(db_path, pdf, without_folios=True)
            self.assertTrue(result["stages"][1]["converted"])
            again = builder.build(db_path, pdf, without_folios=True)
            self.assertEqual({stage["status"] for stage in again["stages"]}, {"skipped"})
            db = connect(db_path)
            try:
                settings = json.loads(db.execute("SELECT settings_json FROM extractions").fetchone()[0])
                self.assertFalse(settings["enable_remote_services"])
                self.assertEqual(result["extraction_id"],
                                 convert.extraction_for_conversion(result["document_id"], convert.PINNED_DOCLING, settings))
                expectations(self, db, result["extraction_id"])
            finally:
                db.close()



@unittest.skipUnless(HAS_CORE, "docling-core is not installed")
class UpgradeTrialRunTest(unittest.TestCase):
    """End to end with both arms in this Python and a saved export instead of conversion."""

    def test_trial_writes_an_aggregate_report_and_a_private_sample_once(self):
        if importlib.util.find_spec("docling") is None:
            self.skipTest("docling is not installed")
        version = importlib.metadata.version("docling")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "synthetic.pdf").write_bytes(synthetic_book_pdf())
            (root / "sources.json").write_text(json.dumps({"schema": trial.SOURCES_SCHEMA, "sources": [
                {"label": "T1", "pdf": "synthetic.pdf", "docling_json": str(DOCLING_JSON),
                 "quotes": str(FIXTURES / "corpus_candidates_synthetic.json")}]}), encoding="utf-8")
            out = root / "out"
            report = trial.run(root / "sources.json", out, candidate_python=sys.executable,
                               candidate_version=version, skip_timing=True, log=lambda line: None)
            text = (out / "report.json").read_text(encoding="utf-8")
            self.assertNotIn("Retrieval practice", text)  # aggregate only
            source = report["sources"][0]
            self.assertEqual(source["sentence_agreement"]["only_in_a"], 0)
            self.assertEqual(source["page_agreement"]["matched"], source["page_agreement"]["same"])
            self.assertEqual(source["quotes"]["pinned"], source["quotes"]["candidate"])
            self.assertTrue((out / "candidate-constraints.txt").is_file())
            self.assertEqual(trial.tally(out / "private" / "manual-check.json")["sample"], 0)
            with self.assertRaises(FileExistsError):
                trial.run(root / "sources.json", out, candidate_python=sys.executable,
                          candidate_version=version, skip_timing=True, log=lambda line: None)


if __name__ == "__main__":
    unittest.main()
