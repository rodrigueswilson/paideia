"""Page joins at unit build (D-071) and the migration of stored spans, on synthetic Docling documents."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_review as R
from corpus import concept_verify as V
from corpus import page_breaks as P
from corpus import retrieval, store, structure
from corpus import unit_migration as M

HAS_CORE = importlib.util.find_spec("docling_core") is not None

SENTENCE_P1 = "Cognates are words that look alike across languages. Another group of similar words are false cognates,"
KEYWORDS = "Vocabulary; cognates; false cognates"
SENTENCE_P2 = "otherwise called interlingual homographs. They are only formally similar, and their meanings differ."
CONTACT = "CONTACT A. Author author@example.org"
LICENCE = ("This is an Open Access article distributed under the terms of a Creative Commons licence, which permits "
           "re-use, distribution and reproduction in any medium, provided the original work is cited.")
NEXT = "Psycholinguistic experiments on vocabulary learning show that cognates are learned faster than other words."
QUOTE = "Another group of similar words are false cognates, otherwise called interlingual homographs."


def document(between_body: str | None = None, fused: bool = True, narrow_continuation: bool = False):
    """Page 1: a heading, the sentence's first part, a contact line and a licence at the foot, a keyword sidebar.
    Page 2: the sentence goes on (fused with the last keyword line when ``fused``), then a paragraph."""
    from docling_core.types.doc import (BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem,
                                        Size)

    def prov(page, l, t, r, b, start, end):
        return ProvenanceItem(page_no=page, bbox=BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.BOTTOMLEFT),
                              charspan=(start, end))

    doc = DoclingDocument(name="synthetic")
    for page in (1, 2):
        doc.add_page(page_no=page, size=Size(width=600, height=800))
    doc.add_heading("Introduction", level=1, prov=prov(1, 50, 760, 300, 740, 0, 12))
    doc.add_text(DocItemLabel.TEXT, SENTENCE_P1, prov=prov(1, 50, 700, 450, 600, 0, len(SENTENCE_P1)))
    if between_body:
        doc.add_text(DocItemLabel.TEXT, between_body, prov=prov(1, 50, 590, 450, 500, 0, len(between_body)))
    doc.add_text(DocItemLabel.TEXT, CONTACT, prov=prov(1, 50, 90, 250, 80, 0, len(CONTACT)))
    doc.add_text(DocItemLabel.TEXT, LICENCE, prov=prov(1, 50, 70, 450, 40, 0, len(LICENCE)))
    doc.add_heading("KEYWORDS", level=2, prov=prov(1, 460, 780, 550, 770, 0, 8))
    right = 300 if narrow_continuation else 450
    if fused:
        text = f"{KEYWORDS} {SENTENCE_P2}"
        item = doc.add_text(DocItemLabel.TEXT, text, prov=prov(1, 460, 760, 550, 740, 0, len(KEYWORDS)))
        item.prov.append(prov(2, 50, 780, right, 700, len(KEYWORDS) + 1, len(text)))
    else:
        doc.add_text(DocItemLabel.TEXT, KEYWORDS, prov=prov(1, 460, 760, 550, 740, 0, len(KEYWORDS)))
        doc.add_text(DocItemLabel.TEXT, SENTENCE_P2, prov=prov(2, 50, 780, right, 700, 0, len(SENTENCE_P2)))
    doc.add_text(DocItemLabel.TEXT, NEXT, prov=prov(2, 50, 690, 450, 600, 0, len(NEXT)))
    return doc


class Store:
    """A retrieval store holding one synthetic document, its nodes, zones and units."""

    def __init__(self, tmp, doc, page_joins: bool):
        self.doc = doc
        self.db = store.connect(Path(tmp) / "s.sqlite")
        self.db.row_factory = sqlite3.Row
        retrieval.ensure_schema(self.db)
        V.ensure_schema(self.db)
        R.ensure_schema(self.db)
        db = self.db
        with db:
            db.execute("INSERT INTO documents VALUES ('doc1','pdf',1,9,NULL,NULL,'now')")
            db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                          docling_json_sha256, created_at) VALUES ('x1','doc1','docling','converted','{}','h','now')""")
            db.execute("""INSERT INTO source_meta (document_id, zotero_item_key, title, year, item_type)
                          VALUES ('doc1','SRC00001','T',2017,'journalArticle')""")
            structure.store_nodes(db, "x1", structure.node_rows(doc, "x1"))
            retrieval.run_zones(db, "x1", dict(retrieval.ZONE_PARAMS))
            self.units(page_joins)

    def load(self, db, extraction_id):
        return self.doc.model_copy(deep=True)

    def units(self, page_joins: bool):
        return retrieval.run_units(self.load)(self.db, "x1", {**retrieval.UNIT_PARAMS, "page_joins": page_joins})

    def texts(self):
        return [r[0] for r in self.db.execute("SELECT text FROM units WHERE kind='chunk' ORDER BY ordinal")]


