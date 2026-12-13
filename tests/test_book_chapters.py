"""Synthetic, offline coverage for the chapter-to-Zotero workflow."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter

from pypdf import PdfReader

from book_chapters.pipeline import apply, make_manifest, read_manifest, selected_chapters, split_chapter


class FakeZotero:
    def __init__(self):
        self.server_id = "fixture-server"
        self.items = {
            "BOOK1234": {"key": "BOOK1234", "version": 1, "library": {"id": 123},
                         "data": {"itemType": "book", "title": "Synthetic Teaching Book", "date": "2026",
                                  "publisher": "Fixture Press", "collections": ["COLL1234"], "relations": {}}}
        }
        self.write_count = 0

    def connect(self):
        pass

    def authorize(self):
        pass

    def item(self, key):
        return self.items.get(key)

    def book_sections(self):
        return [item for item in self.items.values() if item["data"]["itemType"] == "bookSection"]

    def children(self, key):
        return [item for item in self.items.values() if item["data"].get("parentItem") == key]

    def create(self, records):
        for record in records:
            self.write_count += 1
            self.items[record["key"]] = {"key": record["key"], "version": self.write_count + 1,
                                          "library": {"id": 123}, "data": dict(record)}

    def upload(self, key, path):
        self.write_count += 1
        self.items[key]["data"]["md5"] = hashlib.md5(path.read_bytes()).hexdigest()

    def patch(self, key, version, changes):
        self.write_count += 1
        self.items[key]["data"].update(changes)


class BookChapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root / "book.pdf"
        writer = PdfWriter()
        for _ in range(6):
            writer.add_blank_page(width=612, height=792)
        writer.add_outline_item(title="Preface", page_number=0)
        first = writer.add_outline_item(title="Chapter 1: First", page_number=1)
        writer.add_outline_item(title="1.1 Internal heading", page_number=2, parent=first)
        writer.add_outline_item(title="Chapter 2: Second", page_number=3)
        writer.add_outline_item(title="References", page_number=5)
        writer.set_page_label(0, 0, style="/r")
        writer.set_page_label(1, 5, style="/D", start=1)
        with self.pdf.open("wb") as stream:
            writer.write(stream)
        self.manifest_path = self.root / "manifest.json"

    def reviewed_manifest(self):
        manifest = make_manifest(self.pdf, "BOOK1234")
        self.assertEqual(len(manifest["chapters"]), 5)
        self.assertEqual([c["include"] for c in manifest["chapters"]], [False, True, False, True, False])
        self.assertEqual([(c["start_page"], c["end_page"]) for c in manifest["chapters"]],
                         [(1, 1), (2, 3), (3, 3), (4, 5), (6, 6)])
        for chapter in manifest["chapters"]:
            if chapter["include"]:
                chapter["authors"] = [{"firstName": "Ada", "lastName": "Scholar"}]
        manifest["editors"] = [{"firstName": "Ed", "lastName": "Editor"}]
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def test_plan_review_and_reapply_without_duplicates(self):
        manifest = self.reviewed_manifest()
        fake = FakeZotero()
        preview = apply(self.manifest_path, zotero=fake)
        self.assertEqual(preview, {"selected": 2, "existing_sections": 0, "new_sections": 2,
                                   "book_pdf": "will_attach"})
        self.assertEqual(fake.write_count, 0)
        with self.assertRaisesRegex(ValueError, "approved"):
            apply(self.manifest_path, commit=True, zotero=fake)
        manifest["approved"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        first = apply(self.manifest_path, commit=True, zotero=fake)
        self.assertEqual(first["verified"], 2)
        self.assertEqual(first["book_pdf"], "attached")
        self.assertEqual(len(fake.book_sections()), 2)
        self.assertEqual(len([x for x in fake.items.values() if x["data"]["itemType"] == "attachment"]), 3)
        whole = fake.children("BOOK1234")
        self.assertEqual(len(whole), 1)
        self.assertEqual(whole[0]["data"]["md5"], hashlib.md5(self.pdf.read_bytes()).hexdigest())
        self.assertEqual(whole[0]["data"]["title"], "Full book PDF (printed page labels)")
        writes = fake.write_count
        second = apply(self.manifest_path, commit=True, zotero=fake)
        self.assertEqual(second["existing_sections"], 2)
        self.assertEqual(second["book_pdf"], "present")
        self.assertEqual(fake.write_count, writes)

    def test_split_keeps_reviewed_page_labels(self):
        writer = PdfWriter(clone_from=PdfReader(self.pdf))
        for index, label in enumerate(["", "i", "7", "8", "9", "10"]):
            writer.set_page_label(index, index, prefix=label)
        labelled = self.root / "labelled.pdf"
        with labelled.open("wb") as stream:
            writer.write(stream)
        out = self.root / "chapter.pdf"
        split_chapter(PdfReader(labelled), {"title": "Second", "start_page": 3, "end_page": 5}, out)
        self.assertEqual(PdfReader(out).page_labels, ["7", "8", "9"])
        plain = self.root / "plain.pdf"
        split_chapter(PdfReader(self.pdf), {"title": "Second", "start_page": 3, "end_page": 5}, plain)
        self.assertEqual(len(PdfReader(plain).pages), 3)

    def test_changed_source_and_overlap_are_rejected(self):
        manifest = self.reviewed_manifest()
        manifest["chapters"][3]["start_page"] = 3
        with self.assertRaisesRegex(ValueError, "overlap"):
            selected_chapters(manifest)
        manifest["chapters"][3]["start_page"] = 4
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.pdf.write_bytes(self.pdf.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            read_manifest(self.manifest_path)

    def test_resume_after_attachment_record_created(self):
        manifest = self.reviewed_manifest()
        manifest["approved"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        class InterruptedZotero(FakeZotero):
            interrupted = False

            def upload(self, key, path):
                if not self.interrupted:
                    self.interrupted = True
                    raise RuntimeError("synthetic interruption")
                super().upload(key, path)

        fake = InterruptedZotero()
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            apply(self.manifest_path, commit=True, zotero=fake)
        result = apply(self.manifest_path, commit=True, zotero=fake)
        self.assertEqual(result["verified"], 2)
        self.assertEqual(len(fake.book_sections()), 2)
        self.assertEqual(len([x for x in fake.items.values() if x["data"]["itemType"] == "attachment"]), 3)

    def test_unlabelled_source_is_refused(self):
        manifest = self.reviewed_manifest()
        manifest["approved"] = True
        unlabelled = self.root / "unlabelled.pdf"
        writer = PdfWriter()
        for _ in range(6):
            writer.add_blank_page(width=612, height=792)
        with unlabelled.open("wb") as stream:
            writer.write(stream)
        manifest["source_pdf"] = str(unlabelled)
        manifest["source_sha256"] = hashlib.sha256(unlabelled.read_bytes()).hexdigest()
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        fake = FakeZotero()
        with self.assertRaisesRegex(ValueError, "printed page labels"):
            apply(self.manifest_path, commit=True, zotero=fake)
        self.assertEqual(fake.write_count, 0)

    def test_book_already_holding_the_pdf_is_left_alone(self):
        manifest = self.reviewed_manifest()
        manifest["approved"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        fake = FakeZotero()
        fake.items["WHOLE123"] = {"key": "WHOLE123", "version": 1, "library": {"id": 123},
                                  "data": {"itemType": "attachment", "parentItem": "BOOK1234",
                                           "contentType": "application/pdf",
                                           "md5": hashlib.md5(self.pdf.read_bytes()).hexdigest()}}
        self.assertEqual(apply(self.manifest_path, zotero=fake)["book_pdf"], "present")
        result = apply(self.manifest_path, commit=True, zotero=fake)
        self.assertEqual(result["book_pdf"], "present")
        self.assertEqual(len(fake.children("BOOK1234")), 1)

    def test_authored_book_requires_matching_chapter_authors(self):
        manifest = self.reviewed_manifest()
        manifest["approved"] = True
        manifest["authored_book"] = True
        manifest["editors"] = []
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        fake = FakeZotero()
        fake.items["BOOK1234"]["data"]["creators"] = [
            {"firstName": "Ada", "lastName": "Scholar", "creatorType": "author"}
        ]
        self.assertEqual(apply(self.manifest_path, commit=True, zotero=fake)["verified"], 2)
        self.assertEqual(fake.book_sections()[0]["data"]["creators"], [
            {"firstName": "Ada", "lastName": "Scholar", "creatorType": "author"}
        ])
        manifest["chapters"][1]["authors"] = [{"firstName": "Other", "lastName": "Author"}]
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "match the book authors"):
            apply(self.manifest_path, commit=True, zotero=fake)


if __name__ == "__main__":
    unittest.main()
