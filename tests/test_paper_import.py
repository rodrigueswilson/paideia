"""Offline checks for reviewed Zotero paper additions."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfWriter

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
            manifest = plan(pdf, metadata, fake)
            path = root / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(fake.writes, 0)
            self.assertFalse(apply(path, zotero=fake)["existing_item"])
            with self.assertRaisesRegex(ValueError, "approved"):
                apply(path, commit=True, zotero=fake)
            manifest["approved"] = True
            path.write_text(json.dumps(manifest), encoding="utf-8")
            result = apply(path, commit=True, zotero=fake)
            self.assertTrue(result["verified"])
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