@unittest.skipUnless(HAS_CORE, "docling-core is not installed")
class PageJoinUnitsTest(unittest.TestCase):
    def setUp(self):
        P.clear_cache()
        self.tmp = TemporaryDirectory()

    def tearDown(self):
        if hasattr(self, "s"):
            self.s.db.close()
        self.tmp.cleanup()

    def test_sentence_stays_together_and_page_material_follows(self):
        self.s = Store(self.tmp.name, document(), page_joins=False)
        before = "\n".join(self.s.texts())
        self.assertNotIn("false cognates,\notherwise called", before)  # Docling's order splits the sentence
        with self.s.db:
            summary = self.s.units(True)
        self.assertEqual((summary["page_joins"], summary["page_joins_split"], summary["page_joins_one_unit"]), (1, 1, 1))
        joined = "\n".join(self.s.texts())
        self.assertIn("false cognates,\notherwise called interlingual homographs.", joined)
        # the page's notes, licence and keyword box follow the sentence's paragraph, the next paragraph after them
        order = [joined.index(t) for t in (SENTENCE_P1, SENTENCE_P2, CONTACT, LICENCE, KEYWORDS, NEXT)]
        self.assertEqual(order, sorted(order))
        # the fused node is split at its page boundary: two exact spans of the same node
        spans = [s for r in self.s.db.execute("SELECT node_ids_json FROM units") for s in json.loads(r[0])]
        fused = self.s.db.execute("SELECT node_id, text FROM nodes WHERE text LIKE 'Vocabulary;%'").fetchone()
        parts = sorted((s["start"], s["end"]) for s in spans if s["node_id"] == fused[0])
        self.assertEqual(parts, [(0, len(KEYWORDS)), (len(KEYWORDS) + 1, len(fused[1]))])
        self.assertEqual(fused[1][parts[1][0]:], SENTENCE_P2)
        # nodes stay verbatim, and the locators keep Docling's own provenance
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM nodes WHERE text=?",
                                           (f"{KEYWORDS} {SENTENCE_P2}",)).fetchone()[0], 1)

    def test_join_unfused_sentence(self):
        self.s = Store(self.tmp.name, document(fused=False), page_joins=True)
        self.assertIn("false cognates,\notherwise called", "\n".join(self.s.texts()))

    def test_body_text_between_keeps_docling_order(self):
        paragraph = ("A second paragraph of the page follows here in the same column, long enough to be body text and "
                     "not a note, ending with a full stop.")
        self.s = Store(self.tmp.name, document(between_body=paragraph), page_joins=True)
        summary = self.s.units(True)
        self.assertEqual(summary["page_joins"], 0)
        self.assertEqual(summary["page_joins_kept"], {"body text between": 1})
        self.assertNotIn("false cognates,\notherwise called", "\n".join(self.s.texts()))

    def test_other_column_keeps_docling_order(self):
        self.s = Store(self.tmp.name, document(narrow_continuation=True), page_joins=True)
        summary = self.s.units(True)
        self.assertEqual((summary["page_joins"], summary["page_joins_kept"]), (0, {"other column": 1}))

    def test_migration_moves_spans_and_reports_decisions(self):
        self.s = Store(self.tmp.name, document(), page_joins=False)
        db = self.s.db
        old = {r[0]: r[1] for r in db.execute("SELECT unit_id, text FROM units")}
        # an owner quote across the page join (D-070), with its end in another unit
        found = P.across(db, "x1", QUOTE)
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertIsNotNone(f["end_unit_id"])
        evidence_unit = next(u for u, t in old.items() if NEXT in t)
        at = old[evidence_unit].index("vocabulary learning")
        with db:
            db.execute("""INSERT INTO concepts (concept_id, pref_label, norm_key, origin, status, revision, created_at)
                          VALUES ('c1','false cognates','false cognate','agent','candidate','rev1','now')""")
            db.execute("""INSERT INTO concept_definitions VALUES ('d1','c1','rev1',?,?,?,?,'defines','owner',NULL,
                          'candidate','run')""", (f["unit_id"], f["char_start"], f["char_end"], f["quote"]))
            db.execute("INSERT INTO concept_definition_ends VALUES ('d1',?,?)", (f["end_unit_id"], f["end_char"]))
            db.execute("""INSERT INTO concept_evidence VALUES ('e1','c1',?,?,?,'vocabulary learning','mentions',NULL)""",
                       (evidence_unit, at, at + len("vocabulary learning")))
            revision = R.current_revision(db, "concept_definition", "d1")
            R.decide(db, kind="concept_definition", target_id="d1", revision=revision, decision="accept",
                     reviewer="owner", at="2026-12-20T00:00:00+00:00")
        db.isolation_level = None
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        report = M.migrate(db, self.s.load, {})
        db.execute("COMMIT")
        P.clear_cache()
        self.assertEqual(report["foreign_key_violations"], 0)
        self.assertEqual(report["spans"]["definitions"]["moved"], 1)
        self.assertEqual(report["spans"]["definitions"]["lost"], [])
        self.assertEqual(report["spans"]["evidence"]["lost"], [])
        # the quote is now within one unit: no end row, and it stands for the same sentence
        self.assertIsNone(P.definition_end(db, "d1"))
        unit_id, start, end, quote = db.execute(
            "SELECT unit_id, char_start, char_end, quote FROM concept_definitions WHERE definition_id='d1'").fetchone()
        self.assertEqual(quote, QUOTE)  # the stored quote is kept as it was
        self.assertEqual(" ".join(P.span_quote(db, unit_id, start, end)[0].split()), QUOTE)
        e_unit, e_start, e_end = db.execute("SELECT unit_id, char_start, char_end FROM concept_evidence").fetchone()
        self.assertEqual(db.execute("SELECT text FROM units WHERE unit_id=?", (e_unit,)).fetchone()[0][e_start:e_end],
                         "vocabulary learning")
        # the decision is never rewritten: it no longer matches the moved definition and is reported
        self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 1)
        row = next(r for r in report["decisions"] if r["target_id"] == "d1")
        self.assertEqual(row["status"], "no longer matches: shows as candidate again")
        self.assertNotEqual(R.current_revision(db, "concept_definition", "d1"), revision)
        # a units run at the new version is recorded, so a later build reuses it
        run = db.execute("SELECT summary_json FROM runs WHERE stage='units' ORDER BY rowid DESC").fetchone()
        self.assertEqual(json.loads(run[0])["migration"], "D-071")
        check = M.verify(db)
        self.assertEqual((check["mismatched"], check["foreign_key_violations"]),
                         ({"definitions": 0, "evidence": 0, "proposals": 0}, 0))

    def test_migration_carries_decisions_over_when_asked(self):
        self.s = Store(self.tmp.name, document(), page_joins=False)
        db = self.s.db
        f = P.across(db, "x1", QUOTE)[0]
        with db:
            db.execute("""INSERT INTO concepts (concept_id, pref_label, norm_key, origin, status, revision, created_at)
                          VALUES ('c1','false cognates','false cognate','agent','candidate','rev1','now')""")
            db.execute("""INSERT INTO concept_definitions VALUES ('d1','c1','rev1',?,?,?,?,'defines','owner',NULL,
                          'candidate','run')""", (f["unit_id"], f["char_start"], f["char_end"], f["quote"]))
            db.execute("INSERT INTO concept_definition_ends VALUES ('d1',?,?)", (f["end_unit_id"], f["end_char"]))
            revision = R.current_revision(db, "concept_definition", "d1")
            decision_id = R.decide(db, kind="concept_definition", target_id="d1", revision=revision,
                                   decision="accept", reviewer="owner", at="2026-12-20T00:00:00+00:00")
        before = [tuple(r) for r in db.execute("SELECT * FROM decisions")]
        db.isolation_level = None
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        report = M.migrate(db, self.s.load, {}, carry_decisions=True)
        db.execute("COMMIT")
        P.clear_cache()
        row = next(r for r in report["decisions"] if r["target_id"] == "d1")
        self.assertEqual(row["status"], "carried over to the moved definition")
        self.assertEqual([tuple(r) for r in db.execute("SELECT * FROM decisions")], before)  # never rewritten
        new_revision = R.current_revision(db, "concept_definition", "d1")
        carry = db.execute("SELECT decision_id, from_revision, to_revision, reason FROM decision_carryovers").fetchall()
        self.assertEqual([tuple(c) for c in carry], [(decision_id, revision, new_revision, M.CARRY_REASON)])
        group = R.grouped_definitions(db, "c1")[0]
        self.assertEqual((group["status"], group["carried"]), ("accepted", [M.CARRY_REASON]))
        # deciding the same again on the new revision is a repeat, not a new row
        self.assertTrue(R.repeats(db, "concept_definition", "d1", new_revision, "accept"))

    def test_migration_rolls_back_cleanly_when_nothing_changes(self):
        self.s = Store(self.tmp.name, document(fused=False), page_joins=True)
        db = self.s.db
        ids = sorted(r[0] for r in db.execute("SELECT unit_id FROM units"))
        db.isolation_level = None
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        report = M.migrate(db, self.s.load, {})
        db.execute("ROLLBACK")
        self.assertEqual(sum(e["removed"] + e["added"] for e in report["extractions"]), 0)
        self.assertEqual(sorted(r[0] for r in db.execute("SELECT unit_id FROM units")), ids)


