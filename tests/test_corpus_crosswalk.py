"""Sentence map between two extractions (corpus.crosswalk). Synthetic only; no Docling needed."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import crosswalk
from corpus.cli import main
from corpus.store import SCHEMA_VERSION, connect


def rows(prefix: str, texts: list[str], pages=None) -> list[dict]:
    pages = pages or [[1]] * len(texts)
    return [{"id": f"{prefix}{n}", "text": text, "pages": page, "key": crosswalk._key(text)}
            for n, (text, page) in enumerate(zip(texts, pages))]


OLD = ["Spaced practice helps learners remember.",
       "Short sessions beat long ones, “most” of the time.",
       "Retrieval makes learning stick. It also shows gaps.",
       "Feedback should come soon.",
       "Sleep consolidates memory.",
       "TABLE 2-1.",
       "Children learn words in context and from repeated exposure over many weeks of play.",
       "Testing is a form of practice."]
NEW = ["Spaced practice helps learners remember.",
       'Short sessions beat long ones, "most" of the time.',
       "Retrieval makes learning stick.", "It also shows gaps.",
       "Feedback should come soon. Sleep consolidates memory.",
       "Children learn words in context and from repeated exposure over many many weeks of play.",
       "A new example line.",
       "Testing is a form of practice."]


class MapExtractionsTest(unittest.TestCase):
    def setUp(self):
        self.groups = crosswalk.map_extractions(rows("o", OLD), rows("n", NEW))

    def test_relations(self):
        self.assertEqual([(g["relation"], g["from"], g["to"]) for g in self.groups], [
            ("identical", ["o0"], ["n0"]),
            ("typographic", ["o1"], ["n1"]),
            ("split", ["o2"], ["n2", "n3"]),
            ("merged", ["o3", "o4"], ["n4"]),
            ("removed", ["o5"], []),
            ("edited", ["o6"], ["n5"]),
            ("added", [], ["n6"]),
            ("identical", ["o7"], ["n7"]),
        ])
        self.assertEqual([g["relation"] for g in self.groups if g["needs_review"]], ["removed", "edited", "added"])

    def test_every_sentence_once(self):
        for side, prefix, texts in (("from", "o", OLD), ("to", "n", NEW)):
            ids = [i for g in self.groups for i in g[side]]
            self.assertEqual(sorted(ids), sorted(f"{prefix}{n}" for n in range(len(texts))))

    def test_page_change_needs_review(self):
        groups = crosswalk.map_extractions(rows("o", OLD[:1]), rows("n", NEW[:1], pages=[[1, 2]]))
        self.assertEqual((groups[0]["relation"], groups[0]["pages_agree"], groups[0]["needs_review"]),
                         ("identical", 0, 1))


def store_with(path: Path, extraction_id: str, texts: list[str]):
    """A store holding only sentence rows (foreign keys off), enough for the map."""
    db = connect(path)
    db.execute("PRAGMA foreign_keys=OFF")
    with db:
        db.execute("INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json, "
                   "docling_json_sha256, docling_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
                   (extraction_id, "doc", "docling", "converted", "{}", "x", b"", "now"))
        db.executemany("INSERT INTO sentences VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(f"{extraction_id}-{n}", extraction_id, n, "node", 0, "node", len(text), "[]", text,
                         1, 1, "[1]", "charspan", 0, 0) for n, text in enumerate(texts)])
    db.close()


class StoredMapTest(unittest.TestCase):
    def test_build_follow_and_reuse(self):
        with TemporaryDirectory() as folder:
            old, new = Path(folder) / "old.sqlite", Path(folder) / "new.sqlite"
            store_with(old, "A", OLD)
            store_with(new, "B", NEW)
            first = self.cli("map-sentences", "--db", str(new), "--from-db", str(old))
            again = self.cli("map-sentences", "--db", str(new), "--from-db", str(old))
            followed = self.cli("follow-sentence", "--db", str(new), "--sentence-id", "A-2", "--to-extraction", "B")
            with closing(sqlite3.connect(old)) as raw:
                untouched = raw.execute("SELECT COUNT(*) FROM sentence_map").fetchone()[0]
        self.assertEqual((first[0]["status"], first[0]["groups"], first[0]["needs_review"]), ("ran", 8, 3))
        self.assertEqual((again[0]["status"], again[0]["run_id"]), ("skipped", first[0]["run_id"]))
        self.assertEqual(followed, {"relation": "split", "to": ["B-2", "B-3"], "group_from": ["A-2"],
                                    "pages_agree": True, "needs_review": False})
        self.assertEqual(untouched, 0)  # the earlier store is only read

    def test_version_2_store_upgrades(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "v2.sqlite"
            connect(path).close()
            with closing(sqlite3.connect(path)) as raw, raw:
                raw.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
                raw.execute("DROP TABLE sentence_map")
            db = connect(path)
            try:
                version = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                db.close()
        self.assertEqual(version, str(SCHEMA_VERSION))
        self.assertIn("sentence_map", tables)

    def cli(self, *args):
        from contextlib import redirect_stdout
        from io import StringIO

        out = StringIO()
        with redirect_stdout(out):
            main(list(args))
        return json.loads(out.getvalue())


if __name__ == "__main__":
    unittest.main()
