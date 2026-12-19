"""Offline checks for reviewed Zotero paper additions."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader, PdfWriter

from source_ingest.paper_import import apply, plan


class FakeZotero:
    server_id = "fixture-server"

    def __init__(self):
        self.items = {}
        self.writes = 0

    def connect(self):
        pass

    def request(self, path):
        query = parse_qs(urlsplit(path).query).get("q", [""])[0].casefold()
        return 200, [item for item in self.items.values()
                     if query in json.dumps(item["data"]).casefold()], {}

    def item(self, key):
        return self.items.get(key)

    def children(self, key):
        return [item for item in self.items.values() if item["data"].get("parentItem") == key]

    def authorize(self, app_name):
        self.app_name = app_name

    def create(self, records):
        for record in records:
            self.writes += 1
            self.items[record["key"]] = {"key": record["key"], "data": record.copy()}

    def upload(self, key, path):
        if self.items[key]["data"].get("md5") != hashlib.md5(path.read_bytes()).hexdigest():
            self.writes += 1
            self.items[key]["data"]["md5"] = hashlib.md5(path.read_bytes()).hexdigest()


class PaperImportTests(unittest.TestCase):
    def test_review_gate_readback_and_idempotency(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "paper.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            with pdf.open("wb") as stream:
                writer.write(stream)
            metadata = {"title": "A synthetic paper", "publicationTitle": "Fixture Journal",
                        "date": "2026", "DOI": "10.1234/fixture", "pages": "1-1",
                        "creators": [{"firstName": "Ada", "lastName": "Scholar"}]}
            fake = FakeZotero()
            with self.assertRaisesRegex(ValueError, "folio plan path"):
                plan(pdf, metadata, fake)
            folios = root / "manifest.folios.json"
            manifest = plan(pdf, metadata, fake, folio_out=folios)
            self.assertEqual(manifest["folio_pending_pages"], [1])
            path = root / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(fake.writes, 0)
            dry = apply(path, zotero=fake)
            self.assertFalse(dry["existing_item"])
            self.assertTrue(dry["folios"].startswith("pending: PDF page 1 needs"))
            manifest["approved"] = True
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "PDF page 1 needs"):
                apply(path, commit=True, zotero=fake)
            self.assertEqual(fake.writes, 0)
            reviewed = json.loads(folios.read_text(encoding="utf-8"))
            reviewed["pages"][0].update(status="unprinted", printed_page_label=None)
            folios.write_text(json.dumps(reviewed), encoding="utf-8")
            manifest["approved"] = False
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(apply(path, zotero=fake)["folios"], "will_label_copy")
            with self.assertRaisesRegex(ValueError, "approved"):
                apply(path, commit=True, zotero=fake)
            self.assertFalse((root / "labelled").exists())
            manifest["approved"] = True
            path.write_text(json.dumps(manifest), encoding="utf-8")
            result = apply(path, commit=True, zotero=fake)
            self.assertTrue(result["verified"])
            self.assertEqual(result["upload_pdf"], str(root / "labelled" / "paper.pdf"))
            self.assertEqual(PdfReader(result["upload_pdf"]).page_labels, [""])
            self.assertEqual(fake.writes, 3)
            apply(path, commit=True, zotero=fake)
            self.assertEqual(fake.writes, 3)
            tampered = json.loads(path.read_text(encoding="utf-8"))
            tampered["record"]["title"] = "Changed citation"
            path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "citation changed"):
                apply(path, zotero=fake)
            path.write_text(json.dumps(manifest), encoding="utf-8")
            pdf.write_bytes(pdf.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                apply(path, zotero=fake)


if __name__ == "__main__":
    unittest.main()
