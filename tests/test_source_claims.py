import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from anki_evidence.posts import PostQueue
from anki_evidence.queue import ReviewQueue
from anki_evidence.source_claims import Registry, fingerprint
from anki_evidence.workbench import ReviewStore, file_sha256
from book_chapters.workflow import projection_readiness
from paideia_pilot.frameworks_graph import original_pdf, project_graph
from paideia_pilot.private_feed import open_private_feed, reader_posts


def write_pdf(path):
    writer = PdfWriter()
    for text in ("Synthetic first evidence.", "Synthetic second evidence."):
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 240 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(path)


class SourceClaimTest(unittest.TestCase):
    def test_review_revision_and_reader_graph_without_anki(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "source.pdf"
            write_pdf(pdf)
            document = file_sha256(pdf)
            source_db, registry_db = root / "sources.sqlite", root / "registry.sqlite"
            with closing(sqlite3.connect(source_db)) as db, db:
                db.executescript("""
                    CREATE TABLE sources(source_id,zotero_library_id,zotero_item_key);
                    CREATE TABLE source_documents(source_id,document_id,zotero_attachment_key);
                    CREATE TABLE extractions(extraction_id,document_id,status);
                    CREATE TABLE elements(extraction_id,element_id,local_page,kind,content);
                    INSERT INTO sources VALUES ('s',1,'ITEM');
                    INSERT INTO elements VALUES ('pinned','one',1,'text','Synthetic first evidence.');
                    INSERT INTO elements VALUES ('pinned','two',2,'text','Synthetic second evidence.');
                """)
                db.execute("INSERT INTO source_documents VALUES ('s',?,'PDF')", (document,))
                db.executemany("INSERT INTO extractions VALUES (?,?,'complete')",
                               [(key, document) for key in ("other", "pinned")])
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"sources": [{"zotero_library_id": 1, "zotero_item_key": "ITEM",
                "zotero_attachment_key": "PDF", "source_sha256": document, "source_pdf": str(pdf),
                "original_book_item_key": "BOOK", "original_pdf_start": 1, "printed_page_start": 1}]}))
            store = ReviewStore(root / "legacy.sqlite")
            evidence = ReviewQueue(store, source_db, [manifest])
            registry = Registry(registry_db, evidence, readonly=False)
            claim = {
                "id": "a" * 64, "text": "The first reviewed wording.", "status": "supported",
                "rationale": "Both pages reviewed.", "concepts": ["synthetic"], "equivalent_legacy_claim": None,
                "reported_references": [], "evidence": [
                    dict(chapter_pdf_page=i, book_pdf_page=i, printed_page=i, element=key, anchor=anchor)
                    for i, key, anchor in [(1, "one", "first evidence"), (2, "two", "second evidence")]],
                "extraction": "pinned", "document": document, "item": "ITEM", "library": 1, "attachment": "PDF",
                "title": "Synthetic", "parent_path": str(pdf), "parent_hash": document, "start": 1, "end": 2,
                "printed_start": 1,
            }
            registry.admit([claim], fingerprint([claim]), "Reviewer")
            registry.admit([claim], fingerprint([claim]), "Reviewer")
            self.assertEqual(len(registry.history()), 1)
            revised = claim | {"text": "The second reviewed wording.", "status": "qualified"}
            with self.assertRaisesRegex(ValueError, "exact"):
                registry.admit([revised], fingerprint([claim]), "Reviewer")
            posts = PostQueue(root / "posts.sqlite", evidence, registry=registry)
            post = posts.enqueue("Test post", "Read", "What changed?", [claim["id"]])
            posts.decide(post, "approved", "Editor", "Verified.")
            (root / "bibliography.json").write_text(json.dumps([{
                "zotero_item_key": "ITEM", "document_sha256": document, "authors": ["Example"], "year": 2026}]))
            (root / "topics.json").write_text(json.dumps({"concepts": {"synthetic": "Synthetic"}, "claims": {}}))
            config = root / "config.json"
            config.write_text(json.dumps({"editorial_db": "posts.sqlite", "review_db": "legacy.sqlite",
                "source_db": "sources.sqlite", "bibliography": "bibliography.json", "graph_topics": "topics.json",
                "manifests": ["manifest.json"], "source_claims": "registry.sqlite"}))
            feed = open_private_feed(config)
            graph, _ = project_graph(feed)
            self.assertEqual((graph["counts"]["claim"], graph["counts"]["pdf"], graph["counts"]["anki"]), (1, 2, 0))
            self.assertEqual(len(reader_posts(feed)), 1)
            self.assertTrue(projection_readiness(config, "reader", [post])["ready"])
            for node in graph["nodes"]:
                if node["kind"] == "pdf":
                    self.assertEqual(original_pdf(feed, node["id"].split(":")[1]), (pdf, document))
            (root / "bibliography.json").write_text("[]")
            self.assertFalse(projection_readiness(config, "reader")["ready"])

            registry.admit([revised], fingerprint([revised]), "Reviewer")
            with self.assertRaisesRegex(ValueError, "Historical"):
                registry.admit([claim], fingerprint([claim]), "Reviewer")
            self.assertEqual(len(registry.history(claim["id"])), 2)
            self.assertEqual(registry.history(claim["id"])[0]["text"], claim["text"])
            diagnostics = {}
            self.assertEqual(posts.feed(diagnostics=diagnostics), [])
            self.assertIn(post, diagnostics)
            reader_check = projection_readiness(config, "reader")
            self.assertFalse(reader_check["ready"])
            self.assertIn(post, reader_check["dependent_posts_needing_review"])
            graph, _ = project_graph(feed)
            self.assertEqual(sum(edge["relation"] == "REVIEWED_AGAINST" for edge in graph["edges"]), 2)
            self.assertFalse(any(edge["relation"] == "SUPPORTED_BY" for edge in graph["edges"]))
