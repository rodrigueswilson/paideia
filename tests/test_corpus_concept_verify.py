"""R3 verifying pass (D-065 as amended 2026-12-19) on synthetic data with a scripted model and a fake search."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_verify as V
from corpus import concepts as C

HAS_DOCLING = importlib.util.find_spec("docling_core") is not None and importlib.util.find_spec("docling") is not None


class HelpersTest(unittest.TestCase):
    def test_window_marks_the_span_and_elides_the_rest(self):
        text = "a" * 50 + "TERM" + "b" * 50
        window = V._window(text, 50, 54, 10)
        self.assertEqual(window, "…" + "a" * 10 + "[[TERM]]" + "b" * 10 + "…")

    def test_share_ci_is_close_to_the_first_report(self):
        for k, low, high in ((46, 0.36, 0.56), (24, 0.16, 0.33), (8, 0.03, 0.14)):
            share, lo, hi = V.share_ci(k, 100)
            self.assertEqual(share, k / 100)
            self.assertLessEqual(abs(lo - low), 0.011)
            self.assertLessEqual(abs(hi - high), 0.011)
        self.assertEqual(V.share_ci(3, 10), V.share_ci(3, 10))

    def test_split_sample_is_seeded_disjoint_and_excludes(self):
        ids = [f"c{i}" for i in range(50)]
        one = V.split_sample(ids, seed=7, tuning=10, held_out=20, exclude=["c0", "c1"])
        self.assertEqual(one, V.split_sample(ids, seed=7, tuning=10, held_out=20, exclude=["c0", "c1"]))
        self.assertFalse(set(one["tuning"]) & set(one["held_out"]))
        self.assertFalse({"c0", "c1"} & set(one["tuning"] + one["held_out"]))
        self.assertEqual((len(one["tuning"]), len(one["held_out"])), (10, 20))


class AlignmentRulesTest(unittest.TestCase):
    """Version 2 checks (2026-12-19): term by stem, longer concept, tidied quotes."""

    def test_term_matches_by_stem_but_not_by_a_short_shared_opening(self):
        self.assertTrue(V.term_in_quote(["epenthesis"], "An epenthetic vowel is inserted before the cluster."))
        self.assertTrue(V.term_in_quote(["vowel epenthesis"], "the epenthetic vowel breaks the cluster"))
        self.assertTrue(V.term_in_quote(["L2"], "The term second language (L2) refers to any later language."))
        self.assertFalse(V.term_in_quote(["transfer"], "The transition between stages is gradual."))
        self.assertFalse(V.term_in_quote(["voicing"], "Stops differ in place of articulation."))

    def test_first_mention_inside_a_longer_concept_is_flagged(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE concepts (pref_label TEXT, origin TEXT)")
        db.executemany("INSERT INTO concepts VALUES (?,?)", [("voicing", "extracted"), ("voicing change", "extracted"),
                                                              ("second language (L2)", "extracted"),
                                                              ("voicing contrast", "agent")])
        quote = "The notion of voicing change refers to a consonant with a voicing feature unlike the target."
        self.assertEqual(V.defines_longer_term(db, "voicing", quote), "voicing change")
        self.assertIsNone(V.defines_longer_term(db, "voicing", "Voicing is the vibration of the vocal folds."))
        # agent concepts (D-067) do not change the local pipeline's checks
        self.assertIsNone(V.defines_longer_term(db, "voicing", "A voicing contrast separates /p/ from /b/."))
        self.assertIsNone(V.defines_longer_term(db, "L2", "The term second language (L2) refers to any later language."))

    def test_tidied_quote_aligns_by_its_opening_only(self):
        shown = ('The terms "forward transfer" and "reverse transfer" are conventional (see Gass, 1996). '
                 'Forward transfer is the influence of an earlier language on a later one.')
        at, mode = V._align("The terms 'forward transfer' and 'reverse transfer' are conventional.", shown, 0.6)
        self.assertEqual(mode, "prefix")  # quote marks fold; the closing words differ, so only the opening aligns
        quote = "Forward transfer is the influence of an earlier language on a later language in use."
        at, mode = V._align(quote, shown, 0.6)
        self.assertEqual(mode, "prefix")
        self.assertTrue(shown[at[0]:at[1]].startswith("Forward transfer is the influence"))
        self.assertEqual(V._align("Something the passage never says about transfer at all.", shown, 0.6), (None, None))

    def test_quote_across_a_hyphenated_line_break_aligns(self):
        text = "Inflection is a notion concerned with the forms that lexemes take in their syntactic environ- ment of use."
        for quote in ("forms that lexemes take in their syntactic environ- ment of use",
                      "forms that lexemes take in their syntactic environment of use"):
            at, mode = V._align(quote, text, 0.6)
            self.assertEqual(mode, "full")
            self.assertTrue(text[at[0]:at[1]].endswith("environ- ment of use"))


def _passages(content: str) -> dict[int, str]:
    return {int(n): t for n, t in re.findall(r"^\[(\d+)\] (.*)$", content, flags=re.M)}


def make_responder(*, invent_quote=False, category="domain_concept", confirm="yes"):
    def respond(messages, schema):
        content = messages[-1]["content"]
        if schema is V.VERDICT_SCHEMA:
            return {"reason": "test", "category": category if "Term: Retrieval practice" in content else "everyday_word"}
        if schema is V.DEFINITION_SCHEMA:
            for n, text in _passages(content).items():
                if "Retrieval practice may improve" in text:
                    quote = ("Retrieval practice is a powerful technique" if invent_quote
                             else "Retrieval practice may improve later recall for some adult learners")
                    return {"reason": "test", "passage": n, "quote": quote, "strength": "partial"}
            return {"reason": "test", "passage": 0, "quote": "", "strength": "none"}
        if schema is V.CONFIRM_SCHEMA:
            return {"reason": "test", "defines": confirm}
        if schema is V.MERGE_SCHEMA:
            return {"relation": "broader_narrower", "broader": "A"}
        raise AssertionError("unexpected schema")
    return respond


@unittest.skipUnless(HAS_DOCLING, "Docling is not installed")
class VerifyPipelineTest(unittest.TestCase):
    def setUp(self):
        from corpus.models import ScriptedModel
        from test_corpus_access import build_store
        from test_corpus_concepts import _responder

        self.tmp = TemporaryDirectory()
        self.db = sqlite3.connect(build_store(Path(self.tmp.name)))
        self.db.row_factory = sqlite3.Row
        extraction = self.db.execute("SELECT extraction_id FROM extractions").fetchone()[0]
        run = C.propose(self.db, ScriptedModel(_responder), [extraction])[0]
        C.import_seeds(self.db, {"concepts": {"rp": "Retrieval practice"}, "profiles": {}})
        C.build_concepts(self.db, run["run_id"])
        units = [r[0] for r in self.db.execute("SELECT unit_id FROM units ORDER BY ordinal DESC")]
        self.search = lambda label: units  # every unit, the defining one last
        self.ScriptedModel = ScriptedModel

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _run(self, **responder):
        model = self.ScriptedModel(make_responder(**responder))
        return V.verify(self.db, model, self.search, {"search_k": 10}, force=True), model

    def test_verified_concept_gets_an_aligned_definition_and_stays_candidate(self):
        result, _ = self._run()
        self.assertEqual(result["status"], "ran")
        self.assertEqual(result["summary"]["domain_concept"], 1)
        self.assertEqual(result["summary"]["definitions_found"], 1)
        row = self.db.execute("""SELECT d.*, u.text FROM concept_definitions d JOIN units u USING(unit_id)""").fetchone()
        self.assertEqual(row["text"][row["char_start"]:row["char_end"]], row["quote"])
        self.assertIn("retrieval practice", row["quote"].casefold())
        self.assertEqual(row["origin"], "search")
        self.assertEqual(row["strength"], "defines")  # from the confirmation call
        self.assertEqual(len(V.queue(self.db)), 1)
        self.assertEqual({r[0] for r in self.db.execute("SELECT status FROM concepts WHERE origin='extracted'")},
                         {"candidate"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)

    def test_invented_quote_is_not_kept(self):
        result, _ = self._run(invent_quote=True)
        self.assertEqual(result["summary"]["definitions_found"], 0)
        self.assertEqual(result["summary"]["failed_check"], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions").fetchone()[0], 0)
        self.assertEqual(V.queue(self.db), [])

    def test_unconfirmed_definition_is_not_kept(self):
        result, _ = self._run(confirm="no")
        self.assertEqual((result["summary"]["definitions_found"], result["summary"]["unconfirmed"]), (0, 1))
        self.assertEqual(V.queue(self.db), [])

    def test_rejected_verdict_skips_the_definition_call(self):
        result, model = self._run(category="study_specific")
        self.assertEqual(result["summary"]["domain_concept"], 0)
        status = self.db.execute("SELECT definition_status FROM concept_verdicts").fetchone()[0]
        self.assertEqual(status, "not_checked")
        merges = self.db.execute("SELECT COUNT(*) FROM concept_merges").fetchone()[0]
        self.assertEqual(model.calls, 1 + merges)  # one verdict, no definition call, one call per merge

    def test_merge_labels_record_the_broader_concept_without_merging(self):
        self._run()
        merge = self.db.execute("SELECT * FROM concept_merges").fetchone()
        label = self.db.execute("SELECT * FROM concept_merge_verdicts WHERE merge_id=?", (merge["merge_id"],)).fetchone()
        self.assertEqual(label["relation"], "broader_narrower")
        self.assertEqual(label["broader_id"], merge["concept_a"])
        self.assertEqual(merge["status"], "candidate")

    def test_rerun_uses_the_cache_and_is_skipped(self):
        first, _ = self._run()
        model = self.ScriptedModel(make_responder())
        again = V.verify(self.db, model, self.search, {"search_k": 10})
        self.assertEqual(again["status"], "skipped")
        self.assertEqual(model.calls, 0)
        forced = V.verify(self.db, model, self.search, {"search_k": 10}, force=True)
        self.assertEqual(model.calls, 0)  # every call comes from model_calls
        self.assertEqual(forced["output_hash"], first["output_hash"])

    def test_merge_pool_groups_by_label_and_sides_carry_spans(self):
        self._run()
        pool = V.merge_pool(self.db)
        self.assertEqual(list(pool), ["broader_narrower"])
        merge = self.db.execute("SELECT * FROM concept_merges").fetchone()
        side = V.merge_side(self.db, merge["concept_b"])
        self.assertEqual(set(side), {"id", "label", "aliases", "sources", "mentions", "defining_spans"})

    def test_score_counts_concepts_and_merge_agreement(self):
        self._run()
        cid = V.queue(self.db)[0]["concept_id"]
        merge = self.db.execute("SELECT merge_id FROM concept_merges").fetchone()[0]
        result = V.score(self.db, {"held_out": [cid], "held_out_merges": [merge]},
                         {cid: {"concept": "yes", "definition": "partial"}},
                         {merge: {"relation": "broader_narrower", "broader": "a"}})
        self.assertEqual(result["held_out"]["concept_with_defining_span"][0], 1.0)
        self.assertEqual(result["held_out"]["concept_fully_defined"][0], 0.0)
        self.assertEqual(result["merges"]["broader_narrower"]["judged_same_relation"][0], 1.0)
        self.assertEqual(result["merges"]["broader_narrower"]["direction_agrees"][0], 1.0)

    def test_packet_item_uses_the_rubric_format(self):
        self._run()
        item = V.packet_item(self.db, V.queue(self.db)[0])
        self.assertEqual(set(item), {"id", "label", "aliases", "sources", "mentions", "defining_spans"})
        self.assertIn("[[", item["defining_spans"][0]["context"])


if __name__ == "__main__":
    unittest.main()
