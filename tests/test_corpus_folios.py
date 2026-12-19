"""The D-066 folio gate of corpus build, on the synthetic fixtures (no Docling, Zotero or private data)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfWriter

from corpus import build as builder
from corpus import trial
from corpus.cli import parser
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

    def test_build_refuses_a_pdf_without_a_reviewed_plan(self):
        with self.assertRaisesRegex(ValueError, "No reviewed printed folio plan for this PDF"):
            self.build()
        db = connect(self.root / "corpus.sqlite")
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], 0)
        finally:
            db.close()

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


if __name__ == "__main__":
    unittest.main()
