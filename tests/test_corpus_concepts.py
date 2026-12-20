"""R3 concept candidates (D-065) on synthetic data with a scripted model; no real model is called."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concepts as C

HAS_DOCLING = importlib.util.find_spec("docling_core") is not None and importlib.util.find_spec("docling") is not None


class KeyAndDefinitionTest(unittest.TestCase):
    def test_norm_key_ignores_case_hyphens_quotes_and_plural(self):
        self.assertEqual(C.norm_key("Vowel-Epenthesis"), C.norm_key("vowel epenthesis"))
        self.assertEqual(C.norm_key("“Cognates”"), "cognate")
        self.assertEqual(C.norm_key("strategies"), "strategy")
        self.assertEqual(C.norm_key("analysis"), "analysis")

    def test_definitional_needs_defining_wording_near_the_term(self):
        self.assertTrue(C.definitional("epenthesis", "Epenthesis is the insertion of a vowel."))
        self.assertTrue(C.definitional("ELL", "ELL = English language learner"))
        self.assertTrue(C.definitional("transfer", "Transfer refers to the influence of the first language."))
        self.assertFalse(C.definitional("epenthesis", "epenthesis production and accent ratings"))


class GroundTest(unittest.TestCase):
    TEXT = ("Retrieval practice is the act of recalling material from memory. Learners who used retrieval "
            "practice remembered more words.")

    def test_unaligned_terms_are_rejected_and_kept(self):
        rows = C.ground(self.TEXT, [{"term": "spacing effect", "definition": ""}])
        self.assertEqual(rows[0]["status"], "rejected")
        self.assertEqual(rows[0]["reason"], "term not in text")

    def test_defining_quote_is_aligned_to_exact_offsets(self):
        rows = C.ground(self.TEXT, [{"term": "retrieval practice",
                                     "definition": "Retrieval practice is the act of recalling material from memory."}])
        row = rows[0]
        self.assertEqual(row["status"], "aligned")
        self.assertEqual(self.TEXT[row["term_start"]:row["term_end"]].casefold(), "retrieval practice")
        self.assertEqual(self.TEXT[row["def_start"]:row["def_end"]], row["definition"])

    def test_non_defining_or_invented_quotes_are_dropped(self):
        used = C.ground(self.TEXT, [{"term": "retrieval practice",
                                     "definition": "Learners who used retrieval practice remembered more words."}])[0]
        self.assertEqual((used["status"], used["definition"]), ("aligned", None))
        self.assertEqual(used["reason"], "definition has no defining wording")
        invented = C.ground(self.TEXT, [{"term": "retrieval practice",
                                         "definition": "Retrieval practice is a powerful study strategy."}])[0]
        self.assertEqual(invented["reason"], "definition not in text")

    def test_duplicate_terms_are_rejected(self):
        rows = C.ground(self.TEXT, [{"term": "retrieval practice", "definition": ""},
                                    {"term": "Retrieval practice", "definition": ""}])
        self.assertEqual([r["status"] for r in rows], ["aligned", "rejected"])


def _responder(messages, schema):
    passage = messages[-1]["content"].split("Passage:\n", 1)[1]
    first = passage.split(". ")[0]
    found = []
    if "Retrieval practice" in passage:
        found.append({"term": "Retrieval practice", "definition": first + "."})
    found.append({"term": "invented term", "definition": ""})
    return {"concepts": found}


@unittest.skipUnless(HAS_DOCLING, "Docling is not installed")
class PipelineTest(unittest.TestCase):
    def setUp(self):
        from corpus.models import ScriptedModel
        from test_corpus_access import build_store

        self.tmp = TemporaryDirectory()
        self.path = build_store(Path(self.tmp.name))
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.model = ScriptedModel(_responder)
        self.extraction = self.db.execute("SELECT extraction_id FROM extractions").fetchone()[0]

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _profiles(self, label="Retrieval practice"):
        return {"concepts": {"rp": label},
                "profiles": {"rp": {"definition": "Recalling learned material.",
                                    "definition_sources": [{"item": "SYNTH001", "page": 1, "claim_id": "c1"}]}}}

    def test_pipeline_grounds_terms_and_keeps_everything_candidate(self):
        first = C.propose(self.db, self.model, [self.extraction])[0]
        self.assertEqual(first["status"], "ran")
        self.assertGreater(first["summary"]["rejected"], 0)
        calls = self.model.calls
        again = C.propose(self.db, self.model, [self.extraction])[0]
        self.assertEqual(again["status"], "skipped")
        self.assertEqual(self.model.calls, calls)

        C.import_seeds(self.db, self._profiles())
        summary = C.build_concepts(self.db, first["run_id"])
        self.assertEqual(summary["string_merges"], 1)
        extracted = self.db.execute("SELECT * FROM concepts WHERE origin='extracted'").fetchall()
        self.assertEqual(len(extracted), 1)
        self.assertEqual({r["status"] for r in extracted}, {"candidate"})
        self.assertEqual(self.db.execute("SELECT status FROM concepts WHERE origin='seed'").fetchone()[0], "accepted")
        for ev in self.db.execute("SELECT ev.*, u.text FROM concept_evidence ev JOIN units u USING(unit_id)"):
            self.assertEqual(ev["text"][ev["char_start"]:ev["char_end"]], ev["quote"])
        self.assertIn("defines", {r[0] for r in self.db.execute("SELECT role FROM concept_evidence")})
        self.assertEqual({r[0] for r in self.db.execute("SELECT status FROM concept_merges")}, {"candidate"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)
        invented = self.db.execute("SELECT COUNT(*) FROM concepts WHERE norm_key='invented term'").fetchone()[0]
        self.assertEqual(invented, 0)

    def test_terms_without_a_defining_span_make_no_concept(self):
        from corpus.models import ScriptedModel

        model = ScriptedModel(lambda m, s: {"concepts": [{"term": "Feedback", "definition": ""}]})
        run = C.propose(self.db, model, [self.extraction])[0]
        summary = C.build_concepts(self.db, run["run_id"])
        self.assertEqual(summary["concepts"], 0)
        self.assertEqual(summary["keys_without_definition"], 1)

    def test_rebuild_replaces_extracted_concepts_but_keeps_seeds(self):
        run = C.propose(self.db, self.model, [self.extraction])[0]
        C.import_seeds(self.db, self._profiles("Spacing"))
        C.build_concepts(self.db, run["run_id"])
        C.build_concepts(self.db, run["run_id"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concepts WHERE origin='extracted'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concepts WHERE origin='seed'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
