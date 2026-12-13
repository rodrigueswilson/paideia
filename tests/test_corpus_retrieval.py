"""Retrieval layer (D-058/D-059) on synthetic data only; no models are loaded."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from corpus import build as builder
from corpus import convert, ipa_remap, retrieval, retrieval_eval
from corpus.embeddings import rrf
from corpus.runner import Stage, run_stage
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf

FIXTURES = Path(__file__).parent / "fixtures"
DOCLING_JSON = FIXTURES / "corpus_synthetic.docling.json"
HAS_CORE = importlib.util.find_spec("docling_core") is not None


def node(i, text, label="text", level=None, furniture=0):
    return {"node_id": f"n{i}", "text": text, "label": label, "heading_level": level, "is_furniture": furniture}


class ZoneTest(unittest.TestCase):
    def test_headings_switch_zones_and_back_matter_follows_references(self):
        nodes = [node(0, "A Study", "title", 0), node(1, "by someone"), node(2, "Abstract", "section_header", 1),
                 node(3, "We study things."), node(4, "1. Introduction", "section_header", 1), node(5, "Body text."),
                 node(6, "Running head", "page_header", furniture=1), node(7, "References", "section_header", 1),
                 node(8, "Smith, J. (2001). A book."), node(9, "About the authors", "section_header", 1),
                 node(10, "Bio text.")]
        zones = dict(retrieval.zone_rows(nodes))
        self.assertEqual([zones[f"n{i}"] for i in range(11)],
                         ["front", "front", "front", "front", "body", "body", "furniture", "references",
                          "references", "appendix", "appendix"])

    def test_trailing_citations_without_heading_become_references(self):
        cites = [node(10 + i, f"Author{i}, A. B. 19{80 + i}. Title {i}.", "list_item") for i in range(6)]
        cites.insert(3, node(99, "Another title by the same author.", "list_item"))
        nodes = [node(0, "1 Introduction", "section_header", 1), node(1, "Prose about transfer.")] + cites
        zones = dict(retrieval.zone_rows(nodes))
        self.assertEqual(zones["n1"], "body")
        self.assertTrue(all(zones[n["node_id"]] == "references" for n in cites))

    def test_books_return_to_body_after_a_chapter_reference_list(self):
        nodes = [node(0, "Chapter 1", "section_header", 1), node(1, "Text."), node(2, "References", "section_header", 1),
                 node(3, "Smith, J. 2001. One."), node(4, "Chapter 2", "section_header", 1), node(5, "More text."),
                 node(6, "Name index", "section_header", 1), node(7, "Smith, 12, 40")]
        zones = dict(retrieval.zone_rows(nodes, book=True))
        self.assertEqual([zones[f"n{i}"] for i in range(8)],
                         ["body", "body", "references", "references", "body", "body", "index", "index"])
        self.assertEqual(dict(retrieval.zone_rows(nodes))["n5"], "appendix")

    def test_too_few_citations_stay_body(self):
        nodes = [node(0, "Intro", "section_header", 1), node(1, "Smith, J. 2001. One."), node(2, "Text.")]
        self.assertEqual(set(dict(retrieval.zone_rows(nodes)).values()), {"body"})

    def test_language(self):
        self.assertEqual(retrieval.language("Os aprendizes brasileiros de inglês produzem a vogal que não existe"), "pt")
        self.assertEqual(retrieval.language("The learners produced the vowel that is not in the target form"), "en")
        self.assertEqual(retrieval.language("too short"), "und")


class GlyphRemapTest(unittest.TestCase):
    def remap(self, folder):
        path = Path(folder) / "remap.json"
        path.write_text(json.dumps({"schema": ipa_remap.SCHEMA, "fonts": {"F": {
            "U+F054": {"to": "θ", "checked": [{"source": "K1", "page": 2}]},
            "U+F04E": {"to": "ŋ"}}}, "sources": {"K1": "F"}}), encoding="utf-8")
        return ipa_remap.load(path)

    def test_only_checked_entries_apply_and_unmapped_stay_visible(self):
        with TemporaryDirectory() as folder:
            table = ipa_remap.table_for(self.remap(folder), "K1")
        text, repairs = ipa_remap.apply(table, "// and [tɪ]")
        self.assertEqual(text, "/θ/ and [tɪ]")
        self.assertEqual(repairs, {"U+F054": ("θ", 1)})
        self.assertEqual(ipa_remap.unmapped(text), 1)

    def test_other_sources_are_untouched(self):
        with TemporaryDirectory() as folder:
            self.assertEqual(ipa_remap.table_for(self.remap(folder), "OTHER"), {})

    def test_bad_files_are_refused(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text(json.dumps({"schema": ipa_remap.SCHEMA, "fonts": {}, "sources": {"K": "missing"}}),
                            encoding="utf-8")
            with self.assertRaises(ValueError):
                ipa_remap.load(path)


def cell(text, row, col, header=False):
    return SimpleNamespace(text=text, column_header=header, start_row_offset_idx=row, start_col_offset_idx=col,
                           bbox=None)


class TableRowTest(unittest.TestCase):
    def test_rows_carry_their_headers(self):
        grid = [[cell("Verb", 0, 0, True), cell("Transcription", 0, 1, True)],
                [cell("Stop", 1, 0), cell("[stɑpɪd]", 1, 1)],
                [cell("", 2, 0), cell("", 2, 1)]]
        table = SimpleNamespace(data=SimpleNamespace(grid=grid, num_cols=2))
        self.assertEqual([text for text, _ in retrieval.table_rows(table, None)],
                         ["Verb: Stop; Transcription: [stɑpɪd]"])


class RankingTest(unittest.TestCase):
    def test_diversify_caps_sources_but_fills_k(self):
        ranked = [{"unit_id": f"u{i}", "zotero_item_key": "A" if i < 5 else "B", "extraction_id": "x"}
                  for i in range(7)]
        self.assertEqual([r["unit_id"] for r in retrieval.diversify(ranked, 4, 2)], ["u0", "u1", "u5", "u6"])
        self.assertEqual([r["unit_id"] for r in retrieval.diversify(ranked, 5, 2)], ["u0", "u1", "u5", "u6", "u2"])

    def test_rrf(self):
        fused = [u for u, _ in rrf([["a", "b", "c"], ["c", "a", "d"]], k=60)]
        self.assertEqual(fused[:2], ["a", "c"])
        self.assertEqual(set(fused), {"a", "b", "c", "d"})

    def test_metrics(self):
        grades = {"a": 2, "b": 1, "c": 0}
        self.assertAlmostEqual(retrieval_eval.ndcg(["a", "b"], grades), 1.0)
        self.assertLess(retrieval_eval.ndcg(["b", "a"], grades), 1.0)
        self.assertEqual(retrieval_eval.recall(["x", "b"], grades), 0.5)
        self.assertEqual(retrieval_eval.mrr(["b", "a"], grades), 0.5)
        a = {"q1": {"ndcg@10": 0.2}, "q2": {"ndcg@10": 0.4}}
        b = {"q1": {"ndcg@10": 0.5}, "q2": {"ndcg@10": 0.6}}
        result = retrieval_eval.paired_bootstrap(a, b, samples=200)
        self.assertAlmostEqual(result["mean_diff"], 0.25)
        self.assertGreater(result["ci95"][0], 0)


@unittest.skipUnless(HAS_CORE, "docling-core is not installed")
class RunningChaptersTest(unittest.TestCase):
    def test_chapter_from_headers_skipping_book_title_and_filling_openings(self):
        chapters_by_page = {page: name for name, pages in (("Alpha speakers", range(2, 10)),
                                                         ("Beta speakers", range(11, 19)),
                                                         ("Gamma speakers", range(20, 30))) for page in pages}
        headers = []
        for page in range(1, 30):  # verso: book title; recto: chapter; pages 10 and 19 open chapters
            if page in (10, 19):
                continue
            headers.append((page, f"{page} Book Title" if page % 2 else f"{chapters_by_page[page]} {page}"))
        headers.append((24, "25"))
        chapters = retrieval.running_chapters(headers)
        self.assertEqual(chapters[2], "Alpha speakers")
        self.assertEqual(chapters[3], "Alpha speakers")   # title-only page between two Alpha pages
        self.assertEqual(chapters[10], "Beta speakers")   # chapter opening, no header
        self.assertEqual(chapters[19], "Gamma speakers")
        self.assertEqual(chapters[25], "Gamma speakers")
        self.assertNotIn("Book Title", chapters.values())

    def test_no_usable_headers(self):
        self.assertEqual(retrieval.running_chapters([(1, "12"), (2, "")]), {})


class UnitsFromDoclingTest(unittest.TestCase):
    def test_units_have_exact_locators_and_are_searchable(self):
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            result = builder.build(Path(folder) / "c.sqlite", pdf, docling_json=DOCLING_JSON)
            extraction_id = result["extraction_id"]
            db = connect(Path(folder) / "c.sqlite")
            try:
                retrieval.ensure_schema(db)
                zones = run_stage(db, Stage(retrieval.ZONES_STAGE, retrieval.ZONES_VERSION, retrieval.run_zones,
                                            dict(retrieval.ZONE_PARAMS), retrieval.zones_hash), extraction_id, "in")
                self.assertGreater(zones["summary"]["zones"]["body"], 0)
                units = run_stage(db, Stage(retrieval.UNITS_STAGE, retrieval.UNITS_VERSION,
                                            retrieval.run_units(convert.load_document), dict(retrieval.UNIT_PARAMS),
                                            retrieval.units_hash), extraction_id, "in")
                self.assertGreater(units["summary"]["chunk"], 0)
                texts = {row["node_id"]: row["text"] for row in db.execute("SELECT node_id, text FROM nodes")}
                for row in db.execute("SELECT * FROM units"):
                    locators = json.loads(row["locators_json"])
                    self.assertTrue(locators and all(loc["page"] and loc["bbox"] for loc in locators))
                    for span in json.loads(row["node_ids_json"]):
                        if span["start"] is not None:
                            self.assertIn(texts[span["node_id"]][span["start"]:span["end"]], row["text"])
                    self.assertNotEqual(row["zone"], "furniture")
                word = db.execute("SELECT text FROM units WHERE kind='chunk' LIMIT 1").fetchone()[0].split()[-1]
                self.assertTrue(retrieval.bm25(db, word.strip(".,"), zones=None))
                again = run_stage(db, Stage(retrieval.UNITS_STAGE, retrieval.UNITS_VERSION,
                                            retrieval.run_units(convert.load_document), dict(retrieval.UNIT_PARAMS),
                                            retrieval.units_hash), extraction_id, "in")
                self.assertEqual(again["status"], "skipped")
                unit_id = db.execute("SELECT unit_id FROM units LIMIT 1").fetchone()[0]
                self.assertTrue(retrieval.passage(db, unit_id)["pages"])
            finally:
                db.close()

    def test_text_misread_as_a_trailing_heading_becomes_its_own_unit(self):
        data = json.loads(DOCLING_JSON.read_text(encoding="utf-8"))
        item = next(t for t in reversed(data["texts"]) if t["text"].startswith("Feedback does not always help"))
        item.update(label="section_header", level=1)  # as OCR does to a word list with no body below it
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            altered = Path(folder) / "altered.docling.json"
            altered.write_text(json.dumps(data), encoding="utf-8")
            result = builder.build(Path(folder) / "c.sqlite", pdf, docling_json=altered)
            db = connect(Path(folder) / "c.sqlite")
            try:
                retrieval.ensure_schema(db)
                run_stage(db, Stage(retrieval.ZONES_STAGE, retrieval.ZONES_VERSION, retrieval.run_zones,
                                    dict(retrieval.ZONE_PARAMS), retrieval.zones_hash), result["extraction_id"], "in")
                units = run_stage(db, Stage(retrieval.UNITS_STAGE, retrieval.UNITS_VERSION,
                                            retrieval.run_units(convert.load_document), dict(retrieval.UNIT_PARAMS),
                                            retrieval.units_hash), result["extraction_id"], "in")
                self.assertGreaterEqual(units["summary"]["orphans"], 1)
                hits = [r["unit_id"] for r in retrieval.bm25(db, "delayed feedback", zones=None)]
                rows = db.execute(f"SELECT text, locators_json FROM units WHERE unit_id IN ({','.join('?' * len(hits))})",
                                  hits).fetchall()
                orphan = [r for r in rows if r["text"].startswith("Feedback does not always help")]
                self.assertTrue(orphan)
                self.assertTrue(all(loc["page"] and loc["bbox"] for loc in json.loads(orphan[0]["locators_json"])))
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
