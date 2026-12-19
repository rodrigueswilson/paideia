"""Corpus store phase 1 contracts on synthetic fixtures only; no model, Zotero or private data.

These tests do not need Docling: the structure stage is exercised with a
duck-typed stand-in built from a frozen, synthetic Docling export. Tests with
the real DoclingDocument are in test_corpus_docling.py.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from corpus import build as builder
from corpus import scorer, search, sentences, structure, text
from corpus.cli import main
from corpus.runner import Stage, history, run_stage
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf

FIXTURES = Path(__file__).parent / "fixtures"
DOCLING_JSON = FIXTURES / "corpus_synthetic.docling.json"
REFERENCE = FIXTURES / "corpus_reference_synthetic.json"
CANDIDATES = FIXTURES / "corpus_candidates_synthetic.json"


def _ref(cref):
    return SimpleNamespace(cref=cref)


def _prov(entry):
    return SimpleNamespace(page_no=entry["page_no"], bbox=entry["bbox"], charspan=tuple(entry["charspan"]))


class FakeDocument:
    """Duck-typed stand-in for DoclingDocument, read from an export_to_dict() JSON."""

    def __init__(self, data):
        self.items = {}
        for kind in ("texts", "tables", "pictures", "groups"):
            for raw in data.get(kind, []):
                self.items[raw["self_ref"]] = SimpleNamespace(
                    self_ref=raw["self_ref"], parent=_ref(raw["parent"]["$ref"]) if raw.get("parent") else None,
                    children=[child["$ref"] for child in raw.get("children", [])], label=raw.get("label", ""),
                    content_layer=raw.get("content_layer"), text=raw.get("text", ""), level=raw.get("level"),
                    prov=[_prov(entry) for entry in raw.get("prov", [])])
        self.body = [child["$ref"] for child in data["body"]["children"]]
        self.texts = [item for ref, item in self.items.items() if ref.startswith("#/texts/")]
        self.orphans = []

    def iterate_items(self, **_):
        def walk(refs, depth):
            for ref in refs:
                item = self.items[ref]
                yield item, depth
                yield from walk(item.children, depth + 1)
        yield from walk(self.body, 1)


def fake_loader(document):
    return lambda db, extraction_id: document


def synthetic_store(folder: Path, document=None):
    pdf = folder / "synthetic.pdf"
    pdf.write_bytes(synthetic_book_pdf())
    document = document or FakeDocument(json.loads(DOCLING_JSON.read_text(encoding="utf-8")))
    db_path = folder / "corpus.sqlite"
    result = builder.build(db_path, pdf, docling_json=DOCLING_JSON, load_document=fake_loader(document),
                           without_folios=True)
    return db_path, pdf, result


class TextRulesTest(unittest.TestCase):
    def test_offsets_are_exact_and_abbreviations_hold(self):
        raw = 'Rowan et al. (2003) agree, e.g., here. Dr. Pell disagrees. See p. 4 and Fig. 2. "Quoted." Next one'
        spans = text.sentence_spans(raw)
        self.assertEqual([raw[a:b] for a, b in spans],
                         ["Rowan et al. (2003) agree, e.g., here.", "Dr. Pell disagrees.",
                          "See p. 4 and Fig. 2.", '"Quoted."', "Next one"])

    def test_offset_splitter_agrees_with_shared_sentence_rules(self):
        from book_chapters.sentence_evidence import sentences as shared_sentences
        for raw in (node["text"] for node in json.loads(DOCLING_JSON.read_text(encoding="utf-8"))["texts"]):
            self.assertEqual([text.normalize(raw[a:b]) for a, b in text.sentence_spans(raw)],
                             list(shared_sentences(text.normalize(raw))), raw)

    def test_line_wrap_repair_keeps_compounds_and_suspended_hyphens(self):
        self.assertEqual(text.normalize("a single long learn-\ning session"), "a single long learning session")
        self.assertEqual(text.normalize("a long learn- ing session"), "a long learning session")
        self.assertEqual(text.normalize("pre- and post-test scores"), "pre- and post-test scores")
        self.assertEqual(text.normalize("a self-\nreport and a well-\nknown 3-\nyear-old"),
                         "a self-report and a well-known 3-year-old")
        self.assertEqual(text.normalize("x long-term and long-\nterm"), "x long-term and long-term")


class StructureTest(unittest.TestCase):
    def test_hierarchy_reading_order_furniture_and_every_page(self):
        para = SimpleNamespace(self_ref="#/texts/2", parent=_ref("#/groups/0"), label="list_item",
                               content_layer="body", text="A list item spanning pages", level=None,
                               prov=[_prov({"page_no": 3, "bbox": {"l": 1}, "charspan": [0, 12]}),
                                     _prov({"page_no": 4, "bbox": {"l": 2}, "charspan": [13, 26]})])
        group = SimpleNamespace(self_ref="#/groups/0", parent=_ref("#/body"), label="list", text="", prov=[])
        items = [
            (SimpleNamespace(self_ref="#/texts/0", parent=_ref("#/body"), label="page_header",
                             content_layer="furniture", text="Running head", prov=[]), 1),
            (SimpleNamespace(self_ref="#/texts/1", parent=_ref("#/body"), label="section_header",
                             content_layer="body", text="2.3 Methods", level=1, prov=[]), 1),
            (group, 1), (para, 2)]
        orphan = SimpleNamespace(self_ref="#/texts/3", parent=_ref("#/body"), label="text",
                                 content_layer="body", text="Unreached", prov=[])
        document = SimpleNamespace(iterate_items=lambda **_: iter(items), texts=[items[0][0], items[1][0], para, orphan],
                                   groups=[group])
        rows = structure.node_rows(document, "x")
        by_ref = {row["docling_ref"]: row for row in rows}
        self.assertEqual([row["docling_ref"] for row in rows],
                         ["#/texts/0", "#/texts/1", "#/groups/0", "#/texts/2", "#/texts/3"])
        self.assertEqual(by_ref["#/texts/0"]["is_furniture"], 1)
        self.assertEqual(by_ref["#/texts/1"]["heading_level"], 2)  # from "2.3" numbering
        self.assertEqual(by_ref["#/texts/2"]["parent_id"], by_ref["#/groups/0"]["node_id"])
        self.assertEqual(json.loads(by_ref["#/texts/2"]["heading_path"]), ["2.3 Methods"])
        self.assertEqual((by_ref["#/texts/2"]["page_first"], by_ref["#/texts/2"]["page_last"]), (3, 4))
        self.assertEqual(len(json.loads(by_ref["#/texts/2"]["boxes_json"])), 2)
        self.assertEqual(by_ref["#/texts/3"]["in_reading_order"], 0)

    def test_charspans_split_one_node_across_pages(self):
        node = {"node_id": "n", "ordinal": 0, "kind": "text", "label": "text", "is_furniture": 0,
                "text": "First sentence here. Second one there.", "page_first": 5, "page_last": 6,
                "pages_json": "[5, 6]",
                "boxes_json": json.dumps([{"page": 5, "bbox": {}, "charspan": [0, 21]},
                                          {"page": 6, "bbox": {}, "charspan": [21, 38]}])}
        rows = sentences.sentence_rows([node], "x")
        self.assertEqual([(row["text"], row["pages_json"], row["page_basis"]) for row in rows],
                         [("First sentence here.", "[5]", "charspan"), ("Second one there.", "[6]", "charspan")])


class StoreBuildTest(unittest.TestCase):
    def test_build_records_runs_and_handles_the_page_break(self):
        with TemporaryDirectory() as folder:
            db_path, _, result = synthetic_store(Path(folder))
            self.assertEqual([stage["status"] for stage in result["stages"]], ["ran"] * 5)
            self.assertEqual(result["store"]["sentences"], 8)
            db = connect(db_path)
            try:
                crossing = db.execute("SELECT * FROM sentences WHERE crosses_page=1").fetchall()
                self.assertEqual(len(crossing), 1)
                self.assertIn("single long learning session, according to Ostrom and Pell (2010).", crossing[0]["text"])
                self.assertEqual(json.loads(crossing[0]["pages_json"]), [1, 2])
                self.assertNotEqual(crossing[0]["node_id"], crossing[0]["end_node_id"])
                self.assertEqual(sentences.verify(db, result["extraction_id"]), [])
                texts = [row[0] for row in db.execute("SELECT text FROM sentences ORDER BY ordinal")]
                self.assertNotIn("Synthetic Learning Notes", " ".join(texts))  # furniture excluded
                self.assertIn("Rowan et al. (2003) reported that, e.g., short quizzes helped more than rereading.", texts)
                self.assertIn("Dr. Ostrom found no difference for adults.", texts)
                runs = history(db)
                self.assertTrue(all(run["status"] == "complete" and run["model_id"] is None for run in runs))
                self.assertNotIn(folder, json.dumps(runs))  # no machine-local paths in run records
            finally:
                db.close()

    def test_unchanged_stages_are_skipped_and_changes_rerun(self):
        with TemporaryDirectory() as folder:
            document = FakeDocument(json.loads(DOCLING_JSON.read_text(encoding="utf-8")))
            db_path, pdf, first = synthetic_store(Path(folder), document)
            again = builder.build(db_path, pdf, docling_json=DOCLING_JSON, load_document=fake_loader(document),
                                  without_folios=True)
            self.assertEqual([stage["status"] for stage in again["stages"]], ["skipped"] * 5)
            db = connect(db_path)
            try:
                with db:
                    db.execute("DELETE FROM sentence_fts")
                rerun = builder.structure_stages(db, first["extraction_id"], load_document=fake_loader(document))
                self.assertEqual([r["status"] for r in rerun], ["skipped", "skipped", "ran"])
                # A new method whose output is identical leaves the index alone.
                same = builder.structure_stages(db, first["extraction_id"], load_document=fake_loader(document),
                                                sentence_params={"abbreviations": [*text.ABBREVIATIONS, "cf"]})
                self.assertEqual([r["status"] for r in same], ["skipped", "ran", "skipped"])
                # Dropping "Dr" splits "Dr. Ostrom", so the sentences and the index both change.
                changed = builder.structure_stages(db, first["extraction_id"], load_document=fake_loader(document),
                                                   sentence_params={"abbreviations": ["et al", "e.g"]})
                self.assertEqual([r["status"] for r in changed], ["skipped", "ran", "ran"])
                self.assertEqual(changed[1]["summary"]["sentences"], 9)
            finally:
                db.close()

    def test_failed_stage_is_recorded(self):
        with TemporaryDirectory() as folder:
            db = connect(Path(folder) / "c.sqlite")
            try:
                def boom(db, subject, params):
                    raise RuntimeError("synthetic failure")
                with self.assertRaises(RuntimeError):
                    run_stage(db, Stage("demo", "1", boom, {}), "s", "i")
                self.assertEqual(history(db)[0]["status"], "failed")
            finally:
                db.close()


class SearchTest(unittest.TestCase):
    def test_sanitize_neutralizes_fts_syntax(self):
        self.assertEqual(search.sanitize('feedback OR "x NEAR(y'), '"feedback" AND "OR" AND "x" AND "NEAR" AND "y"')
        self.assertEqual(search.sanitize("text:retrieval*", mode="any", prefix=True), '"text"* OR "retrieval"*')
        self.assertEqual(search.sanitize("*** ()"), "")

    def test_bm25_ranked_results_with_context(self):
        with TemporaryDirectory() as folder:
            db_path, _, _ = synthetic_store(Path(folder))
            db = connect(db_path)
            try:
                hits = search.search(db, "feedback", limit=5)
                self.assertEqual(len(hits), 3)
                self.assertEqual(hits, sorted(hits, key=lambda hit: hit["score"]))
                self.assertIn("1.2 Feedback", hits[0]["heading_path"] + hits[1]["heading_path"])
                self.assertEqual(search.search(db, "learner"), search.search(db, "learners"))  # porter stemming
                self.assertEqual(search.search(db, 'NEAR( "unbalanced'), [])
                crossing = search.search(db, "learning session")
                self.assertEqual(crossing[0]["crosses_page"], 1)
            finally:
                db.close()


class ScorerTest(unittest.TestCase):
    def test_cue_rules(self):
        self.assertEqual(scorer.qualifier_check("Practice improves recall.", "Practice may improve recall in some adults (Rowan, 2001)."),
                         [("hedge", "may"), ("hedge", "some"), ("population", "adult")])
        self.assertIn(("negation", "not"), scorer.cues("It doesn't help."))
        self.assertEqual(scorer.citation_key("Rowan et al. (2003)"), ("rowan", "2003"))
        self.assertEqual(scorer.citation_key("Ostrom's (2010)"), ("ostrom", "2010"))

    def test_synthetic_reference_set_against_the_store(self):
        with TemporaryDirectory() as folder:
            db_path, _, _ = synthetic_store(Path(folder))
            db = connect(db_path)
            try:
                result = scorer.run_score(REFERENCE, CANDIDATES, db=db, record=True)
                again = scorer.run_score(REFERENCE, CANDIDATES, db=db, record=True)
                held_out = scorer.run_score(REFERENCE, CANDIDATES, db=db, split="held_out")
            finally:
                db.close()
        metrics = result["metrics"]
        self.assertEqual((metrics["references"], metrics["candidates"], metrics["matched"]), (5, 6, 4))
        self.assertEqual(metrics["span_alignment_rate"], round(5 / 6, 4))
        self.assertEqual(metrics["coverage"], 0.8)
        self.assertEqual(metrics["precision"], round(4 / 6, 4))
        self.assertEqual(metrics["support_rate"], 0.75)  # C3 cites one of R3's two sentences
        self.assertEqual(metrics["qualifier_preservation_strict"], 0.5)  # C3 and C4 drop qualifiers
        self.assertEqual(metrics["attribution_accuracy"], 0.75)  # C3 omits the reported study
        self.assertEqual(result["unaligned_candidates"], ["C5"])
        self.assertEqual(result["unmatched_references"], ["R4"])
        self.assertEqual(result["unmatched_candidates"], ["C5", "C6"])
        self.assertEqual(result["run"]["status"], "ran")
        self.assertEqual(again["run"], {"run_id": result["run"]["run_id"], "status": "skipped",
                                        "reproduces_stored_metrics": True})
        self.assertEqual((held_out["metrics"]["references"], held_out["metrics"]["coverage"]), (3, 1.0))

    def test_inline_sentences_and_legacy_candidates(self):
        with TemporaryDirectory() as folder:
            reference = Path(folder) / "ref.json"
            reference.write_text(json.dumps({
                "schema": scorer.REFERENCE_SCHEMA, "sentences": {"S1": "Some children may read early (Pell, 2012).",
                                                                 "S2": "The authors recommend more reading."},
                "items": [{"id": "R1", "claim": "Some children may read early.", "support": ["S1"],
                           "attribution": {"type": "reported", "citations": ["Pell, 2012"]}},
                          {"id": "R2", "claim": "More reading is recommended.", "support": ["S2"]}]}), encoding="utf-8")
            legacy = Path(folder) / "legacy.json"
            legacy.write_text(json.dumps([
                {"claim": "Children read early.", "sources": [{"quote": "Some children may read early (Pell, 2012)."}],
                 "attribution": ["Pell, 2012"]},
                {"claim": "The authors recommend more reading.", "sources": [{"quote": "recommend more reading"}],
                 "attribution": []}]), encoding="utf-8")
            result = scorer.run_score(reference, legacy)
        self.assertEqual(result["sentence_source"], "reference_file")
        self.assertEqual(result["metrics"]["matched"], 2)
        self.assertEqual(result["metrics"]["qualifier_preservation_strict"], 0.5)
        self.assertEqual(result["metrics"]["attribution_accuracy"], 1.0)


class CliTest(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            main(list(argv))
        return json.loads(out.getvalue())

    def test_query_align_score_runs_and_summary(self):
        with TemporaryDirectory() as folder:
            db_path, _, _ = synthetic_store(Path(folder))
            db = str(db_path)
            hits = self.run_cli("query", "--db", db, "rereading quizzes")
            self.assertEqual(len(hits), 1)
            aligned = self.run_cli("align", "--db", db, "--candidates", str(CANDIDATES))
            self.assertEqual((aligned["candidates"], aligned["aligned"]), (6, 5))
            scored = self.run_cli("score", "--db", db, "--reference", str(REFERENCE), "--candidates", str(CANDIDATES),
                                  "--record", "--metrics-only")
            self.assertEqual(scored["metrics"]["matched"], 4)
            self.assertEqual(len(scored["reference_sha256"]), 64)
            self.assertEqual(self.run_cli("runs", "--db", db)[-1]["stage"], "score")
            self.assertEqual(self.run_cli("summary", "--db", db)["sentences"], 8)
            with self.assertRaises(SystemExit):
                main(["query", "--db", str(Path(folder) / "missing.sqlite"), "x"])


if __name__ == "__main__":
    unittest.main()
