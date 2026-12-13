"""Phase 2 candidates stage, checks and support scores on synthetic fixtures; no real model is called."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from corpus import annotation, candidates, checks, scorer, support
from corpus.cli import main
from corpus.models import OllamaModel, SchemaError, ScriptedModel, validate
from corpus.store import connect
from fixtures.corpus_scripted_model import responder
from test_corpus import synthetic_store


def first_word_checker():
    return support.ScriptedChecker(lambda premise, claim: 0.9 if claim.split()[0] in premise else 0.2)


class StoreFixture(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.db_path, _pdf, result = synthetic_store(Path(self.folder.name))
        self.extraction_id = result["extraction_id"]
        self.db = connect(self.db_path)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()


class ChecksTest(unittest.TestCase):
    def test_locate_records_offsets_and_refuses_missing_quotes(self):
        text = "Delayed feedback can reduce errors in children aged 8 to 10 years (Pell, 2012)."
        start, end, mode = checks.locate("can reduce errors", text)
        self.assertEqual((text[start:end], mode), ("can reduce errors", "exact"))
        self.assertEqual(checks.locate("CAN REDUCE errors", text)[2], "casefold")
        self.assertEqual(checks.locate("children aged 8 to 10 years ( Pell , 2012 )", text)[2], "typographic")
        self.assertIsNone(checks.locate("improves errors", text))
        self.assertIsNone(checks.locate("", text))

    def test_qualifier_rule_reuses_the_scorer_cues(self):
        span = "Delayed feedback can reduce errors in children aged 8 to 10 years"
        self.assertEqual(checks.qualifier_flags("Delayed feedback reduces errors.", span),
                         ["age_time:age", "age_time:year", "hedge:can", "population:child",
                          "quantity:10", "quantity:8"])
        self.assertEqual(checks.qualifier_flags(span, span), [])

    def test_callouts_and_attribution_rule(self):
        self.assertEqual(checks.callouts("(Godfrey & Grimshaw, 2016; Lee, 2003a) and Rowan et al. (2003)"),
                         {("godfrey", "2016"), ("lee", "2003"), ("rowan", "2003")})
        self.assertEqual(checks.callouts("Smith's (1999) study"), {("smith", "1999")})
        reported = {"type": "reported", "citations": ["Rowan et al. (2003)"]}
        self.assertEqual(checks.attribution_flags(reported, "Rowan et al. (2003) reported that quizzes help"), [])
        # the callout is in the sentence but not inside the claim's own span
        self.assertEqual(checks.attribution_flags(reported, "short quizzes helped more than rereading"),
                         ["citation_outside_spans:rowan:2003"])
        self.assertEqual(checks.attribution_flags({"type": "reported", "citations": []}, "x"),
                         ["reported_without_citation"])
        self.assertEqual(checks.attribution_flags({"type": "own", "citations": []}, "help (Pell, 2012)"),
                         ["uncited_callout_in_spans"])


    def test_context_rule_flags_claims_that_do_not_stand_alone(self):
        self.assertEqual(checks.context_flags("These can easily be measured."), ["starts_with_reference:these"])
        self.assertEqual(checks.context_flags("He then gave the test."), ["starts_with_reference:he"])
        self.assertEqual(checks.context_flags("In other words, quizzes help."),
                         ["starts_with_connective:in other words"])
        self.assertEqual(checks.context_flags("Theories of practice differ."), [])
        self.assertEqual(checks.context_flags("Heidi tested the children."), [])


class ModelInterfaceTest(unittest.TestCase):
    def test_schema_validation(self):
        validate({"sentences": [{"id": 1, "checkable": True, "kept_text": "x"}]}, candidates.SELECT_SCHEMA)
        for bad in ({"sentences": [{"id": "1", "checkable": True, "kept_text": "x"}]},
                    {"sentences": [{"id": 1, "checkable": True}]},
                    {"sentences": [{"id": 1, "checkable": True, "kept_text": "x", "extra": 1}]},
                    {"claims": [{"claim": "c", "spans": [], "attribution": {"type": "maybe", "citations": []}}]}):
            schema = candidates.DECOMPOSE_SCHEMA if "claims" in bad else candidates.SELECT_SCHEMA
            with self.assertRaises(SchemaError):
                validate(bad, schema)
        model = ScriptedModel(lambda messages, schema: {"sentences": "not a list"})
        with self.assertRaises(SchemaError):
            model.generate([], candidates.SELECT_SCHEMA)

    def test_ollama_model_is_loopback_only(self):
        with self.assertRaises(ValueError):
            OllamaModel("qwen3:14b", host="http://example.org:11434")

    def test_ollama_request_carries_the_schema_and_greedy_options(self):
        sent = []

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(call, timeout=None):
            url = call if isinstance(call, str) else call.full_url
            if url.endswith("/api/tags"):
                return Reply(json.dumps({"models": [{"name": "m:1", "digest": "abc123def4567890"}]}).encode())
            sent.append(json.loads(call.data))
            content = json.dumps({"sentences": [{"id": 1, "checkable": False, "kept_text": ""}]})
            return Reply(json.dumps({"message": {"content": content}}).encode())

        with mock.patch("corpus.models.urlrequest.urlopen", fake_urlopen):
            model = OllamaModel("m:1")
            value = model.generate([{"role": "user", "content": "x"}], candidates.SELECT_SCHEMA)
        self.assertEqual(model.model_id, "ollama:m:1@abc123def456")
        self.assertEqual(value["sentences"][0]["id"], 1)
        self.assertEqual(sent[0]["format"], candidates.SELECT_SCHEMA)
        self.assertEqual((sent[0]["options"]["temperature"], sent[0]["options"]["seed"], sent[0]["think"]),
                         (0, 0, False))


class CandidatesStageTest(StoreFixture):
    def test_paragraph_units_keep_page_crossing_sentences_whole(self):
        units = candidates.paragraph_units(self.db, self.extraction_id)
        self.assertEqual([len(unit["sentences"]) for unit in units], [4, 1, 3])
        crossing = units[0]["sentences"][3][1]
        self.assertIn("learning session, according to Ostrom and Pell (2010).", crossing)
        context = candidates.contexts(units, [units[1]["node_id"]])[0]
        self.assertTrue(context["previous"].endswith("Ostrom and Pell (2010)."))
        self.assertTrue(context["next"].startswith("Feedback does not always help."))
        with self.assertRaises(ValueError):
            candidates.contexts(units, ["no-such-node"])

    def test_run_aligns_rejects_flags_and_records_the_model(self):
        model = ScriptedModel(responder)
        result = candidates.run(self.db, model, self.extraction_id)
        summary = result["summary"]
        self.assertEqual((summary["paragraphs"], summary["aligned"], summary["rejected"]), (3, 7, 2))
        self.assertEqual(summary["reject_reasons"], {"span_not_aligned": 2})
        run = self.db.execute("SELECT * FROM runs WHERE run_id=?", (result["run_id"],)).fetchone()
        self.assertEqual(run["model_id"], "scripted:test")
        rows = candidates.load(self.db, result["run_id"], status=None)
        self.assertNotIn("invented", " ".join(row["claim"] for row in rows if row["status"] == "aligned"))
        quizzes = next(row for row in rows if row["claim"] == "Short quizzes helped learners.")
        self.assertEqual(quizzes["attribution_flags"], ["citation_outside_spans:rowan:2003"])
        self.assertEqual(quizzes["qualifier_flags"], ["comparison:more", "comparison:than"])
        for row in rows:
            for span in row["spans"]:
                text = self.db.execute("SELECT text FROM sentences WHERE sentence_id=?",
                                       (span["sentence_id"],)).fetchone()[0]
                self.assertEqual(text[span["start"]:span["end"]], span["quote"])
        # every model call happened once; an unchanged rerun is skipped, a new model runs again
        self.assertEqual(model.calls, 7)
        self.assertEqual(candidates.run(self.db, model, self.extraction_id)["status"], "skipped")
        other = ScriptedModel(responder, model_id="scripted:other")
        self.assertEqual(candidates.run(self.db, other, self.extraction_id)["status"], "ran")
        self.assertEqual(self.db.execute("SELECT COUNT(DISTINCT model_id) FROM runs WHERE stage='candidates'")
                         .fetchone()[0], 2)

    def test_forced_rerun_reuses_cached_model_calls(self):
        model = ScriptedModel(responder)
        first = candidates.run(self.db, model, self.extraction_id)
        again = candidates.run(self.db, model, self.extraction_id, force=True)
        self.assertEqual(model.calls, 7)
        self.assertEqual(again["summary"]["model_cache_hits"], 7)
        self.assertEqual(first["output_hash"], again["output_hash"])

    def test_cache_survives_a_failed_run(self):
        calls = {"n": 0}

        def flaky(messages, schema):
            calls["n"] += 1
            if calls["n"] == 5:
                raise RuntimeError("runtime went away")
            return responder(messages, schema)

        with self.assertRaises(RuntimeError):
            candidates.run(self.db, ScriptedModel(flaky), self.extraction_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0], 4)
        model = ScriptedModel(responder)
        result = candidates.run(self.db, model, self.extraction_id)
        self.assertEqual((result["status"], model.calls), ("ran", 3))

    def test_subset_of_paragraphs(self):
        units = candidates.paragraph_units(self.db, self.extraction_id)
        result = candidates.run(self.db, ScriptedModel(responder), self.extraction_id, [units[2]["node_id"]])
        self.assertEqual(result["summary"]["paragraphs"], 1)
        self.assertEqual({row["node_id"] for row in candidates.load(self.db, result["run_id"])},
                         {units[2]["node_id"]})

    def test_unresolvable_sentences_are_skipped(self):
        def unresolved(messages, schema):
            value = responder(messages, schema)
            if schema is candidates.DISAMBIGUATE_SCHEMA:
                for row in value["sentences"]:
                    row["resolvable"] = False
            return value

        model = ScriptedModel(unresolved)
        result = candidates.run(self.db, model, self.extraction_id)
        self.assertEqual((result["summary"]["aligned"], model.calls), (0, 5))  # no decompose call


class SupportAndQueueTest(StoreFixture):
    def test_support_scores_sort_the_queue_and_export_scores(self):
        drafted = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)
        checked = support.run(self.db, first_word_checker(), drafted["run_id"])
        self.assertEqual(checked["summary"]["scored"], 7)
        self.assertEqual(self.db.execute("SELECT model_id FROM runs WHERE run_id=?", (checked["run_id"],))
                         .fetchone()[0], "scripted-checker:t5-test")
        self.assertEqual(support.run(self.db, first_word_checker(), drafted["run_id"])["status"], "skipped")
        queue = candidates.queue(self.db, drafted["run_id"])
        keys = [(len(row["qualifier_flags"]) + len(row["attribution_flags"]), -row["support"]) for row in queue]
        self.assertEqual(keys, sorted(keys))
        exported = candidates.export(self.db, drafted["run_id"])
        self.assertFalse(exported["approved"])
        self.assertEqual(exported["schema"], scorer.CANDIDATE_SCHEMA)
        self.assertNotIn("status", exported["candidates"][0])
        path = Path(self.folder.name) / "candidates.json"
        path.write_text(json.dumps(exported), encoding="utf-8")
        reference = Path(__file__).parent / "fixtures" / "corpus_reference_synthetic.json"
        result = scorer.run_score(reference, path, db=self.db)
        self.assertEqual(result["metrics"]["span_alignment_rate"], 1.0)
        self.assertGreaterEqual(result["metrics"]["matched"], 4)

    def test_checker_must_be_another_family(self):
        drafted = candidates.run(self.db, ScriptedModel(responder, model_id="ollama:qwen3:14b@x"),
                                 self.extraction_id)
        same = support.ScriptedChecker(lambda p, c: 1.0, model_id="ollama:qwen3:1.7b@y", family="qwen")
        with self.assertRaises(ValueError):
            support.run(self.db, same, drafted["run_id"])
        self.assertEqual(support.family_of("hf:lytang/MiniCheck-Flan-T5-Large@96eafd01"), "t5")
        self.assertEqual(support.family_of("ollama:mistral-small3.2:24b@abc"), "mistral")


class CliTest(StoreFixture):
    def run_cli(self, *argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main([str(value) for value in argv])
        return json.loads(buffer.getvalue())

    def test_paragraphs_and_export(self):
        self.assertEqual(self.run_cli("paragraphs", "--db", self.db_path, "--extraction", self.extraction_id),
                         {"paragraphs": 3, "sentences": 8})
        drafted = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)
        out = Path(self.folder.name) / "out" / "candidates.json"
        self.assertEqual(self.run_cli("export-candidates", "--db", self.db_path, "--candidates-run",
                                      drafted["run_id"], "--out", out)["written"], 7)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["model_id"], "scripted:test")
        with self.assertRaises(SystemExit):
            self.run_cli("export-candidates", "--db", self.db_path, "--candidates-run", drafted["run_id"],
                         "--out", out)


class AnnotationTest(StoreFixture):
    def test_sample_template_merge_and_kind_filter(self):
        reference = scorer.load_reference(Path(__file__).parent / "fixtures" / "corpus_reference_synthetic.json")
        chosen = annotation.sample(self.db, reference, seed=7, targets={"held_out": None, "tuning": None},
                                   random_counts={"held_out": 0, "tuning": 0}, min_sentences=1)
        held = {row["node_id"] for row in chosen["paragraphs"]["held_out"]}
        tuning = {row["node_id"] for row in chosen["paragraphs"]["tuning"]}
        self.assertFalse(held & tuning)
        self.assertEqual(len(held | tuning), 3)
        again = annotation.sample(self.db, reference, seed=7, targets={"held_out": None, "tuning": None},
                                  random_counts={"held_out": 0, "tuning": 0}, min_sentences=1)
        self.assertEqual(chosen, again)
        sheet = annotation.template(self.db, chosen)
        feedback = next(p for p in sheet["paragraphs"] if p["sentences"][0]["text"].startswith("Feedback does"))
        feedback["claims"] = [{"claim": "Feedback does not always help.",
                               "spans": [{"n": 1, "quote": "Feedback does not always help."}]}]
        merged = annotation.merge(reference, sheet)
        items = [item for item in merged["items"] if item.get("kind") == annotation.KIND]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["spans"][0]["sentence_id"], feedback["sentences"][0]["sentence_id"])
        feedback["claims"][0]["spans"][0]["quote"] = "not in the text"
        with self.assertRaises(ValueError):
            annotation.merge(reference, sheet)
        index = scorer.SentenceIndex.from_store(self.db)
        drafted = candidates.export(self.db, candidates.run(self.db, ScriptedModel(responder),
                                                            self.extraction_id)["run_id"])
        result = scorer.score(merged, drafted, index, split=items[0]["split"], kind=annotation.KIND)
        self.assertEqual((result["metrics"]["references"], result["metrics"]["matched"], result["kind"]),
                         (1, 1, annotation.KIND))


class StoreUpgradeTest(unittest.TestCase):
    def test_version_3_store_gains_the_candidate_tables(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "old.sqlite"
            db = connect(path)
            with db:
                db.execute("DROP TABLE candidates")
                db.execute("UPDATE meta SET value='3' WHERE key='schema_version'")
            db.close()
            db = connect(path)
            self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0], "5")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0], 0)
            db.close()

    def test_version_4_store_gains_skipped_units_and_context_sources(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "old.sqlite"
            db = connect(path)
            with db:
                db.execute("DROP TABLE skipped_units")
                db.execute("ALTER TABLE candidates DROP COLUMN context_sources_json")
                db.execute("UPDATE meta SET value='4' WHERE key='schema_version'")
            db.close()
            db = connect(path)
            self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0], "5")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM skipped_units").fetchone()[0], 0)
            self.assertIn("context_sources_json", {row[1] for row in db.execute("PRAGMA table_info(candidates)")})
            db.close()



if __name__ == "__main__":
    unittest.main()
