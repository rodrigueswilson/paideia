"""Contract tests for the read-only agent interface (R5) on synthetic data; no models are loaded."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import access

HAS_DOCLING = importlib.util.find_spec("docling_core") is not None and importlib.util.find_spec("docling") is not None
HAS_MCP = importlib.util.find_spec("mcp") is not None
PATHLIKE = re.compile(r"[A-Za-z]:[\\/]|/(home|Users|tmp)/|\\\\")
FORBIDDEN_KEYS = {"settings_json", "origin", "dependencies_json", "docling_json", "pdf_text", "path"}


def _keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


def build_store(folder: Path) -> Path:
    from corpus import build as builder, convert, retrieval
    from corpus.runner import Stage, run_stage
    from corpus.store import connect
    from fixtures.corpus_synthetic import synthetic_book_pdf

    fixture = Path(__file__).parent / "fixtures" / "corpus_synthetic.docling.json"
    pdf = folder / "synthetic.pdf"
    pdf.write_bytes(synthetic_book_pdf())
    path = folder / "store.sqlite"
    result = builder.build(path, pdf, docling_json=fixture)
    db = connect(path)
    try:
        retrieval.ensure_schema(db)
        db.execute("INSERT INTO source_meta VALUES (?,?,?,?,?,?,?)",
                   (db.execute("SELECT document_id FROM extractions").fetchone()[0], "SYNTH001", "Synthetic notes",
                    "book", 2020, None, "test"))
        db.commit()
        run_stage(db, Stage(retrieval.ZONES_STAGE, retrieval.ZONES_VERSION, retrieval.run_zones,
                            dict(retrieval.ZONE_PARAMS), retrieval.zones_hash), result["extraction_id"], "in")
        run_stage(db, Stage(retrieval.UNITS_STAGE, retrieval.UNITS_VERSION, retrieval.run_units(convert.load_document),
                            dict(retrieval.UNIT_PARAMS), retrieval.units_hash), result["extraction_id"], "in")
    finally:
        db.close()
    return path


class NormalizeTest(unittest.TestCase):
    def test_offsets_map_back_through_hyphenation_quotes_and_case(self):
        raw = "The “quick”  bro- wn Fox—jumps"
        normalized, offsets = access._normalize(raw)
        self.assertEqual(normalized, 'the "quick" brown fox-jumps')
        start = normalized.index("brown")
        self.assertEqual(raw[offsets[start]:offsets[start + 4] + 1], "bro- wn")

    def test_glyph_repairs_apply_in_normalization(self):
        normalized, _ = access._normalize("t", {"U+F049": "ɪ"})
        self.assertEqual(normalized, "ɪt")


@unittest.skipUnless(HAS_DOCLING, "Docling not installed")
class AccessContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = TemporaryDirectory()
        cls.path = build_store(Path(cls.folder.name))
        cls.corpus = access.Corpus(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.corpus.close()
        cls.folder.cleanup()

    def assert_clean(self, result):
        blob = json.dumps(result, ensure_ascii=False)
        self.assertIsNone(PATHLIKE.search(blob), "a path-like string was returned")
        self.assertFalse(FORBIDDEN_KEYS & set(_keys(result)))

    def test_search_bm25_contract(self):
        result = self.corpus.search("feedback", mode="bm25", k=3)
        self.assertEqual(result["mode"], "bm25")
        self.assertTrue(result["results"])
        for item in result["results"]:
            for key in ("unit_id", "rank", "source_key", "pages", "snippet", "zone", "scores", "review_status",
                        "derived_by"):
                self.assertIn(key, item)
            self.assertEqual(item["review_status"], "machine_extracted")
            self.assertTrue(item["derived_by"])
            self.assertNotIn(item["zone"], ("references", "index", "furniture"))
        self.assert_clean(result)

    def test_hybrid_without_vectors_falls_back_to_bm25(self):
        result = self.corpus.search("feedback", k=2)
        self.assertEqual(result["mode"], "bm25")
        self.assertTrue(result["notes"])

    def test_search_filters_and_limits(self):
        self.assertFalse(self.corpus.search("feedback", mode="bm25", keys=["NOPE"])["results"])
        self.assertLessEqual(len(self.corpus.search("feedback", mode="bm25", k=1000)["results"]), access.MAX_K)
        with self.assertRaises(ValueError):
            self.corpus.search("feedback", mode="magic")

    def test_passage_contract(self):
        unit_id = self.corpus.search("feedback", mode="bm25", k=1)["results"][0]["unit_id"]
        compact = self.corpus.passage(unit_id, window=1)
        self.assertNotIn("locators", compact)
        self.assertTrue(compact["pages"])
        result = self.corpus.passage(unit_id, window=1, detail=True)
        stored = self.corpus.db.execute("SELECT text FROM units WHERE unit_id=?", (unit_id,)).fetchone()[0]
        self.assertEqual(result["text"], stored)
        self.assertTrue(result["locators"] and all(l["page"] and l["bbox"] for l in result["locators"]))
        self.assertIn("docling_json_sha256", result["extraction"])
        self.assertTrue(result["before"] or result["after"])
        self.assert_clean(result)
        with self.assertRaises(ValueError):
            self.corpus.passage("missing")

    def test_quote_check_exact_normalized_and_absent(self):
        text = self.corpus.db.execute(
            "SELECT text FROM nodes WHERE label='text' AND length(text) > 60 ORDER BY ordinal").fetchone()[0]
        quote = " ".join(text.split()[:8])
        exact = self.corpus.quote_check("SYNTH001", quote)
        self.assertEqual(exact["match"], "exact")
        self.assertEqual(exact["matches"][0]["extracted_text"], quote)
        self.assertTrue(exact["matches"][0]["pages"])
        loose = self.corpus.quote_check("SYNTH001", "  " + quote.upper().replace(" ", "   "))
        self.assertEqual(loose["match"], "normalized")
        self.assertEqual(" ".join(loose["matches"][0]["extracted_text"].split()), quote)
        absent = self.corpus.quote_check("SYNTH001", "this sentence is not in the synthetic source")
        self.assertFalse(absent["found"])
        self.assert_clean(exact)
        with self.assertRaises(ValueError):
            self.corpus.quote_check("SYNTH001", "short")
        with self.assertRaises(KeyError):
            self.corpus.quote_check("NOPE", "long enough quote")

    def test_source_and_sources(self):
        result = self.corpus.source("SYNTH001")
        for key in ("title", "item_type", "extraction", "zones", "units", "page_labels", "chapters"):
            self.assertIn(key, result)
        self.assert_clean(result)
        self.assertEqual([s["source_key"] for s in self.corpus.sources()["sources"]], ["SYNTH001"])

    def test_store_is_read_only(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.corpus.db.execute("DELETE FROM units")


@unittest.skipUnless(HAS_DOCLING and HAS_MCP, "Docling and the MCP SDK are not both installed")
class McpServerTest(unittest.TestCase):
    def test_tools_are_listed_read_only(self):
        import asyncio
        from corpus.mcp_server import build_server

        with TemporaryDirectory() as folder:
            server = build_server(build_store(Path(folder)))
            tools = asyncio.run(server.list_tools())
            self.assertEqual({t.name for t in tools}, {"search", "passage", "quote_check", "source", "sources"})
            self.assertTrue(all(t.annotations.read_only_hint for t in tools))


if __name__ == "__main__":
    unittest.main()
