"""Docling upgrade trial tooling: version gate, offline guard, comparison. Synthetic only; no Docling needed."""

from __future__ import annotations

import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from corpus import compare, convert, trial
from corpus.offline import NetworkBlocked, no_network, peak_memory_bytes
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf
from test_corpus import DOCLING_JSON, synthetic_store


class VersionGateTest(unittest.TestCase):
    def test_only_pinned_or_the_named_installed_trial_version(self):
        with patch("corpus.convert.importlib.metadata.version", return_value=convert.PINNED_DOCLING):
            self.assertEqual(convert.docling_version(), convert.PINNED_DOCLING)
        with patch("corpus.convert.importlib.metadata.version", return_value="0.0.1"):
            with self.assertRaises(ValueError):
                convert.docling_version()
            with self.assertRaises(ValueError):
                convert.docling_version("2.154.0")
            self.assertEqual(convert.docling_version("0.0.1"), "0.0.1")

    def test_trial_extraction_id_follows_the_shared_formula(self):
        settings = dict(convert.OPTIONS)
        self.assertNotEqual(convert.extraction_for_conversion("d", "2.82.0", settings),
                            convert.extraction_for_conversion("d", "2.150.1", settings))


class OfflineGuardTest(unittest.TestCase):
    def test_blocks_resolution_and_ip_connections_then_restores(self):
        original = socket.getaddrinfo
        with no_network() as attempts:
            with self.assertRaises(NetworkBlocked):
                socket.getaddrinfo("example.org", 443)
            with self.assertRaises(NetworkBlocked):
                socket.create_connection(("127.0.0.1", 9))
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                with self.assertRaises(NetworkBlocked):
                    probe.connect(("127.0.0.1", 9))
            finally:
                probe.close()
        self.assertEqual([attempt["call"] for attempt in attempts], ["getaddrinfo", "create_connection", "connect"])
        self.assertIs(socket.getaddrinfo, original)

    def test_conversion_that_reaches_for_the_network_stores_nothing(self):
        class Leaky:
            def convert(self, path):
                try:
                    socket.getaddrinfo("models.example", 443)
                except NetworkBlocked:
                    pass  # a library that swallows the error must still fail the run
                return SimpleNamespace(status="success", document=SimpleNamespace(export_to_dict=lambda: {}))

        with TemporaryDirectory() as folder:
            pdf = Path(folder) / "synthetic.pdf"
            pdf.write_bytes(synthetic_book_pdf())
            db = connect(Path(folder) / "c.sqlite")
            try:
                with patch("corpus.convert.importlib.metadata.version", return_value=convert.PINNED_DOCLING):
                    with self.assertRaises(NetworkBlocked):
                        convert.convert(db, pdf, "doc", converter=Leaky())
                self.assertEqual(db.execute("SELECT COUNT(*) FROM extractions").fetchone()[0], 0)
            finally:
                db.close()

    def test_peak_memory_is_reported(self):
        value = peak_memory_bytes()
        self.assertTrue(value is None or value > 0)


