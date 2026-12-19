"""The D-066 folio gate of corpus build, on the synthetic fixtures (no Docling, Zotero or private data)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfWriter

from corpus import build as builder
from corpus import trial
from corpus.cli import main, parser
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf
from source_ingest.folio_plan import propose
from test_corpus import DOCLING_JSON, FakeDocument, fake_loader


def reviewed_plan(pdf: Path, out: Path, labels) -> Path:
    plan = propose(pdf)
    for row, label in zip(plan["pages"], labels, strict=True):
        row.update(status="unprinted" if label is None else "verified", printed_page_label=label)
    out.write_text(json.dumps(plan), encoding="utf-8")
    return out


class CorpusFolioGateTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pdf = self.root / "synthetic.pdf"
        self.pdf.write_bytes(synthetic_book_pdf())
        self.document = FakeDocument(json.loads(DOCLING_JSON.read_text(encoding="utf-8")))

    def build(self, **options):
        return builder.build(self.root / "corpus.sqlite", self.pdf, docling_json=DOCLING_JSON,
                             load_document=fake_loader(self.document), **options)

    def test_build_makes_and_uses_a_settled_plan(self):
        result = self.build()
        made = Path(result["folio_plan_made"])
        self.assertEqual(made.parent, (self.root / "folios").resolve())
        self.assertFalse(json.loads(made.read_text(encoding="utf-8"))["auto_review"]["pending_pages"])
        db = connect(self.root / "corpus.sqlite")
        try:
            self.assertEqual(db.execute("""SELECT COUNT(*) FROM pages WHERE document_id=?
                                           AND folio_review_id IS NULL""", (result["document_id"],)).fetchone()[0], 0)
        finally:
            db.close()
        self.assertEqual(self.build()["folio_plan_made"], str(made))

    def test_pending_pages_stop_the_build_until_reviewed(self):
        folder = self.root / "folios"
        path, pending = builder.folio_plan.auto_plan(self.pdf, "SYNTH001", folder)
        self.assertEqual(pending, [])
        plan = json.loads(path.read_text(encoding="utf-8"))
        label = plan["pages"][1]["printed_page_label"]
        plan["pages"][1].update(status="pending", printed_page_label=None, suggested_label=label)
        path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Printed folios need review before ingest. SYNTH001: PDF pages 2 in"):
            self.build(zotero_item_key="SYNTH001")
        db = connect(self.root / "corpus.sqlite")
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], 0)
        finally:
            db.close()
        plan["pages"][1].update(status="verified", printed_page_label=label)
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.assertEqual(self.build(zotero_item_key="SYNTH001")["folio_plan_made"], str(path))

    def test_a_plan_file_for_another_pdf_is_not_reused(self):
        folder = self.root / "folios"
        folder.mkdir()
        (folder / "SYNTH001.folios.json").write_text(json.dumps({"document_sha256": "0" * 64}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "folio plan for a different PDF"):
            self.build(zotero_item_key="SYNTH001")

    def test_page_ranges(self):
        self.assertEqual(builder.folio_plan.page_ranges([1, 2, 3, 7, 9, 10]), "1-3, 7, 9-10")

    def test_a_pending_plan_is_refused(self):
        plan = propose(self.pdf)
        path = self.root / "pending.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "needs a verified printed label"):
            self.build(folio_plans=[path])

    def test_reviewed_plan_without_a_manifest_stores_the_folios(self):
        plan = reviewed_plan(self.pdf, self.root / "folios.json", ["7", "8"])
        result = self.build(folio_plans=[plan])
        db = connect(self.root / "corpus.sqlite")
        try:
            rows = db.execute("""SELECT local_page, reviewed_folio, folio_review_id IS NOT NULL FROM pages
                                 WHERE document_id=? ORDER BY local_page""", (result["document_id"],)).fetchall()
            self.assertEqual([tuple(row) for row in rows], [(1, "7", 1), (2, "8", 1)])
        finally:
            db.close()

    def test_a_plan_for_another_pdf_is_refused(self):
        other = self.root / "other.pdf"
        writer = PdfWriter(clone_from=self.pdf)
        writer.add_metadata({"/Title": "Another document"})
        writer.write(other)
        plan = reviewed_plan(other, self.root / "other.json", ["1", "2"])
        with self.assertRaises(ValueError):
            self.build(folio_plans=[plan])

    def test_without_folios_builds_on_purpose(self):
        result = self.build(without_folios=True)
        self.assertTrue(result["document_id"])


class CorpusFolioOptionsTest(unittest.TestCase):
    def test_cli_keeps_made_plans_in_the_data_directory(self):
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "ignored data directory"):
                main(["build", "--db", str(Path(folder) / "c.sqlite"), "--pdf", "x.pdf"])

    def test_cli_flags(self):
        args = parser().parse_args(["build", "--db", "c.sqlite", "--pdf", "x.pdf", "--without-folios"])
        self.assertTrue(args.without_folios)
        args = parser().parse_args(["import-ingest", "--db", "c.sqlite", "--source-db", "s.sqlite",
                                    "--zotero-library-id", "1", "--zotero-item-key", "KEY", "--without-folios"])
        self.assertTrue(args.without_folios)
        self.assertFalse(parser().parse_args(["build", "--db", "c.sqlite", "--pdf", "x.pdf"]).without_folios)

    def test_upgrade_trial_builds_skip_the_gate_only_without_plans(self):
        without = trial.build_arguments({"pdf": "x.pdf"}, Path("db.sqlite"), None)
        self.assertIn("--without-folios", without)
        planned = trial.build_arguments({"pdf": "x.pdf", "folio_plans": ["p.json"]}, Path("db.sqlite"), None)
        self.assertNotIn("--without-folios", planned)


class ChooseDocumentTest(unittest.TestCase):
    """An item with an original PDF and its labelled copy in the ingest store (D-066)."""

    def store(self, copy_text="Page one", copy_folio="7"):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE documents (document_id TEXT, format TEXT, byte_size INTEGER, first_seen TEXT);
            CREATE TABLE source_documents (source_id TEXT, document_id TEXT, zotero_attachment_key TEXT);
            CREATE TABLE extractions (extraction_id TEXT, document_id TEXT);
            CREATE TABLE source_pages (source_id TEXT, document_id TEXT, local_page INTEGER, pdf_text TEXT,
                                       reviewed_folio TEXT, folio_review_id TEXT);""")
        for doc, attachment, seen, text, folio in (("ORIG", "OLDPDF22", "2026-12-13", "Page one", "7"),
                                                   ("COPY", "NEWPDF22", "2026-12-19", copy_text, copy_folio)):
            db.execute("INSERT INTO documents VALUES (?,?,?,?)", (doc, "application/pdf", 10, seen))
            db.execute("INSERT INTO source_documents VALUES (?,?,?)", ("SRC", doc, attachment))
            db.execute("INSERT INTO extractions VALUES (?,?)", (f"EX-{doc}", doc))
            db.execute("INSERT INTO source_pages VALUES (?,?,?,?,?,?)", ("SRC", doc, 1, text, folio, "rev"))
        return db

    def test_same_pages_relabelled_take_the_newest_document(self):
        self.assertEqual(builder.choose_document(self.store(), "SRC"),
                         ("COPY", "application/pdf", 10, "newest_of_identical"))

    def test_different_pages_need_an_attachment_key(self):
        for db in (self.store(copy_text="Other text"), self.store(copy_folio="8")):
            with self.assertRaisesRegex(ValueError, "pages differ .*OLDPDF22 .*NEWPDF22.*--attachment-key"):
                builder.choose_document(db, "SRC")
            self.assertEqual(builder.choose_document(db, "SRC", attachment_key="OLDPDF22")[0], "ORIG")

    def test_extraction_or_attachment_key_picks_one(self):
        db = self.store()
        self.assertEqual(builder.choose_document(db, "SRC", extraction_id="EX-ORIG")[::3], ("ORIG", "extraction"))
        self.assertEqual(builder.choose_document(db, "SRC", attachment_key="NEWPDF22")[::3],
                         ("COPY", "attachment_key"))
        for options in ({"attachment_key": "MISSING2"}, {"extraction_id": "EX-NONE"}):
            with self.assertRaises(ValueError):
                builder.choose_document(db, "SRC", **options)
        with self.assertRaisesRegex(ValueError, "Expected exactly one"):
            builder.choose_document(db, "NO-SUCH-SOURCE")


if __name__ == "__main__":
    unittest.main()
