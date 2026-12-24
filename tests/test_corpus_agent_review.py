"""Agent review of R3 concepts (D-074) on a synthetic store."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import agent_review as A
from corpus import concept_review as R
from tests.test_corpus_concept_review import make_store

CHECKED = {"d1", "d2", "d4"}  # d3 (c1's second quote) was not placed on its PDF page


class AgentReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "store.sqlite"
        make_store(self.path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        R.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def verdict(self, **over):
        return {"concept_id": "c1", "revision": "rev1", "decision": "accept", "rationale": "Defines it.",
                "quotes": {"d1": "accept"}, **over}

    def test_packs_give_each_quote_its_page_check_and_context(self):
        packs = A.export(self.db, {"highlights": [{"definitionIds": sorted(CHECKED)}]}, Path(self.tmp.name), 10)
        concepts = json.loads(packs[0].read_text(encoding="utf-8"))["concepts"]
        self.assertEqual([c["label"] for c in concepts], ["negative transfer", "interference"])
        first = concepts[0]["quotes"]
        self.assertEqual([(q["quote_id"], q["page_checked"]) for q in first], [("d1", True), ("d3", False)])
        self.assertIn("text here", first[0]["after"])

    def test_an_accepted_verdict_is_recorded_as_agent_for_every_member_of_the_quote(self):
        ready, problems = A.check(self.db, [self.verdict()], CHECKED)
        self.assertEqual(problems, [])
        log = A.record(self.db, ready, Path(self.tmp.name) / "log.json")
        self.assertEqual(A.readback(self.db, log)["wrong"], [])
        rows = self.db.execute("SELECT target_id, reviewer FROM decisions ORDER BY target_id").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("c1", "agent"), ("d1", "agent"), ("d2", "agent")])

    def test_an_unchecked_quote_cannot_be_accepted(self):
        _, problems = A.check(self.db, [self.verdict(quotes={"d3": "accept"})], CHECKED)
        self.assertIn("not page-checked", problems[0])

    def test_rejecting_needs_a_reason_and_every_decision_a_rationale(self):
        _, problems = A.check(self.db, [self.verdict(decision="reject", quotes={}),
                                        self.verdict(concept_id="c2", revision="rev2", rationale=" ", quotes={})],
                              CHECKED)
        self.assertEqual(len(problems), 2)
        ready, problems = A.check(self.db, [self.verdict(decision="reject", reason="too_generic", quotes={})], CHECKED)
        self.assertEqual((len(ready), problems), (1, []))

    def test_the_owners_decisions_are_left_alone(self):
        members = {m["definition_id"]: ("reject", m["revision"]) for m in R.grouped_definitions(self.db, "c1")[0]["members"]}
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="defer", definitions={}, reviewer="owner")
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision=None, definitions=members, reviewer="owner")
        ready, problems = A.check(self.db, [self.verdict(quotes={"d1": "accept"}),
                                            self.verdict(concept_id="c2", revision="rev2", quotes={})], CHECKED)
        self.assertEqual(problems[0], "negative transfer: accept without an accepted quote")  # d1 owner-rejected
        self.assertIn("no longer open", problems[1])  # c2, deferred by the owner
        self.assertEqual(ready, [])

    def test_a_changed_concept_is_refused(self):
        _, problems = A.check(self.db, [self.verdict(revision="old")], CHECKED)
        self.assertIn("changed since", problems[0])


    def test_a_merge_verdict_is_checked_and_recorded_with_its_kept_concept(self):
        (m,) = R.merge_queue(self.db)  # only the "same" pair c1/c2 is queued
        packs = A.export_merges(self.db, Path(self.tmp.name) / "m", 30)
        item = json.loads(packs[0].read_text(encoding="utf-8"))["merges"][0]
        self.assertEqual((item["a"]["label"], item["b"]["label"]), ("negative transfer", "interference"))
        base = {"merge_id": m["merge_id"], "revision": m["revision"], "decision": "merge", "rationale": "Same."}
        _, problems = A.check_merges(self.db, [{**base, "keep": "c3"}, {**base, "rationale": ""},
                                              {**base, "revision": "old", "keep": "c1"}])
        self.assertEqual(len(problems), 3)
        ready, problems = A.check_merges(self.db, [{**base, "keep": "c1"}])
        log = A.record_merges(self.db, ready, Path(self.tmp.name) / "log.json")
        self.assertEqual(A.readback_merges(self.db, log)["wrong"], [])
        row = self.db.execute("SELECT reviewer, detail_json FROM decisions WHERE target_kind='concept_merge'").fetchone()
        self.assertEqual((row[0], json.loads(row[1])["keep"]), ("agent", "c1"))
        _, problems = A.check_merges(self.db, [{**base, "keep": "c1"}])
        self.assertIn("no longer open", problems[0])


if __name__ == "__main__":
    unittest.main()
