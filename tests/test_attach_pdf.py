"""Offline checks for attaching a reviewed PDF to an existing Zotero item."""

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter

from source_ingest.attach_pdf import attach
from tests.test_paper_import import FakeZotero


def make_pdf(folder, pages=2, owner_password=None):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    if owner_password:
        writer.encrypt(user_password="", owner_password=owner_password, algorithm="RC4-128")
    path = Path(folder) / ("locked.pdf" if owner_password else "paper.pdf")
    with path.open("wb") as stream:
        writer.write(stream)
    return path


class AttachPdfTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeZotero()
        self.client.items["PARENT22"] = {"key": "PARENT22", "data": {"itemType": "bookSection", "title": "Chapter"}}
        self.pdf = make_pdf(tempfile.mkdtemp())

    def test_dry_run_writes_nothing_then_commit_attaches_and_is_idempotent(self):
        self.assertEqual(attach("PARENT22", self.pdf, "Full text", zotero=self.client, without_folios=True)["status"], "will_attach")
        self.assertEqual(self.client.writes, 0)
        result = attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client, without_folios=True)
        self.assertEqual(result["status"], "attached_verified")
        self.assertEqual(self.client.items[result["attachment_key"]]["data"]["parentItem"], "PARENT22")
        writes = self.client.writes
        again = attach("PARENT22", self.pdf, "Full text", commit=True, zotero=self.client, without_folios=True)
        self.assertEqual((again["status"], again["attachment_key"]), ("already_attached", result["attachment_key"]))
        self.assertEqual(self.client.writes, writes)

    def test_rejects_missing_parent_attachment_parent_and_blank_title(self):
        self.client.items["ATTACH22"] = {"key": "ATTACH22", "data": {"itemType": "attachment"}}
        for key, title in (("MISSING2", "x"), ("ATTACH22", "x"), ("PARENT22", " ")):
            with self.assertRaises(ValueError):
                attach(key, self.pdf, title, commit=True, zotero=self.client, without_folios=True)
        self.assertEqual(self.client.writes, 0)

    def test_encrypted_pdf_needs_owner_approval_and_is_uploaded_unchanged(self):
        locked = make_pdf(tempfile.mkdtemp(), pages=3, owner_password="owner")
        with self.assertRaises(ValueError):
            attach("PARENT22", locked, "Full text", commit=True, zotero=self.client)
        self.assertEqual(self.client.writes, 0)
        result = attach("PARENT22", locked, "Full text", commit=True, zotero=self.client,
                        owner_approved_encrypted=True)
        self.assertEqual((result["status"], result["encrypted"], result["pdf_pages"]),
                         ("attached_verified", True, 3))


if __name__ == "__main__":
    unittest.main()
