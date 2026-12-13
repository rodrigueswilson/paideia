from contextlib import closing
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from anki_evidence import edit_workflow as edits
from anki_evidence.expansion import stage_reviewed_additions, verified_additions
from anki_evidence.posts import PostQueue
from anki_evidence.queue import ReviewQueue
from anki_evidence.workbench import ReviewStore, digest, file_sha256
from paideia_pilot.expansion_handoff import handoff_readiness, rebind
from paideia_pilot.frameworks_graph import project_graph
from paideia_pilot.private_feed import open_private_feed, reader_posts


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

    def test_sequential_scoped_handoffs_preserve_unrelated_proposals(self):
        root = self.root

        def save(name, value):
            path = root / name
            path.write_text(json.dumps(value), encoding="utf-8")
            return path

        pdf, source = root / "chapter.pdf", root / "source.sqlite"
        pdf.write_bytes(b"Synthetic attachment for source locator readback.")
        document = file_sha256(pdf)
        with closing(sqlite3.connect(source)) as db, db:
            db.executescript("""
                CREATE TABLE sources(source_id,zotero_item_key,zotero_library_id,title);
                CREATE TABLE source_documents(source_id,document_id,zotero_attachment_key);
                CREATE TABLE extractions(extraction_id,document_id,status);
                CREATE TABLE elements(element_id,extraction_id,kind,local_page,content);
                INSERT INTO sources VALUES ('s','ITEM',1,'Synthetic chapter');
                INSERT INTO elements VALUES ('e','x','text',1,'Synthetic supportive evidence.');
            """)
            db.execute("INSERT INTO source_documents VALUES ('s',?,'PDF')", (document,))
            db.execute("INSERT INTO extractions VALUES ('x',?,'complete')", (document,))
        manifest = save("manifest.json", {"sources": [{"zotero_library_id": 1, "zotero_item_key": "ITEM",
            "zotero_attachment_key": "PDF", "source_sha256": document, "source_pdf": str(pdf)}]})
        save("bibliography.json", [{"zotero_item_key": "ITEM", "document_sha256": document,
                                    "authors": ["Example"], "year": 2026}])
        template = edits.load(self.batch)
        first = template["edits"][1]
        second = first | {"fields": {"Front": "Second prompt", "Back": "Second answer"},
                          "revised_claims": ["Second wording."]}
        rows = [first, second]
        combined = save("combined.json", template | {"edits": rows})
        preview_run = root / "combined"
        edits.rehearse(self.path, combined, preview_run)
        review = {row["revised_claims"][0]: {"rationale": "Exact source reviewed.", "evidence": [
            {"item": "ITEM", "page": 1, "document": document, "extraction": "x", "element": "e",
             "term": "supportive", "note": "Synthetic original checked."}]} for row in rows}
        evidence = ReviewQueue(self.store, source, [manifest])
        revisions, ids = stage_reviewed_additions(preview_run, evidence, review, "Tester")
        topics_path = save("topics.json", {"concepts": {"test": "Test"},
                                           "claims": {claim: ["test"] for claim in ids.values()}})
        editorial = root / "posts.sqlite"
        posts = PostQueue(editorial, evidence, topics=None)
        for text, claim in ids.items():
            rev = posts.enqueue(text, "Read", "What did the evidence say?", [claim])
            posts.decide(rev, "approved", "Editor", "Original checked.")
        config = save("config.json", {"source_db": str(source), "editorial_db": str(editorial),
            "review_db": str(self.review_db), "graph_review_db": str(self.review_db),
            "graph_topics": str(topics_path), "graph_claim_topics": str(topics_path),
            "manifests": [str(manifest)], "bibliography": "bibliography.json",
            "include_graph_posts": True, "proposed_anki_notes": [r["note_id"] for r in revisions]})
        for index, row in enumerate(rows, 1):
            scope = root / f"scope-{index}"
            scope.mkdir()
            batch = save(f"batch-{index}.json", template | {"edits": [row]})
            material = save(f"material-{index}.json", {"claims": {row["revised_claims"][0]:
                                                                  review[row["revised_claims"][0]]}})
            preview = scope / "preview"
            edits.rehearse(self.path, batch, preview)
            self.assertEqual(handoff_readiness(config, preview, material)["unrelated_proposals"], 2 - index)
            local_review = scope / "live-reviews.sqlite"
            edits.backup(Path(edits.load(config)["graph_review_db"]), local_review)
            live = scope / "live"
            plan = edits.rehearse(self.path, batch, live)
            edits.approve(live, plan["sha256"], "Disposable test approver")
            edits.apply(live, local_review)
            result = rebind(config, preview, live, local_review, material, "Editor", activate=True)
            graph, _ = project_graph(open_private_feed(config))
            self.assertEqual(graph["proposed_anki"], 2 - index)
            self.assertEqual(graph["counts"]["anki"], index)
            self.assertEqual(len(reader_posts(open_private_feed(config))), 2)
            self.assertEqual(len(result["revised_posts"]), 1)
            self.assertEqual(edits.state(self.path)["reviews"], self.baseline["reviews"])
