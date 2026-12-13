"""End-to-end checks for the isolated trial using only the synthetic PDF fixture."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from http.server import ThreadingHTTPServer

from paideia_pilot.core import PilotError
from paideia_pilot.sample import SAMPLE_LINES, sample_pdf
from paideia_trial.core import TrialStore, _delete_known_files
from paideia_trial.server import handler_for


class TrialTests(unittest.TestCase):
    def test_expired_trial_refuses_question_and_approval(self):
        with TemporaryDirectory() as directory:
            store = TrialStore(Path(directory) / "trial.sqlite")
            store.import_authorized_pdf(sample_pdf(), "Synthetic test note", "fixture")
            with store._connect() as db:
                db.execute("UPDATE trial_meta SET delete_after=? WHERE id=1",
                           ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),))
            self.assertTrue(store.expired())
            with self.assertRaisesRegex(PilotError, "retention date"):
                store.add_question({"page_number": 1, "quote": SAMPLE_LINES[0],
                                    "question": "Question?", "expected_answer": "Answer"})
            with self.assertRaisesRegex(PilotError, "retention date"):
                store.approve(str(uuid4()))

    def test_deletion_removes_only_trial_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("trial.sqlite", "backup.sqlite", "keep.txt"):
                (root / name).write_text("synthetic fixture")
            removed = _delete_known_files(root)
            self.assertEqual(set(removed), {"trial.sqlite", "backup.sqlite"})
            self.assertTrue((root / "keep.txt").is_file())

    def test_one_source_quote_event_backup_and_restore(self):
        with TemporaryDirectory() as directory:
            store = TrialStore(Path(directory) / "trial.sqlite")
            imported = store.import_authorized_pdf(sample_pdf(), "Synthetic test note", "fixture")
            self.assertEqual(imported["pages"], 1)
            with self.assertRaisesRegex(PilotError, "already has one source"):
                store.import_authorized_pdf(sample_pdf(), "Second note", "fixture-2")
            with self.assertRaisesRegex(PilotError, "Quotation does not match"):
                store.add_question({"page_number": 1, "quote": "invented evidence",
                                    "question": "Question?", "expected_answer": "Answer"})
            obj = store.add_question({"page_number": 1, "quote": SAMPLE_LINES[0],
                                      "question": "What can retrieval reveal?", "expected_answer": "Recall without looking."})
            store.approve(obj["id"])
            backup = Path(directory) / "backup.sqlite"
            store.backup(backup)
            self.assertTrue(store.verify_backup(backup))
            first = store.next_object()
            attempt = {"attempt_id": str(uuid4()), "event_id": str(uuid4()),
                       "presentation_id": first["presentation_id"], "object_id": first["id"],
                       "object_version": first["version"], "rating": "matched", "used_hint": False}
            self.assertFalse(store.record_attempt(attempt)["replayed"])
            self.assertTrue(store.record_attempt(attempt)["replayed"])
            store.backup(backup)
            self.assertTrue(store.verify_backup(backup))
            restored = TrialStore(Path(directory) / "restored.sqlite")
            store.backup(restored.path)
            self.assertEqual(restored.summary(), store.summary())
            self.assertEqual(restored.metadata(), store.metadata())

    def test_http_question_to_attempt_and_origin_guard(self):
        with TemporaryDirectory() as directory:
            store = TrialStore(Path(directory) / "trial.sqlite")
            store.import_authorized_pdf(sample_pdf(), "Synthetic test note", "fixture")
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(store))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def post(path, value, origin=None):
                headers = {"Content-Type": "application/json"}
                if origin:
                    headers["Origin"] = origin
                request = Request(base + path, json.dumps(value).encode(), headers)
                with urlopen(request) as response:
                    return json.load(response)

            try:
                with urlopen(base + "/api/pages") as response:
                    self.assertEqual(len(json.load(response)["pages"]), 1)
                obj = post("/api/questions", {"page_number": 1, "quote": SAMPLE_LINES[0],
                                               "question": "What can retrieval reveal?",
                                               "expected_answer": "Recall without looking."})
                post(f"/api/objects/{obj['id']}/approve", {})
                with urlopen(base + "/api/next") as response:
                    card = json.load(response)["next"]
                attempt = {"attempt_id": str(uuid4()), "event_id": str(uuid4()),
                           "presentation_id": card["presentation_id"], "object_id": card["id"],
                           "object_version": card["version"], "rating": "matched", "used_hint": False}
                self.assertFalse(post("/api/attempts", attempt)["replayed"])
                self.assertTrue(post("/api/attempts", attempt)["replayed"])
                self.assertEqual(store.summary()["attempts"], 1)
                self.assertTrue(store.verify_backup(Path(directory) / "backup.sqlite"))
                with self.assertRaises(HTTPError) as error:
                    post("/api/questions", {}, "https://example.invalid")
                self.assertEqual(error.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
