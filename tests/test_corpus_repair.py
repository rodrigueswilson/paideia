"""Character-span repair, store upgrade, quote alignment and dependency pins. Synthetic only; no Docling needed."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from corpus import convert, scorer, sentences
from corpus.store import SCHEMA_VERSION, connect
from fixtures.corpus_synthetic import synthetic_book_pdf

# A paragraph merged across a page break. The merged text has lost the wrap
# hyphen and the following space ("learn- ing" became "learning"), but the spans
# still count both, as Docling 2.150.1 reports them.
MERGED = ("Spaced practice helps learners remember. Short sessions beat long ones. "
          "Retrieval makes the learning stick for weeks. It also shows gaps.")
BREAK = MERGED.index("ing stick")  # page 2 begins inside the word "learning"
PAGE_ONE = MERGED[:BREAK] + "-\n12"  # the page's PDF text keeps the hyphen and adds a folio
PAGE_TWO = "Chapter 3\n" + MERGED[BREAK:]


def merged_node(spans):
    return {"node_id": "n", "ordinal": 0, "kind": "text", "label": "text", "is_furniture": 0,
            "text": MERGED, "page_first": 1, "page_last": 2, "pages_json": "[1, 2]",
            "boxes_json": json.dumps([{"page": page, "bbox": {}, "charspan": [start, end]}
                                      for start, end, page in spans])}


OVERRUN = [(0, BREAK + 1, 1), (BREAK + 2, len(MERGED) + 2, 2)]


class SpanRepairTest(unittest.TestCase):
    def pages(self, rows):
        return [(row["text"][:20], json.loads(row["pages_json"]), row["page_basis"]) for row in rows]

    def test_overrunning_spans_are_repaired_when_page_text_confirms_them(self):
        rows = sentences.sentence_rows([merged_node(OVERRUN)], "x", page_texts={1: PAGE_ONE, 2: PAGE_TWO})
        self.assertEqual(self.pages(rows), [("Spaced practice help", [1], "charspan_repaired"),
                                            ("Short sessions beat ", [1], "charspan_repaired"),
                                            ("Retrieval makes the ", [1, 2], "charspan_repaired"),
                                            ("It also shows gaps.", [2], "charspan_repaired")])

    def test_without_page_text_the_node_range_is_kept(self):
        rows = sentences.sentence_rows([merged_node(OVERRUN)], "x")
        self.assertEqual({basis for _, _, basis in self.pages(rows)}, {"node_range"})
        self.assertTrue(all(pages == [1, 2] for _, pages, _ in self.pages(rows)))

    def test_page_text_that_contradicts_the_repair_is_refused(self):
        rows = sentences.sentence_rows([merged_node(OVERRUN)], "x", page_texts={1: PAGE_TWO, 2: PAGE_ONE})
        self.assertEqual({basis for _, _, basis in self.pages(rows)}, {"node_range"})

    def test_valid_spans_are_used_as_given(self):
        spans = [(0, BREAK, 1), (BREAK, len(MERGED), 2)]
        rows = sentences.sentence_rows([merged_node(spans)], "x", page_texts={1: "unrelated", 2: "unrelated"})
        self.assertEqual({basis for _, _, basis in self.pages(rows)}, {"charspan"})

    def test_repairs_that_differ_only_within_a_page_agree(self):
        third = MERGED.index("It also")
        spans = [(0, BREAK + 1, 1), (BREAK + 2, third, 2), (third + 1, len(MERGED) + 2, 2)]
        rows = sentences.sentence_rows([merged_node(spans)], "x", page_texts={1: PAGE_ONE, 2: PAGE_TWO})
        self.assertEqual([pages for _, pages, _ in self.pages(rows)], [[1], [1], [1, 2], [2]])


class StoreUpgradeTest(unittest.TestCase):
    def test_version_1_store_is_upgraded_and_keeps_its_rows(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "old.sqlite"
            connect(path).close()
            raw = sqlite3.connect(path)  # foreign keys off: one bare sentence row is enough here
            raw.execute("UPDATE meta SET value='1' WHERE key='schema_version'")
            raw.execute("""INSERT INTO sentences VALUES ('s', 'e', 0, 'n', 0, 'n', 5, '["n"]', 'Text.',
                           1, 1, '[1]', 'charspan', 0, 0)""")
            raw.commit()
            raw.close()
            db = connect(path)
            try:
                self.assertEqual(tuple(db.execute("SELECT sentence_id, text, page_basis FROM sentences").fetchone()),
                                 ("s", "Text.", "charspan"))
                self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0],
                                 str(SCHEMA_VERSION))
                ddl = db.execute("SELECT sql FROM sqlite_master WHERE name='sentences'").fetchone()[0]
                self.assertIn("charspan_repaired", ddl)
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='idx_sentences_node'").fetchone())
            finally:
                db.close()

    def test_unknown_versions_are_refused(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "future.sqlite"
            connect(path).close()
            raw = sqlite3.connect(path)
            raw.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
            raw.commit()
            raw.close()
            with self.assertRaises(ValueError):
                connect(path)


class TypographicAlignmentTest(unittest.TestCase):
    INDEX = scorer.SentenceIndex.from_mapping({
        "s1": 'A child might hear his father ask, "Want to go outside?" and respond.',
        "s2": "Learners acquire prototypes, or very good examples, of each category.",
        "s3": "Short."})

    def test_quote_and_spacing_differences_from_another_extraction_still_align(self):
        found, mode = self.INDEX.align({"quote": "his father ask, 'Want to go outside?' and respond"})
        self.assertEqual((found, mode), (["s1"], "typographic"))
        found, mode = self.INDEX.align({"quote": "acquire prototypes , or very good examples , of each"})
        self.assertEqual((found, mode), (["s2"], "typographic"))

    def test_exact_matches_keep_their_mode_and_short_quotes_are_not_folded(self):
        self.assertEqual(self.INDEX.align({"quote": "or very good examples"}), (["s2"], "exact"))
        self.assertEqual(self.INDEX.align({"quote": "Sho rt."}), ([], "not_found"))

    def test_sentence_bound_spans_fold_too(self):
        self.assertEqual(self.INDEX.align({"sentence_id": "s1", "quote": "ask, 'Want to go outside?'"}),
                         (["s1"], "sentence_typographic"))


class DependencyPinTest(unittest.TestCase):
    def test_constraints_parse_and_drift_lists_missing_and_changed_packages(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "constraints.txt"
            path.write_text("# comment\nDocling_Core==2.1  # trailing\npkg==1\n", encoding="utf-8")
            pins = convert.pinned_dependencies(path)
        self.assertEqual(pins, {"docling-core": "2.1", "pkg": "1"})
        self.assertEqual(convert.dependency_drift({"docling-core": "2.2", "pkg": "1", "new": "0.1"}, pins),
                         {"docling-core": ["2.2", "2.1"], "new": ["0.1", None]})

    def test_repository_constraints_cover_docling(self):
        self.assertEqual(convert.pinned_dependencies()["docling"], convert.PINNED_DOCLING)

    def test_requirements_name_the_same_docling(self):
        """`source_ingest` reads requirements-docling.txt; both files must name one version."""
        lines = (convert.CONSTRAINTS.parent / "requirements-docling.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line.strip() for line in lines if line.strip().startswith("docling==")],
                         [f"docling=={convert.PINNED_DOCLING}"])

    def test_real_pinned_conversion_refuses_dependency_drift(self):
        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            db = connect(Path(folder) / "c.sqlite")
            try:
                with patch("corpus.convert.importlib.metadata.version", return_value=convert.PINNED_DOCLING), \
                     patch("corpus.convert.dependency_versions", return_value={"docling-core": "0.0.1"}), \
                     patch("corpus.convert.docling_converter", side_effect=AssertionError("must not convert")):
                    with self.assertRaisesRegex(ValueError, "docling-core 0.0.1"):
                        convert.convert(db, pdf, "doc")
            finally:
                db.close()


class ScoreRunReuseTest(unittest.TestCase):
    def test_each_candidate_file_reuses_its_own_run(self):
        from test_corpus import CANDIDATES, REFERENCE, synthetic_store

        with TemporaryDirectory() as folder:
            db_path, _, _ = synthetic_store(Path(folder))
            other = Path(folder) / "other-candidates.json"
            data = json.loads(CANDIDATES.read_text(encoding="utf-8"))
            data["candidates"] = data["candidates"][:2]
            other.write_text(json.dumps(data), encoding="utf-8")
            db = connect(db_path)
            try:
                first = scorer.run_score(REFERENCE, CANDIDATES, db=db, record=True)
                scorer.run_score(REFERENCE, other, db=db, record=True)
                again = scorer.run_score(REFERENCE, CANDIDATES, db=db, record=True)
            finally:
                db.close()
        self.assertEqual(again["run"], {"run_id": first["run"]["run_id"], "status": "skipped",
                                        "reproduces_stored_metrics": True})



class RunningHeadJoinTest(unittest.TestCase):
    """Docling 2.154.0 may end a page-crossing paragraph at the new page's running head."""

    @staticmethod
    def node(text, first, last, furniture=False):
        return {"is_furniture": int(furniture), "kind": "text", "label": "page_header" if furniture else "text",
                "text": text, "page_first": first, "page_last": last}

    def chain_texts(self, nodes, **params):
        return [[n["text"] for n in chain] for chain in sentences.chains(nodes, {**sentences.DEFAULT_PARAMS, **params})]

    def test_joins_across_furniture_on_the_same_page(self):
        nodes = [self.node("Structures that would give rise to simi-", 5, 6), self.node("34", 6, 6, furniture=True),
                 self.node("lar forms of myth.", 6, 6)]
        self.assertEqual(self.chain_texts(nodes), [["Structures that would give rise to simi-", "lar forms of myth."]])
        self.assertEqual(len(self.chain_texts(nodes, join_across_running_heads=False)), 2)

    def test_needs_a_paragraph_already_crossing_the_page(self):
        nodes = [self.node("A paragraph on one page ends with", 6, 6), self.node("34", 6, 6, furniture=True),
                 self.node("words on the same page.", 6, 6)]
        self.assertEqual(len(self.chain_texts(nodes)), 2)

    def test_needs_furniture_between(self):
        nodes = [self.node("Structures that would give rise to simi-", 5, 6), self.node("lar forms of myth.", 6, 6)]
        self.assertEqual(len(self.chain_texts(nodes)), 2)

    def test_needs_an_open_ending(self):
        nodes = [self.node("A complete sentence that crosses the page.", 5, 6), self.node("34", 6, 6, furniture=True),
                 self.node("lower case start here.", 6, 6)]
        self.assertEqual(len(self.chain_texts(nodes)), 2)


class ClaimSimilarityThresholdTest(unittest.TestCase):
    """Shared sentences decide a pairing; claim similarity only drops claims with almost no shared words."""

    def test_paraphrase_pairs_and_unrelated_claim_does_not(self):
        index = scorer.SentenceIndex.from_mapping({"s1": "Spaced retrieval practice improves long-term recall.",
                                                   "s2": "Sleep consolidates new memories."})
        reference = {"items": [{"id": "R", "split": "tuning", "claim": "Spaced retrieval practice improves recall.",
                                "spans": [{"sentence_id": "s1"}], "attribution": {"type": "own"}}]}

        def matched(claim):
            candidates = {"candidates": [{"id": "C", "claim": claim, "spans": [{"sentence_id": "s1"}],
                                          "attribution": []}]}
            return scorer.score(reference, candidates, index)["metrics"]["matched"]

        paraphrase = "Students retain material better with practice spread across days."  # similarity 0.15
        self.assertLess(scorer.similarity(paraphrase, reference["items"][0]["claim"]), 0.3)
        self.assertEqual(matched(paraphrase), 1)
        self.assertEqual(matched("Teachers grade essays on Fridays."), 0)


if __name__ == "__main__":
    unittest.main()