class CarryOverStateTest(unittest.TestCase):
    def test_carry_over_chain_and_its_limits(self):
        decision = {"revision": "r1", "decision": "accept"}
        R._attach_carried(decision, [("r2", "r3", "second rebuild"), ("r1", "r2", "first rebuild"),
                                     ("rx", "r4", "another decision's")])
        self.assertEqual(decision["revisions"], {"r1", "r2", "r3"})
        self.assertEqual(R.state(decision, "r3"), "accepted")
        self.assertEqual(R.carried(decision, "r3"), ["first rebuild", "second rebuild"])
        self.assertEqual(R.carried(decision, "r1"), [])
        self.assertEqual(R.state(decision, "r4"), "candidate")  # not reached from this decision's revision
        self.assertEqual(R.state({"revision": "r1", "decision": "reject"}, "r1"), "rejected")  # no carry-overs


class BoundaryPartTest(unittest.TestCase):
    def test_parts_of_an_item_at_a_chunk_edge(self):
        text = "Psycholinguistic experiments on vocabulary learning methods demonstrate that cognates help."
        self.assertEqual(retrieval._boundary_part("Keywords line\nPsycholinguistic experiments on vocabulary", text),
                         (0, len("Psycholinguistic experiments on vocabulary")))
        self.assertEqual(retrieval._boundary_part("methods demonstrate that cognates help.\nNext item", text),
                         (len(text) - len("methods demonstrate that cognates help."), len(text)))
        self.assertIsNone(retrieval._boundary_part("Keywords\nshort", text))


if __name__ == "__main__":
    unittest.main()