class CompareTest(unittest.TestCase):
    def test_identical_extractions_agree_and_details_stay_in_a_private_file(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a").mkdir()
            (root / "b").mkdir()
            db_a_path, _, _ = synthetic_store(root / "a")
            db_b_path, _, _ = synthetic_store(root / "b")
            first, second = connect(db_a_path), connect(db_b_path)
            try:
                report = compare.compare(first, second, details=root / "details.json")
                with self.assertRaises(FileExistsError):
                    compare.compare(first, second, details=root / "details.json")
            finally:
                first.close()
                second.close()
            self.assertEqual(report["sentence_agreement"],
                             {"a_found_in_b": 1.0, "b_found_in_a": 1.0, "only_in_a": 0, "only_in_b": 0})
            self.assertEqual(report["a"]["headings"], 3)
            self.assertEqual(report["a"]["sentences_rejoined_across_nodes"], 1)
            self.assertNotIn("Retrieval practice", json.dumps(report))  # report carries no source text
            self.assertEqual(json.loads((root / "details.json").read_text(encoding="utf-8"))["only_in_a"], [])



class ConstraintsWriteTest(unittest.TestCase):
    def test_written_constraints_round_trip_and_are_never_overwritten(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "constraints.txt"
            convert.write_constraints(path, {"docling": "9.9", "docling-core": "1.0"}, captured="2026-01-01")
            self.assertEqual(convert.pinned_dependencies(path), {"docling": "9.9", "docling-core": "1.0"})
            self.assertIn("Docling 9.9", path.read_text(encoding="utf-8").splitlines()[0])
            with self.assertRaises(FileExistsError):
                convert.write_constraints(path, {"docling": "1"}, captured="2026-01-02")


class TrialAnalysisTest(unittest.TestCase):
    def test_difference_categories(self):
        only_a = ["A term , then more.", "He said 'yes' then.", "Y et it moved.", "Gone entirely."]
        only_b = ["A term, then more.", 'He said "yes" then.', "Yet it moved."]
        self.assertEqual(trial.difference_categories(only_a, only_b),
                         {"punctuation_spacing": 1, "quote_marks": 1, "spacing_and_quotes": 0,
                          "other_whitespace": 1, "other": 1})

    def test_identical_stores_agree_on_pages_and_quotes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a").mkdir()
            (root / "b").mkdir()
            first, second = connect(synthetic_store(root / "a")[0]), connect(synthetic_store(root / "b")[0])
            try:
                ea, eb = compare.only_extraction(first), compare.only_extraction(second)
                agreement = trial.page_agreement(first, second, ea, eb)
                self.assertEqual(agreement["matched"], agreement["same"])
                self.assertGreater(agreement["matched"], 0)
                quotes = trial.quote_check(first, second, ea, eb,
                                           Path(__file__).parent / "fixtures" / "corpus_candidates_synthetic.json")
                self.assertEqual(quotes["pinned"], quotes["candidate"])
                self.assertEqual(quotes["same_pages"], quotes["pinned"]["aligned"])
            finally:
                first.close()
                second.close()

    def test_manual_sample_is_reproducible_and_covers_every_source(self):
        pairs = {"S1": [{"pages": [1], "n": index} for index in range(10)],
                 "S2": [{"pages": [2], "n": index} for index in range(10)], "S3": []}
        first = trial.manual_sample(pairs, 5, 7)
        self.assertEqual(first, trial.manual_sample(pairs, 5, 7))
        self.assertEqual(len(first), 5)
        self.assertEqual({row["source"] for row in first}, {"S1", "S2"})
        self.assertTrue(all(row["decision"] is None for row in first))

    def test_tally_counts_decisions_and_rejects_unknown_ones(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manual.json"
            path.write_text(json.dumps({"sample": [{"id": "M01", "decision": "candidate"},
                                                   {"id": "M02", "decision": None}]}), encoding="utf-8")
            self.assertEqual(trial.tally(path), {"sample": 2, "candidate": 1, "pinned": 0, "both": 0,
                                                 "neither": 0, "undecided": 1})
            path.write_text(json.dumps({"sample": [{"id": "M01", "decision": "maybe"}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                trial.tally(path)

    def test_source_list_validation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sources.json"
            for bad in ({"schema": "other", "sources": []},
                        {"schema": trial.SOURCES_SCHEMA, "sources": []},
                        {"schema": trial.SOURCES_SCHEMA, "sources": [{"label": "bad label", "pdf": "x.pdf"}]},
                        {"schema": trial.SOURCES_SCHEMA, "sources": [{"label": "S1"}]}):
                path.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    trial.load_sources(path)
            path.write_text(json.dumps({"schema": trial.SOURCES_SCHEMA, "sources": [
                {"label": "S1", "pdf": "x.pdf", "folio_plans": ["p.json"]}]}), encoding="utf-8")
            source = trial.load_sources(path)[0]
            self.assertEqual(Path(source["pdf"]), (Path(folder) / "x.pdf").resolve())
            arguments = trial.build_arguments(source, Path("db.sqlite"), "2.0")
            self.assertIn("--folio-plan", arguments)
            self.assertEqual(arguments[-2:], ["--docling-trial-version", "2.0"])


if __name__ == "__main__":
    unittest.main()
