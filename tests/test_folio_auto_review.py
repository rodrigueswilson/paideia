"""Automatic printed-folio review, labelled copies and the import gates, on synthetic PDFs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfReader

from book_chapters.pipeline import digest
from source_ingest.attach_pdf import attach
from source_ingest.folio_plan import (auto_review, labelled_source, labelled_target, load_plan, propose,
                                      roman, roman_value)
from test_paper_import import FakeZotero


def text(x, y, value):
    escaped = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 11 Tf {x} {y} Td ({escaped}) Tj ET"


def make_pdf(path, pages):
    """Each page: (body text or None, bottom-margin token or None)."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for body, folio in pages:
        parts = ([text(72, 700, body)] if body else []) + ([text(300, 30, folio)] if folio else [])
        stream = "\n".join(parts).encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        content = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>".encode())
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    out.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets))
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    Path(path).write_bytes(bytes(out))
    return Path(path)


def reviewed(pdf, folder):
    plan = auto_review(propose(pdf), pdf)
    Path(folder).mkdir(exist_ok=True)
    path = Path(folder) / "folios.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return plan, path


class AutoReviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_roman_numerals_round_trip_and_reject_non_canonical_forms(self):
        self.assertEqual([roman(n) for n in (1, 4, 9, 14, 40, 1999)], ["i", "iv", "ix", "xiv", "xl", "mcmxcix"])
        self.assertEqual([roman_value(t) for t in ("xiv", "XIV", "iiii", "ic", "vx", "")],
                         [14, 14, None, None, None, None])

    def test_thesis_front_matter_body_sequence_and_flagged_pages(self):
        pages = [("Title page", None), ("Abstract", "ii"), ("Contents", "iii"), ("Dedication", None)]
        pages += [("Chapter text", str(n)) for n in range(1, 4)]
        pages += [("Full-page figure", None), (None, None), ("Chapter text", "99")]
        pages += [("Chapter text", str(n)) for n in range(7, 10)]
        pages += [("Back cover", None)]
        pdf = make_pdf(self.root / "thesis.pdf", pages)
        plan, path = reviewed(pdf, self.root)
        rows = plan["pages"]
        review = plan["auto_review"]
        self.assertEqual((review["arabic_offset"], review["arabic_span"], review["roman_span"]), (-4, [5, 13], [2, 3]))
        self.assertEqual([r["printed_page_label"] for r in rows],
                         [None, "ii", "iii", None, "1", "2", "3", "4", "5", None, "7", "8", "9", None])
        self.assertEqual(rows[13]["suggested_label"], "10")
        self.assertEqual(rows[0]["suggested_label"], "i")
        self.assertEqual([r["method"] for r in rows][7:10], ["sequence", "sequence", "needs_review"])
        self.assertEqual(rows[9]["suggested_label"], "6")
        self.assertEqual(review["pending_pages"], [1, 10, 14])
        self.assertEqual(review["unprinted_pages"], [4])
        self.assertFalse(review["accepted"])
        with self.assertRaisesRegex(ValueError, "PDF page 1 needs"):
            load_plan(path)
        rows[0].update(status="unprinted")
        rows[13].update(status="unprinted")
        rows[9].update(status="verified", printed_page_label="6")
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.assertEqual(load_plan(path).labels[9], "6")

    def test_without_a_readable_folio_span_no_page_is_called_unprinted(self):
        pdf = make_pdf(self.root / "odd.pdf", [("Text", "12"), (None, None), ("Text", None)])
        plan, _ = reviewed(pdf, self.root)
        self.assertIsNone(plan["auto_review"]["arabic_offset"])
        self.assertEqual([r["status"] for r in plan["pages"]], ["pending"] * 3)

    def test_opening_page_without_folio_takes_a_matching_embedded_label_only(self):
        from pypdf import PdfWriter
        pages = [("Article opening", None)] + [("Text", str(n)) for n in range(170, 173)]
        pdf = make_pdf(self.root / "plain.pdf", pages)
        plan, _ = reviewed(pdf, self.root)
        self.assertEqual((plan["pages"][0]["status"], plan["pages"][0]["suggested_label"]), ("pending", "169"))
        writer = PdfWriter(clone_from=pdf)
        writer.set_page_label(0, 3, style="/D", start=169)
        embedded = self.root / "embedded.pdf"
        writer.write(embedded)
        plan, _ = reviewed(embedded, self.root / "embedded")
        self.assertEqual([(r["method"], r["printed_page_label"]) for r in plan["pages"]][:2],
                         [("embedded_label", "169"), ("margin", "170")])
        self.assertTrue(plan["auto_review"]["accepted"])

    def test_auto_review_refuses_a_plan_for_another_pdf(self):
        first = make_pdf(self.root / "a.pdf", [("Text", "1"), ("Text", "2")])
        second = make_pdf(self.root / "b.pdf", [("Other", "1"), ("Other", "2")])
        with self.assertRaisesRegex(ValueError, "does not match"):
            auto_review(propose(first), second)

    def test_labelled_copy_carries_folios_and_its_own_plan_and_is_reused(self):
        pdf = make_pdf(self.root / "article.pdf", [("Text", str(n)) for n in range(169, 173)])
        plan, path = reviewed(pdf, self.root)
        self.assertTrue(plan["auto_review"]["accepted"])
        target = labelled_target(pdf, self.root)
        self.assertEqual(labelled_source(pdf, path, target, make=False), (None, None))
        self.assertFalse(target.exists())
        copy, copy_plan = labelled_source(pdf, path, target)
        self.assertEqual((copy, copy.name), (target, "article.pdf"))
        self.assertEqual(PdfReader(copy).page_labels, ["169", "170", "171", "172"])
        derived = load_plan(copy_plan)
        self.assertEqual((derived.document, derived.labels), (digest(copy), ("169", "170", "171", "172")))
        made = copy.stat().st_mtime_ns
        self.assertEqual(labelled_source(pdf, path, target), (copy, copy_plan))
        self.assertEqual(copy.stat().st_mtime_ns, made)
        self.assertEqual(labelled_source(copy, copy_plan, self.root / "again" / "article.pdf"), (copy, copy_plan))
        plan["pages"][0]["printed_page_label"] = "1"
        path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "different folio plan"):
            labelled_source(pdf, path, target)


class AttachWithFoliosTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.client = FakeZotero()
        self.client.items["PARENT22"] = {"key": "PARENT22", "data": {"itemType": "thesis", "title": "Thesis"}}
        self.pdf = make_pdf(self.root / "thesis.pdf", [("Text", str(n)) for n in (10, 11, 12)])
        _, self.plan = reviewed(self.pdf, self.root)

    def test_unreviewed_pdf_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Review printed page labels first"):
            attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client)
        self.assertEqual(self.client.writes, 0)

    def test_labelled_copy_is_uploaded_once_and_trashed_pdfs_are_ignored(self):
        self.client.items["OLDPDF22"] = {"key": "OLDPDF22", "data": {
            "itemType": "attachment", "parentItem": "PARENT22", "contentType": "application/pdf",
            "md5": "0" * 32, "deleted": 1}}
        dry = attach("PARENT22", self.pdf, "Full text", zotero=self.client, folio_plan=self.plan)
        self.assertEqual((dry["status"], dry["folios"], dry["existing_pdfs"]), ("will_attach", "will_label_copy", 0))
        self.assertFalse(labelled_target(self.pdf, self.root).exists())
        result = attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client, folio_plan=self.plan)
        copy = labelled_target(self.pdf, self.root)
        self.assertEqual((result["status"], result["folios"], result["upload_pdf"]),
                         ("attached_verified", "reviewed_labelled_copy", str(copy)))
        self.assertEqual(self.client.items[result["attachment_key"]]["data"]["md5"], digest(copy, "md5"))
        self.assertEqual(PdfReader(copy).page_labels, ["10", "11", "12"])
        writes = self.client.writes
        again = attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client, folio_plan=self.plan)
        self.assertEqual((again["status"], again["attachment_key"]), ("already_attached", result["attachment_key"]))
        self.assertEqual(self.client.writes, writes)

    def test_dry_run_does_not_mistake_the_unlabelled_original_for_the_upload(self):
        self.client.items["ORIGPDF2"] = {"key": "ORIGPDF2", "data": {
            "itemType": "attachment", "parentItem": "PARENT22", "contentType": "application/pdf",
            "md5": digest(self.pdf, "md5")}}
        dry = attach("PARENT22", self.pdf, "Full text", zotero=self.client, folio_plan=self.plan)
        self.assertEqual((dry["status"], dry["existing_pdfs"]), ("will_attach", 1))
        result = attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client, folio_plan=self.plan)
        self.assertNotEqual(result["attachment_key"], "ORIGPDF2")
        self.assertEqual(result["status"], "attached_verified")


if __name__ == "__main__":
    unittest.main()
