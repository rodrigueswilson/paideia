"""Synthetic source ingestion contracts; no production Zotero or PDF data."""

from __future__ import annotations

import json
import sqlite3
from hashlib import sha256
import zlib
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from paideia_pilot.sample import sample_pdf
from source_ingest.pipeline import IngestStore, ingest, prepare, validate_manifest


class FakeZotero:
    server_id = "fixture-zotero"

    def __init__(self, path):
        self.path = path
        self.top = {"key": "SRC12345", "library": {"id": 42},
                    "data": {"itemType": "bookSection", "title": "Synthetic chapter", "date": "2026",
                             "bookTitle": "Synthetic Book", "pages": "7-8"}}
        self.child = {"key": "PDF12345", "data": {"itemType": "attachment", "parentItem": "SRC12345",
                                               "contentType": "application/pdf"},
                      "links": {"enclosure": {"href": path.as_uri()}}}

    def connect(self):
        pass

    def item(self, key):
        return {"SRC12345": self.top, "PDF12345": self.child}.get(key)

    def children(self, key):
        return [self.child] if key == "SRC12345" else []


def fake_document():
    box = SimpleNamespace(model_dump=lambda **_: {"l": 1, "t": 2, "r": 3, "b": 4})
    provenance = [SimpleNamespace(page_no=1, bbox=box)]
    cell = SimpleNamespace(start_row_offset_idx=0, end_row_offset_idx=1,
                           start_col_offset_idx=0, end_col_offset_idx=1,
                           text="cell content", bbox=box)
    text = SimpleNamespace(prov=provenance, self_ref="#/texts/0", text="Synthetic passage",
                           label="paragraph")
    table = SimpleNamespace(prov=provenance, self_ref="#/tables/0", label="table", captions=[],
                            data=SimpleNamespace(num_rows=1, num_cols=1, table_cells=[cell]))
    figure = SimpleNamespace(prov=provenance, self_ref="#/pictures/0", label="picture", captions=[])
    export = {"schema_name": "DoclingDocument", "texts": [{"text": "Synthetic passage"}],
              "pages": {"1": {"size": {"width": 100, "height": 100}}}}
    return SimpleNamespace(texts=[text], tables=[table], pictures=[figure],
                           export_to_dict=lambda: export)


class FakeConverter:
    def __init__(self):
        self.calls = 0

    def convert(self, path):
        self.calls += 1
        return SimpleNamespace(status=SimpleNamespace(value="success"), document=fake_document())


class SourceIngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root / "synthetic.pdf"
        self.pdf.write_bytes(sample_pdf())
        self.zotero = FakeZotero(self.pdf)
        self.manifest_path = self.root / "manifest.json"
        self.db_path = self.root / "sources.sqlite"

    def manifest(self):
        manifest = prepare(["SRC12345"], client=self.zotero)
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def test_ingest_makes_the_folio_plan_and_stops_only_on_pending_pages(self):
        manifest = self.manifest()
        manifest["approved_local_only"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        preview = ingest(self.manifest_path, self.db_path, client=self.zotero)
        plan_path = self.manifest_path.parent / "folios" / "SRC12345.folios.json"
        self.assertEqual(preview["ready"], 0)
        self.assertEqual(preview["folio_review_needed"], {"SRC12345": {"plan": str(plan_path), "pdf_pages": "1"}})
        with self.assertRaisesRegex(ValueError, "Printed folios need review before ingest. SRC12345: PDF pages 1 in"):
            ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero, converter=FakeConverter())
        self.assertFalse(self.db_path.exists())
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["pages"][0].update(status="unprinted")
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        preview = ingest(self.manifest_path, self.db_path, client=self.zotero)
        self.assertEqual((preview["ready"], preview["folio_plans_made"]), (1, {"SRC12345": str(plan_path)}))
        with patch("source_ingest.pipeline.importlib.metadata.version", return_value="2.154.0"):
            ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero, converter=FakeConverter())
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT reviewed_folio, folio_review_id IS NOT NULL FROM source_pages").fetchall(),
                             [(None, 1)])

    def test_local_format_discovery_and_idempotent_structured_ingestion(self):
        manifest = self.manifest()
        self.assertEqual(len(manifest["sources"]), 1)
        self.assertEqual(manifest["sources"][0]["alternative_formats"], [])
        preview = ingest(self.manifest_path, self.db_path, client=self.zotero, without_folios=True)
        self.assertEqual(preview["ready"], 1)
        self.assertFalse(self.db_path.exists())
        with self.assertRaisesRegex(ValueError, "Owner-approved"):
            ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero, converter=FakeConverter(),
                   without_folios=True)
        manifest["approved_local_only"] = True
        manifest["sources"][0]["original_pdf_start"] = 12
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        converter = FakeConverter()
        dependencies = {"docling": "2.154.0", "docling-core": "2.108.0", "torch": "2.5.1"}
        with patch("source_ingest.pipeline.importlib.metadata.version", return_value="2.154.0"), \
             patch("source_ingest.pipeline.dependency_versions", return_value=dependencies):
            first = ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero, converter=converter,
                           without_folios=True)
            second = ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero, converter=converter,
                            without_folios=True)
        self.assertEqual(converter.calls, 1)
        self.assertEqual(first["database"], {"sources": 1, "documents": 1, "extractions": 1,
                                             "elements": 3, "table_cells": 1})
        self.assertEqual(second["results"][0]["status"], "already_extracted")
        with closing(IngestStore(self.db_path).connect()) as db:
            self.assertEqual(db.execute("SELECT original_pdf_start FROM source_documents").fetchone()[0], 12)
            self.assertEqual(db.execute("SELECT content FROM table_cells").fetchone()[0], "cell content")
            self.assertEqual(db.execute("SELECT DISTINCT review_status FROM elements").fetchall(), [("unreviewed",)])
            extraction_id, stored_hash, compressed = db.execute(
                "SELECT extraction_id, export_sha256, export_zlib FROM docling_exports"
            ).fetchone()
            raw = zlib.decompress(compressed)
            self.assertEqual(extraction_id, first["results"][0]["extraction_id"])
            self.assertEqual(stored_hash, sha256(raw).hexdigest())
            self.assertEqual(json.loads(raw), fake_document().export_to_dict())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM docling_exports").fetchone()[0], 1)
            dependency_hash, dependency_json = db.execute(
                "SELECT dependencies_sha256, dependencies_json FROM extraction_dependencies "
                "WHERE extraction_id=?", (extraction_id,)
            ).fetchone()
            self.assertEqual(json.loads(dependency_json), dependencies)
            self.assertEqual(dependency_json, json.dumps(dependencies, sort_keys=True,
                                                         ensure_ascii=False, separators=(",", ":")))
            self.assertEqual(dependency_hash, sha256(dependency_json.encode("utf-8")).hexdigest())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extraction_dependencies").fetchone()[0], 1)

    def test_source_change_rejected_before_database_write(self):
        manifest = self.manifest()
        manifest["approved_local_only"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.pdf.write_bytes(self.pdf.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            validate_manifest(manifest, self.zotero)
        self.assertFalse(self.db_path.exists())

    def test_ingest_gate_uses_requirements_pin(self):
        manifest = self.manifest()
        manifest["approved_local_only"] = True
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with patch("source_ingest.pipeline.importlib.metadata.version", return_value="2.82.0"):
            with self.assertRaisesRegex(ValueError, "Unreviewed Docling version: 2.82.0"):
                ingest(self.manifest_path, self.db_path, commit=True, client=self.zotero,
                       converter=FakeConverter(), without_folios=True)
        self.assertFalse(self.db_path.exists())

    def test_non_pdf_discovery_records_leads_without_ingesting_them(self):
        self.zotero.top["data"]["DOI"] = "10.1000/fixture"
        html_child = {"key": "HTML1234", "data": {"itemType": "attachment", "parentItem": "SRC12345",
                                                "contentType": "text/html"}}
        original_children = self.zotero.children
        self.zotero.children = lambda key: original_children(key) + [html_child]
        with patch("source_ingest.pipeline.crossref_formats", return_value=[
            {"kind": "crossref_fulltext_lead", "format": "application/xml", "url": "https://example.org/fixture.xml"}
        ]) as lookup:
            manifest = prepare(["SRC12345"], client=self.zotero, search_online=True)
        lookup.assert_called_once_with("10.1000/fixture")
        kinds = {candidate["kind"] for candidate in manifest["sources"][0]["alternative_formats"]}
        self.assertEqual(kinds, {"local_attachment", "doi_landing", "crossref_fulltext_lead"})
        self.assertFalse(manifest["approved_local_only"])


if __name__ == "__main__":
    unittest.main()
