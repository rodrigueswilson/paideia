"""Recorded concept merges, applied (D-075): groups, the kept concept, problems and the reviewed concepts."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_merging as M
from corpus import concept_review as R
from corpus import quote_highlights as H
from tests.test_corpus_concept_review import make_store


class ConceptMergingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        path = Path(self.tmp.name) / "store.sqlite"
        make_store(path)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        R.ensure_schema(self.db)
        # c4 "interference effects": a string alias of c2, and of c1 too (to test a rejected pair inside a group)
        self.db.executescript("""
            INSERT INTO concepts VALUES ('c4', 'interference effects', 'en', NULL, 'interference effects', 'extracted',
                                         'candidate', 'rev4', NULL, NULL, NULL, 'now');
            INSERT INTO concept_aliases VALUES ('a1', 'c4', 'interference effect', 'en', 'alternative', 'agent', 'candidate');
            INSERT INTO concept_merges VALUES ('m3', 'c2', 'c4', 'string', 1.0, 'candidate', 'r'),
                                              ('m4', 'c1', 'c4', 'string', 1.0, 'candidate', 'r');""")
        self.db.commit()
        self.queue = {m["merge_id"]: m for m in R.merge_queue(self.db)}

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def merge(self, merge_id, decision="merge", keep=""):
        m = self.queue[merge_id]
        R.review_merge(self.db, merge_id=merge_id, revision=m["revision"], decision=decision, reviewer="agent",
                       keep=keep, rationale="test")

    def accept(self, concept_id, decision="accept"):
        group = R.grouped_definitions(self.db, concept_id)[0]
        R.review_concept(self.db, concept_id=concept_id, revision=self.db.execute(
            "SELECT revision FROM concepts WHERE concept_id=?", (concept_id,)).fetchone()[0], decision=decision,
            definitions={d["definition_id"]: ("accept", d["revision"]) for d in group["members"]}, reviewer="agent")

    def test_nothing_is_merged_without_a_merge_decision(self):
        res = M.resolve(self.db)
        self.assertEqual((res.groups, res.of("c2")), ([], "c2"))

    def test_a_chain_is_one_group_kept_as_its_accepted_member_whatever_the_votes(self):
        self.accept("c1")
        self.merge("0123456789abcdef", keep="c2")  # c1 = c2, keep c2
        self.merge("m3", keep="c4")  # c2 = c4, keep c4
        res = M.resolve(self.db)
        (group,) = res.groups
        self.assertEqual((group["canonical"], group["merged"]), ("c1", ["c2", "c4"]))
        self.assertEqual({c: res.of(c) for c in ("c1", "c2", "c3", "c4")},
                         {"c1": "c1", "c2": "c1", "c3": "c3", "c4": "c1"})
        self.assertEqual(res.problems, [])
        # the candidate rows are not changed
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concepts").fetchone()[0], 4)

    def test_without_an_accepted_member_the_most_named_keep_wins(self):
        self.merge("0123456789abcdef", keep="c2")
        self.merge("m3", keep="c2")
        self.assertEqual(M.resolve(self.db).groups[0]["canonical"], "c2")

    def test_a_rejected_pair_joined_by_other_merges_is_a_problem(self):
        self.merge("0123456789abcdef", keep="c1")
        self.merge("m3", keep="c2")
        self.merge("m4", decision="reject")
        (problem,) = M.resolve(self.db).problems
        self.assertIn('"negative transfer" and "interference effects"', problem)

    def test_a_changed_concept_falls_out_of_its_group(self):
        self.merge("0123456789abcdef", keep="c1")
        self.merge("m3", keep="c2")
        self.db.execute("UPDATE concepts SET revision='rev4b' WHERE concept_id='c4'")
        res = M.resolve(self.db)
        self.assertEqual((res.of("c4"), res.groups[0]["merged"]), ("c4", ["c2"]))

    def test_reviewed_concepts_fold_in_labels_and_accepted_quotes_of_merged_members(self):
        self.accept("c1")
        self.accept("c2", decision="defer")  # its quote is accepted though the concept is not
        self.merge("0123456789abcdef", keep="c1")
        self.merge("m3", keep="c2")
        (concept,) = M.reviewed(self.db)
        self.assertEqual((concept["label"], concept["other_labels"], concept["merged"]),
                         ("negative transfer", ["interference", "interference effects", "interference effect"],
                          ["c2", "c4"]))
        self.assertEqual([q["from_concept"] for q in concept["quotes"]], ["c1", "c2"])

    def test_highlights_name_the_concept_a_quote_counts_for(self):
        self.merge("0123456789abcdef", keep="c1")
        labels = {q["concept_id"]: q["label"] for q in H.quotes(self.db)}
        self.assertEqual(labels, {"c1": "negative transfer", "c2": "negative transfer"})


if __name__ == "__main__":
    unittest.main()
