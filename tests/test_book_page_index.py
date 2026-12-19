"""Test page boundaries and page labels with local synthetic PDF splits."""

from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle

from book_chapters.pipeline import digest
from paideia_pilot.sample import sample_pdf
from source_ingest.folio_plan import load_plan, load_plans, propose, render_copy
from source_ingest.page_map import backfill, book_window, passage_group, stored_coordinates
from source_ingest.pipeline import IngestStore, ingest
from source_ingest.page_text import repair_line_wraps
from test_source_ingest import FakeConverter, FakeZotero


class BookPageIndexTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        parent = self.root / "parent.pdf"
        content = PdfReader(BytesIO(sample_pdf())).pages[0]
        writer = PdfWriter()
        writer.add_page(content)
        writer.add_blank_page(width=612, height=792)
        writer.add_page(content)
        writer.set_page_label(0, 0, style=PageLabelStyle.LOWERCASE_ROMAN, start=3)
        writer.set_page_label(1, 1, style=PageLabelStyle.DECIMAL, start=338)
        writer.set_page_label(2, 2, style=PageLabelStyle.DECIMAL, prefix="A-", start=7)
        writer.write(parent)
        self.reader = PdfReader(parent)
        self.db = self.root / "sources.sqlite"
        self.book = self.root / "book.json"
        self.parent_digest = digest(parent)
        self.chapters = []
        for index, (start, end, labels) in enumerate(((1, 2, "iii-338"), (3, 3, "A-7-A-7")), 1):
            self.chapters.append(self.make_chapter(index, start, end, labels))
        self.book.write_text(json.dumps({
            "schema_version": 1, "approved": True, "source_pdf": str(parent), "source_pages": 3,
            "source_sha256": self.parent_digest, "zotero_book_key": "BOOK",
            "chapters": [record[0] for record in self.chapters],
        }), encoding="utf-8")

    def make_chapter(self, index, start, end, labels):
        chapter = self.root / f"chapter{index}.pdf"
        split = PdfWriter()
        for page in range(start - 1, end):
            split.add_page(self.reader.pages[page])
        split.write(chapter)
        zotero = FakeZotero(chapter)
        zotero.top["data"].update(title=f"Section {index}", pages=labels)
        item, pdf = f"SECTION{index}", f"PDF{index}"
        zotero.item = lambda key: {item: zotero.top, pdf: zotero.child}.get(key)
        zotero.child["data"]["parentItem"] = item
        intake = self.root / f"intake{index}.json"
        intake.write_text(json.dumps({"schema_version": 1, "approved_local_only": True,
            "zotero_server_id": zotero.server_id, "sources": [{
                "zotero_library_id": 42, "zotero_item_key": item, "zotero_attachment_key": pdf,
                "item_type": "bookSection", "title": f"Section {index}", "date": "", "doi": "",
                "book_title": "Synthetic Book", "pages": labels, "citation_status": "needs_review",
                "source_pdf": str(chapter), "source_sha256": digest(chapter), "source_bytes": chapter.stat().st_size,
                "original_book_item_key": "BOOK", "original_pdf_start": start, "printed_page_start": None,
            }]}), encoding="utf-8")
        plan = {"include": True, "title": f"Section {index}", "printed_pages": labels,
                "authors": [{"firstName": "Ada", "lastName": "Scholar"}], "start_page": start, "end_page": end,
                "resolved_item_key": item, "attachment_key": pdf}
        return plan, intake, zotero

    def test_ingest_backfill_and_database_only_window(self):
        converter = FakeConverter()
        first, second = self.chapters
        with patch("source_ingest.pipeline.importlib.metadata.version", return_value="2.154.0"):
            ingest(first[1], self.db, commit=True, client=first[2], converter=converter, without_folios=True)
            ingest(second[1], self.db, commit=True, client=second[2], converter=converter,
                   book_manifest=self.book, without_folios=True)
        intakes = [first[1], second[1]]
        self.assertFalse(backfill(self.db, self.book, intakes)["committed"])
        self.assertEqual(backfill(self.db, self.book, intakes, commit=True)["parent_labels"], 3)
        self.assertEqual(backfill(self.db, self.book, intakes, commit=True)["pages"], 3)
        self.assertEqual(converter.calls, 2)
        with patch("source_ingest.page_map.check_pdf", side_effect=AssertionError("read from SQLite")):
            rows = book_window(self.db, 42, "BOOK", self.parent_digest, 1, 3)
            self.assertEqual([(row["book_pdf_page"], row["printed_page_label"], row["chapter_pdf_page"])
                              for row in rows], [(1, "iii", 1), (2, "338", 2), (3, "A-7", 1)])
            self.assertEqual(rows[1]["pdf_text"], "")
            self.assertTrue(rows[0]["pdf_text"])
            group, = passage_group(rows, "Synthetic topic", self.parent_digest)
            self.assertEqual({s["book_pdf_page"] for s in group["segments"]}, {1, 3})
            self.assertEqual([p["book_pdf_page"] for p in group["pages"]], [1, 2, 3])
        with closing(IngestStore(self.db).connect()) as conn:
            lookup = stored_coordinates(conn, 42, rows[0]["item"], rows[0]["document"])
            self.assertEqual(lookup[1]["printed_page"], "iii")
            self.assertEqual(lookup[2]["printed_page"], 338)
        with self.assertRaisesRegex(ValueError, "incomplete or ambiguous"):
            book_window(self.db, 42, "BOOK", self.parent_digest, 1, 4)

    def test_reviewed_folios_override_metadata_at_intake_and_in_review_copy(self):
        parent = self.root / "parent.pdf"
        plan_path = self.root / "folios.json"
        plan = propose(parent)
        self.assertTrue(all(row["status"] == "pending" for row in plan["pages"]))
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "needs a verified"):
            load_plan(plan_path)
        for row, label in zip(plan["pages"], ("iv", None, "A-9"), strict=True):
            row["status"] = "unprinted" if label is None else "verified"
            row["printed_page_label"] = label
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        converter = FakeConverter()
        for _, intake, zotero in self.chapters:
            with patch("source_ingest.pipeline.importlib.metadata.version", return_value="2.154.0"):
                ingest(intake, self.db, commit=True, client=zotero, converter=converter,
                       book_manifest=self.book, folio_plans=[plan_path])
        rows = book_window(self.db, 42, "BOOK", self.parent_digest, 1, 3)
        self.assertEqual([p["printed_page_label"] for p in rows], ["iv", None, "A-9"])
        self.assertTrue(all(p["label_source"] == "reviewed_folio" for p in rows))
        with closing(IngestStore(self.db).connect()) as db:
            old = db.execute("SELECT printed_page_label FROM source_pages ORDER BY book_pdf_page").fetchall()
            self.assertEqual(old, [("iii",), ("338",), ("A-7",)])
        backfill(self.db, self.book, [chapter[1] for chapter in self.chapters], commit=True)
        self.assertEqual(book_window(self.db, 42, "BOOK", self.parent_digest, 1, 3), rows)
        backfill(self.db, self.book, [chapter[1] for chapter in self.chapters],
                 commit=True, plans=load_plans([plan_path]))
        out = self.root / "labeled.pdf"
        render_copy(parent, load_plan(plan_path), out)
        self.assertEqual(PdfReader(out).page_labels, ["iv", "", "A-9"])
        self.assertEqual(digest(parent), self.parent_digest)
        with self.assertRaises(FileExistsError):
            render_copy(parent, load_plan(plan_path), out)
        with self.assertRaisesRegex(ValueError, "source PDF hash"):
            render_copy(out, load_plan(plan_path), self.root / "unexpected.pdf")

    def test_review_windows_repair_wraps_before_flattening_and_keep_page_breaks(self):
        original = "This result was contin-\r\n gently observed. They were six-\nmonth-old."
        rows = [
            {"book_pdf_page": 55, "chapter_pdf_page": 2, "printed_page_label": "38",
             "label_source": "reviewed_folio", "pdf_text": original + " The in-"},
            {"book_pdf_page": 56, "chapter_pdf_page": 3, "printed_page_label": "39",
             "label_source": "reviewed_folio", "pdf_text": "fant responded to Korean-\nspeaking adults."},
        ]
        group, = passage_group(rows, "Topic", "a" * 64)
        first, second = group["segments"]
        self.assertIn("contingently observed", first["excerpt"])
        self.assertIn("six-month-old", first["excerpt"])
        self.assertTrue(first["excerpt"].endswith("The in-"))
        self.assertTrue(second["excerpt"].startswith("fant responded to Korean-speaking"))
        self.assertEqual([first["printed_page"], second["printed_page"]], [38, 39])
        self.assertIn(original, rows[0]["pdf_text"])

    def test_repair_keeps_lexical_hyphens_ranges_and_paragraph_breaks(self):
        text = ("A decision-maker, then a decision-\nmaker. Goldman-\nFristoe. "
                "Over 20-\n24 days. An ob\u00ad\nservation. An in-\nter-\nruption. "
                "A para-\n\ngraph. Also evidence\u2011\nbased.")
        repaired = repair_line_wraps(text)
        for expected in ("decision-maker, then a decision-maker", "Goldman-Fristoe",
                         "20-24", "observation", "interruption", "para-\n\ngraph",
                         "evidence\u2011based"):
            self.assertIn(expected, repaired)
