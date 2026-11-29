"""Docling upgrade trial tooling: version gate, offline guard, comparison. Synthetic only; no Docling needed."""

from __future__ import annotations

import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from corpus import compare, convert
from corpus.offline import NetworkBlocked, no_network, peak_memory_bytes
from corpus.store import connect
from fixtures.corpus_synthetic import synthetic_book_pdf
from test_corpus import DOCLING_JSON, synthetic_store


class VersionGateTest(unittest.TestCase):
    def test_only_pinned_or_the_named_installed_trial_version(self):
        with patch("corpus.convert.importlib.metadata.version", return_value="2.82.0"):
            self.assertEqual(convert.docling_version(), "2.82.0")
        with patch("corpus.convert.importlib.metadata.version", return_value="2.150.1"):
            with self.assertRaises(ValueError):
                convert.docling_version()
            with self.assertRaises(ValueError):
                convert.docling_version("2.154.0")
            self.assertEqual(convert.docling_version("2.150.1"), "2.150.1")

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
                with patch("corpus.convert.importlib.metadata.version", return_value="2.82.0"):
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


if __name__ == "__main__":
    unittest.main()
