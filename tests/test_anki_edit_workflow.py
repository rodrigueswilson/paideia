from contextlib import closing
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from anki_evidence import edit_workflow as edits
from anki_evidence.queue import ReviewQueue
from anki_evidence.workbench import ReviewStore, digest


try:
    supported_anki = version("anki") == edits.BACKEND_VERSION
except PackageNotFoundError:
    supported_anki = False


@unittest.skipUnless(supported_anki, "Requires the verified Anki backend")
class EditWorkflowTest(unittest.TestCase):
    def setUp(self):
        from anki.collection import Collection

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "collection.anki2"
        self.run = self.root / "run"
        self.review_db = self.root / "reviews.sqlite"
        with closing(Collection(str(self.path))) as col:
            deck = col.decks.id("Course::Evidence")
            model = col.models.by_name("Basic")
            notes = []
            for front, back in [("Original prompt", "Original answer"), ("Other prompt", "Other answer")]:
                note = col.new_note(model)
                note["Front"], note["Back"], note.tags = front, back, ["retained"]
                col.add_note(note, deck)
                notes.append(note.id)
            self.target, self.other = notes
            card = col.get_card(col.card_ids_of_note(self.target)[0])
            card.type, card.queue, card.due, card.ivl, card.reps = 2, 2, 55, 14, 3
            col.update_card(card)
            col.db.execute("INSERT INTO revlog VALUES (?,?,?,?,?,?,?,?,?)",
                           1000, card.id, -1, 3, 14, 7, 2500, 500, 1)
        self.baseline = edits.state(self.path)
        self.store = ReviewStore(self.review_db)
        self.store.inventory(self.path, "Course\x1fEvidence")
        self.prior_claim = self.store.add_claim(self.target, "Prior wording.", "paraphrase")
        self.unrelated_claim = self.store.add_claim(self.other, "Unrelated claim.", "paraphrase")
        info = edits.inspect_deck(self.path, "Course::Evidence")
        fingerprint = next(n["expected_fingerprint"] for n in info["eligible_notes"] if n["note_id"] == self.target)
        self.assertEqual(fingerprint, digest("Original prompt\x1fOriginal answer"))
        self.batch = self.root / "batch.json"
        self.batch.write_text(json.dumps({
            "schema_version": 1, "deck": "Course::Evidence", "edits": [
                {"action": "update", "note_id": self.target, "expected_fingerprint": fingerprint,
                 "fields": {"Back": "Revised answer"}, "revised_claims": ["Revised wording."]},
                {"action": "add", "from_note_id": self.target, "expected_fingerprint": fingerprint,
                 "fields": {"Front": "Split prompt", "Back": "Split answer"},
                 "revised_claims": ["Split wording."]},
            ],
        }), encoding="utf-8")
        self.preview = edits.rehearse(self.path, self.batch, self.run)

    def approve(self):
        edits.approve(self.run, self.preview["sha256"], "Reviewer")

    def test_requires_approval_and_rejects_modified_rehearsal(self):
        self.assertEqual(edits.state(self.path), self.baseline)
        with self.assertRaises(FileNotFoundError):
            edits.apply(self.run, self.review_db)
        with self.assertRaises(ValueError):
            edits.approve(self.run, "wrong digest", "Reviewer")
        self.approve()
        path = self.run / "rehearsal.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            edits.apply(self.run, self.review_db)
        self.assertEqual(edits.state(self.path), self.baseline)

    def test_apply_preserves_history_and_can_retry_queue_without_reapplying(self):
        self.approve()
        with patch.object(ReviewStore, "enqueue_revisions", side_effect=OSError("simulated queue error")):
            with self.assertRaisesRegex(OSError, "simulated queue error"):
                edits.apply(self.run, self.review_db)
        self.assertTrue((self.run / "applied.json").is_file())
        after = edits.state(self.path)
        self.assertEqual(after["reviews"], self.baseline["reviews"])
        self.assertEqual(after["cards"][:2], self.baseline["cards"])
        self.assertEqual(len(after["cards"]), 3)
        receipt = edits.apply(self.run, self.review_db)
        self.assertEqual(edits.state(self.path), after)
        self.assertEqual(len(receipt["claim_ids"]), 2)
        scoped = ReviewQueue(self.store, self.root / "unused.sqlite", [], set(receipt["claim_ids"]))
        self.assertEqual([r[1] for r in scoped.pending()], ["Revised wording.", "Split wording."])
        unscoped = ReviewQueue(self.store, self.root / "unused.sqlite", [])
        self.assertIn(self.unrelated_claim, {r[0] for r in unscoped.pending()})
        with closing(self.store.connect()) as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM claims WHERE claim_id=?", (self.prior_claim,)).fetchone())
        with self.assertRaisesRegex(ValueError, "already has a queue receipt"):
            edits.apply(self.run, self.review_db)

    def test_intervening_schedule_change_blocks_apply(self):
        from anki.collection import Collection

        self.approve()
        with closing(Collection(str(self.path))) as col:
            card = col.get_card(col.card_ids_of_note(self.target)[0])
            card.due += 1
            col.update_card(card)
        changed = edits.state(self.path)
        with self.assertRaisesRegex(ValueError, "changed after rehearsal"):
            edits.apply(self.run, self.review_db)
        self.assertEqual(edits.state(self.path), changed)
        self.assertFalse((self.run / "applied.json").exists())

    def test_failed_backend_readback_undoes_batch(self):
        from shutil import copyfile

        scratch = self.root / "failed-readback.anki2"
        copyfile(self.run / "before.anki2", scratch)
        plan = edits.load(self.run / "rehearsal.json")["plan"]
        with patch.object(edits, "verify", side_effect=ValueError("simulated readback failure")):
            with self.assertRaisesRegex(ValueError, "simulated readback failure"):
                edits.perform(scratch, self.baseline, plan)
        self.assertEqual(edits.state(scratch), self.baseline)
