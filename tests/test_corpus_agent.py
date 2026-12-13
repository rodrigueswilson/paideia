"""File-backed agent drafter (D-035) on the synthetic fixture store; no model or agent is called."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest

from corpus import agent, candidates
from corpus.cli import main
from corpus.models import CachedModel, ScriptedModel, request_key
from fixtures.corpus_scripted_model import responder
from test_corpus_candidates import StoreFixture

AGENT_ID = "claude-code:test-model"


def answer_file(path: Path, requests_path: Path, *, edit=None) -> Path:
    """Answer every request in a requests file with the scripted responder."""
    asked = json.loads(requests_path.read_text(encoding="utf-8"))
    schemas = dict(agent.STEPS)
    answers = {}
    for request in asked["requests"]:
        # the responder tells the steps apart by schema identity, as the stage passes them
        value = responder(request["messages"], schemas[request["step"]])
        answers[request["key"]] = edit(request, value) if edit else value
    path.write_text(json.dumps({"schema": agent.ANSWERS_SCHEMA, "model_id": asked["model_id"],
                                "answers": answers}), encoding="utf-8")
    return path


class AgentModelTest(StoreFixture):
    def rounds(self, model, *, limit=5):
        folder = Path(self.folder.name)
        for number in range(1, limit + 1):
            pending = agent.pending_requests(self.db, model, self.extraction_id)
            if not pending["requests"]:
                return number - 1
            requests = folder / f"requests-{number}.json"
            agent.write_requests(requests, model, [pending])
            result = agent.import_answers(self.db, requests, answer_file(folder / f"answers-{number}.json", requests))
            self.assertEqual((result["errors"], result["missing"]), ([], 0))
        self.fail("rounds did not finish")

    def test_three_rounds_give_the_same_claims_as_a_direct_model(self):
        model = agent.AgentModel(AGENT_ID)
        first = agent.pending_requests(self.db, model, self.extraction_id)
        self.assertEqual((first["paragraphs"], len(first["requests"])), (3, 3))
        self.assertEqual({request["step"] for request in first["requests"]}, {"select"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM runs WHERE stage='candidates'").fetchone()[0], 0)
        self.assertEqual(self.rounds(model), 3)  # select, disambiguate, decompose
        drafted = candidates.run(self.db, model, self.extraction_id)
        direct = candidates.run(self.db, ScriptedModel(responder), self.extraction_id)
        self.assertEqual((drafted["summary"]["aligned"], drafted["summary"]["rejected"]), (7, 2))
        self.assertEqual(drafted["summary"]["model_calls"], 0)
        strip = lambda rows: [(r["node_id"], r["claim"], r["status"], r["spans"]) for r in rows]
        self.assertEqual(strip(candidates.load(self.db, drafted["run_id"], status=None)),
                         strip(candidates.load(self.db, direct["run_id"], status=None)))
        run = self.db.execute("SELECT model_id FROM runs WHERE run_id=?", (drafted["run_id"],)).fetchone()
        self.assertEqual(run[0], AGENT_ID)

    def test_unanswered_request_stops_the_stage_without_rows(self):
        model = agent.AgentModel(AGENT_ID)
        with self.assertRaises(agent.PendingRequest):
            candidates.run(self.db, model, self.extraction_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0], 0)

    def test_invalid_foreign_and_conflicting_answers_are_refused(self):
        model = agent.AgentModel(AGENT_ID)
        folder = Path(self.folder.name)
        requests = folder / "requests.json"
        agent.write_requests(requests, model, [agent.pending_requests(self.db, model, self.extraction_id)])
        with self.assertRaises(FileExistsError):
            agent.write_requests(requests, model, [])
        keys = [request["key"] for request in json.loads(requests.read_text(encoding="utf-8"))["requests"]]

        def broken(request, value):
            if request["key"] == keys[0]:
                value["sentences"][0]["checkable"] = "yes"  # not a boolean
            return value

        answers = answer_file(folder / "answers.json", requests, edit=broken)
        data = json.loads(answers.read_text(encoding="utf-8"))
        data["answers"]["0" * 64] = {"sentences": []}
        answers.write_text(json.dumps(data), encoding="utf-8")
        result = agent.import_answers(self.db, requests, answers)
        self.assertEqual((result["stored"], len(result["errors"])), (2, 2))
        self.assertIn("expected boolean", result["errors"][0]["error"])
        # the bad request stays pending; resending the good answers changes nothing
        self.assertEqual(agent.import_answers(self.db, requests, answers)["unchanged"], 2)
        waiting = agent.pending_requests(self.db, model, self.extraction_id)["requests"]
        self.assertEqual([(r["key"], r["step"]) for r in waiting if r["step"] == "select"], [(keys[0], "select")])
        self.assertEqual(len(waiting), 2)  # the other answered paragraph needs no further step
        # an answer that differs from the stored one is not overwritten
        data["answers"][keys[1]]["sentences"] = []
        answers.write_text(json.dumps(data), encoding="utf-8")
        self.assertIn("already stored", " ".join(e["error"] for e in agent.import_answers(self.db, requests, answers)
                                                 ["errors"]))
        # answers for another model are refused as a whole
        data["model_id"] = "claude-code:other"
        answers.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            agent.import_answers(self.db, requests, answers)

    def test_key_matches_the_cache_and_ids_are_checked(self):
        model = agent.AgentModel(AGENT_ID)
        messages, schema = [{"role": "user", "content": "x"}], candidates.SELECT_SCHEMA
        with self.assertRaises(agent.PendingRequest) as caught:
            CachedModel(model, self.db).generate(messages, schema)
        self.assertEqual(caught.exception.key, request_key(model, messages, schema))
        with self.assertRaises(ValueError):
            agent.AgentModel("no-colon")
        self.assertEqual(agent.step_of(candidates.DECOMPOSE_SCHEMA), "decompose")


class AgentCliTest(StoreFixture):
    def run_cli(self, *argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main([str(value) for value in argv])
        return json.loads(buffer.getvalue())

    def test_export_import_and_run(self):
        folder = Path(self.folder.name)
        base = ("--db", self.db_path)
        with self.assertRaises(SystemExit):  # unanswered requests: the stage does not start
            self.run_cli("candidates", *base, "--agent", AGENT_ID, "--extraction", self.extraction_id)
        for number in (1, 2, 3):
            requests = folder / f"r{number}.json"
            exported = self.run_cli("agent-requests", *base, "--agent", AGENT_ID, "--extraction", self.extraction_id,
                                    "--out", requests)
            # one paragraph has no checkable sentence, so it needs only the select round
            self.assertEqual(exported["written"], 3 if number == 1 else 2)
            answers = answer_file(folder / f"a{number}.json", requests)
            self.assertEqual(self.run_cli("agent-answers", *base, "--requests", requests, "--answers", answers)
                             ["errors"], [])
        done = self.run_cli("agent-requests", *base, "--agent", AGENT_ID, "--extraction", self.extraction_id,
                            "--out", folder / "r4.json")
        self.assertEqual((done["written"], done["complete"]), (0, 3))
        result = self.run_cli("candidates", *base, "--agent", AGENT_ID, "--extraction", self.extraction_id)
        self.assertEqual((result[0]["model_id"], result[0]["aligned"]), (AGENT_ID, 7))


if __name__ == "__main__":
    unittest.main()
