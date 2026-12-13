"""Proposals C1, C2, W1 and W3 (docs/08_development/IMPROVEMENT_PROPOSALS_2026-11-29.md) on synthetic text only.

C1: the candidates method hash covers the rule modules. C2: the support run
behind the queue is explicit. W1: the deterministic pre-filter. W3: context
sources of the words a claim takes from outside its spans.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest import mock

from corpus import agent, candidates, checks, prefilter, scorer, support
from corpus.cli import main
from corpus.models import ScriptedModel
from fixtures.corpus_scripted_model import responder
from test_corpus_candidates import StoreFixture, first_word_checker


def unit(*sentences, heading=(), label="text", node_id="n1"):
    return {"node_id": node_id, "heading_path": list(heading), "label": label,
            "sentences": [(f"s{number}", text) for number, text in enumerate(sentences, 1)]}


class RuleHashTest(StoreFixture):  # C1
    def test_editing_an_imported_rule_module_reruns_the_stage(self):
        model = ScriptedModel(responder)
        first = candidates.run(self.db, model, self.extraction_id)
        self.assertEqual(candidates.run(self.db, model, self.extraction_id)["status"], "skipped")
        names = set(candidates.rules_sha256())
        self.assertTrue({"corpus.checks", "corpus.scorer", "corpus.text", "corpus.prefilter",
                         "book_chapters.sentence_evidence"} <= names)
        real = candidates._source_sha256
        with mock.patch.object(candidates, "_source_sha256",
                               lambda module: "edited" if module is scorer else real(module)):
            again = candidates.run(self.db, model, self.extraction_id)
        self.assertEqual(again["status"], "ran")
        self.assertNotEqual(again["run_id"], first["run_id"])
        self.assertEqual(again["summary"]["model_calls"], 0)  # every call came from the cache
        params = json.loads(self.db.execute("SELECT params_json FROM runs WHERE run_id=?",
                                            (again["run_id"],)).fetchone()[0])
        self.assertEqual(params["rules_sha256"]["corpus.scorer"], "edited")


class SupportRunSelectionTest(StoreFixture):  # C2
    def test_one_checker_uses_its_latest_run_and_two_checkers_must_be_named(self):
        drafted = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)["run_id"]
        self.assertIsNone(candidates.support_run_for(self.db, drafted))
        self.assertIsNone(candidates.export(self.db, drafted)["support_run"])
        first = support.run(self.db, first_word_checker(), drafted)["run_id"]
        forced = support.run(self.db, first_word_checker(), drafted, force=True)["run_id"]
        self.assertEqual(candidates.support_run_for(self.db, drafted), forced)
        other = support.ScriptedChecker(lambda premise, claim: 0.1, model_id="scripted-checker:other")
        low = support.run(self.db, other, drafted)["run_id"]
        with self.assertRaises(ValueError):
            candidates.queue(self.db, drafted)
        with self.assertRaises(ValueError):
            candidates.export(self.db, drafted)
        exported = candidates.export(self.db, drafted, low)
        self.assertEqual(exported["support_run"], low)
        self.assertEqual({row["support"] for row in exported["candidates"]}, {0.1})
        self.assertEqual(candidates.export(self.db, drafted, first)["support_run"], first)
        with self.assertRaises(LookupError):
            candidates.support_run_for(self.db, drafted, "run-of-something-else")
        many = candidates.export_many(self.db, [drafted], [low])
        self.assertEqual(many["support_runs"], [low])

    def test_cli_refuses_an_ambiguous_export(self):
        drafted = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)["run_id"]
        support.run(self.db, first_word_checker(), drafted)
        support.run(self.db, support.ScriptedChecker(lambda p, c: 0.1, model_id="scripted-checker:other"), drafted)
        out = Path(self.folder.name) / "export.json"
        with self.assertRaises(SystemExit) as raised, redirect_stdout(io.StringIO()):
            main(["export-candidates", "--db", str(self.db_path), "--candidates-run", drafted, "--out", str(out)])
        self.assertIn("name the support run", str(raised.exception))
        self.assertFalse(out.exists())


class PrefilterRuleTest(unittest.TestCase):  # W1
    def test_skips(self):
        cases = {
            "reference_section": unit("Any text at all, even a claim.", heading=["Chapter 2", "References"]),
            "reference_entry": unit("Rowan, T. A., & Pell, K. (2003). Short quizzes and recall. "
                                    "Journal of Invented Studies, 4(2), 1-9."),
            "instruction": unit("Think about a time you learned a skill.", "List three things that helped."),
            "questions_only": unit("What makes practice effective?", "Why does spacing help?"),
            "answer_option": unit("b) retrieval practice", label="list_item"),
            "example_sentence": unit("“The cat sat on the mat.”", label="list_item"),
            "fragment": unit("Key terms for review"),
        }
        for reason, item in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(prefilter.skip_reason(item), reason)
        self.assertEqual(prefilter.skip_reason(unit("See https://doi.org/10.1234/abcd (2019).")), "reference_entry")
        self.assertEqual(prefilter.skip_reason(unit("x", heading=["5.3 Bibliography:"])), "reference_section")

    def test_keeps_claim_text(self):
        kept = [
            unit("However, A. Smith (2001) found that spacing helped adults."),
            unit("Rowan (2001) reported that quizzes helped.", "What explains this?"),
            unit("Think-aloud protocols show how readers monitor comprehension."),
            unit("List learning is slower than spaced learning."),
            unit("Compare that with massed practice, which tends to fade.", "Spacing helps."),
            unit("Spacing helps adult learners."),
            unit("Children aged 8 to 10 years benefit from delayed feedback.", label="list_item"),
            unit("a) Children who practise retrieval remember more after a week than children who reread "
                 "the same material twice.", label="list_item"),
            unit("Reference points matter when learners judge their progress.", heading=["Self-assessment"]),
            unit("Feedback can reduce errors (Pell, 2012).", heading=["References to feedback"]),
            unit(""),
        ]
        for item in kept:
            with self.subTest(text=item["sentences"][0][1]):
                self.assertIsNone(prefilter.skip_reason(item))

    def test_classify_and_unknown_version(self):
        units = [unit("What makes recall last?", node_id="a"), unit("Recall improves with practice.", node_id="b")]
        self.assertEqual(prefilter.classify(units), {"a": "questions_only"})


class PrefilterStageTest(StoreFixture):  # W1 in the stage and the agent round trip
    def test_skipped_units_are_recorded_and_other_prompts_are_unchanged(self):
        units = candidates.paragraph_units(self.db, self.extraction_id)
        self.assertEqual({item["label"] for item in units}, {"text"})
        off = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)
        self.assertEqual(candidates.skipped_units(self.db, off["run_id"]), [])
        # nothing in the synthetic text is a non-claim unit, so the real rules skip nothing
        self.assertEqual(candidates.plan(self.db, self.extraction_id, params={"prefilter": "1"})[1], [])
        target = units[1]["node_id"]
        model = ScriptedModel(responder)
        with mock.patch.object(prefilter, "classify", lambda found: {target: "instruction"}):
            result = candidates.run(self.db, model, self.extraction_id, params={"prefilter": "1"})
        summary = result["summary"]
        self.assertEqual((summary["paragraphs"], summary["skipped_paragraphs"], summary["skip_reasons"]),
                         (2, 1, {"instruction": 1}))
        self.assertEqual(model.calls, 0)  # the other paragraphs' prompts did not change: all cache hits
        self.assertEqual(candidates.skipped_units(self.db, result["run_id"]),
                         [{"node_id": target, "reason": "instruction"}])
        self.assertNotIn(target, {row["node_id"] for row in candidates.load(self.db, result["run_id"], status=None)})
        exported = candidates.export(self.db, result["run_id"])
        self.assertEqual(exported["skipped_units"], [{"node_id": target, "reason": "instruction"}])
        with self.assertRaises(ValueError):
            candidates.plan(self.db, self.extraction_id, params={"prefilter": "9"})

    def test_agent_requests_skip_the_same_units(self):
        target = candidates.paragraph_units(self.db, self.extraction_id)[0]["node_id"]
        model = agent.AgentModel("claude-code:test-model")
        with mock.patch.object(prefilter, "classify", lambda found: {target: "reference_entry"}):
            pending = agent.pending_requests(self.db, model, self.extraction_id, params={"prefilter": "1"})
        self.assertEqual((pending["paragraphs"], pending["skipped"], len(pending["requests"])), (2, 1, 2))
        self.assertNotIn(target, {request["node_id"] for request in pending["requests"]})

    def test_paragraphs_command_reports_skip_counts(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main(["paragraphs", "--db", str(self.db_path), "--extraction", self.extraction_id, "--prefilter", "1"])
        self.assertEqual(json.loads(buffer.getvalue()),
                         {"paragraphs": 3, "sentences": 8, "skipped": 0, "skip_reasons": {}})


class ContextSourcesTest(StoreFixture):  # W3
    def test_words_outside_the_spans_are_traced(self):
        sentences = [("s1", "Spaced practice helps adult learners."), ("s2", "They remember more after a week.")]
        found = checks.context_sources("Adult learners who space practice show retention: they remember more "
                                       "after a week.", "They remember more after a week.", sentences, ["s2"],
                                       ["Memory", "Retention"], "", "Quizzes are short.")
        self.assertEqual({item["term"]: item["source"] for item in found["terms"]},
                         {"adult": "s1", "learners": "s1", "space": "s1", "practice": "s1", "retention": "heading"})
        self.assertEqual(found["unsourced"], ["show"])
        self.assertEqual(found["sentence_ids"], ["s1"])
        added = checks.context_sources("They remember more after a decade.", "They remember more after a week.",
                                       sentences, ["s2"], [], "", "")
        self.assertEqual(added["unsourced"], ["decade"])
        self.assertEqual(checks.unsourced_flags(added), ["unsourced_terms:decade"])
        neighbour = checks.context_sources("Quizzes help learners remember.", "learners remember",
                                           sentences, ["s1"], [], "Quizzes are short.", "")
        self.assertIn({"term": "quizzes", "source": "neighbour"}, neighbour["terms"])
        self.assertEqual(checks.fold("studied"), "study")
        self.assertEqual(checks.fold("learners"), "learner")
        self.assertEqual(checks.fold("spaced"), checks.fold("space"))

    def test_stage_stores_and_exports_context_sources(self):
        result = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)
        rows = candidates.load(self.db, result["run_id"])
        quizzes = next(row for row in rows if row["claim"] == "Short quizzes helped learners.")
        first_sentence = candidates.paragraph_units(self.db, self.extraction_id)[0]["sentences"][0][0]
        self.assertEqual(quizzes["context_sources"]["terms"], [{"term": "learners", "source": first_sentence}])
        copied = [row for row in rows if row["claim"] != "Short quizzes helped learners."]
        self.assertTrue(all(not row["context_sources"]["terms"] for row in copied))
        self.assertGreaterEqual(result["summary"]["with_context_sources"], 1)
        rejected = [row for row in candidates.load(self.db, result["run_id"], status="rejected")]
        self.assertTrue(all(row["context_sources"] == {} for row in rejected))
        exported = candidates.export(self.db, result["run_id"])
        item = next(row for row in exported["candidates"] if row["claim"] == "Short quizzes helped learners.")
        self.assertEqual((item["context_sources"], item["unsourced_terms"]),
                         ([{"term": "learners", "source": first_sentence}], []))


if __name__ == "__main__":
    unittest.main()
