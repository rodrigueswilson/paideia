import hashlib
from contextlib import closing
from http.client import HTTPConnection
from http.server import HTTPServer, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from anki_evidence.edit_workflow import backup
from anki_evidence.post_packet import write_packet
from anki_evidence.posts import PostQueue, markdown
from anki_evidence.queue import ReviewQueue, make_handler
from anki_evidence.workbench import ReviewStore, digest
from paideia_pilot.core import Store
from paideia_pilot.frameworks_graph import project_graph
from paideia_pilot.private_feed import open_private_feed, reader_posts
from paideia_pilot.server import handler_for


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.anki = root / "copy.anki2"
        self.source = root / "sources.sqlite"
        self.pdf = root / "fixture.pdf"
        self.pdf.write_bytes(b"synthetic document identity fixture")
        digest = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        with closing(sqlite3.connect(self.anki)) as db, db:
            db.create_collation("unicase", lambda a, b: (a > b) - (a < b))
            db.executescript("""
                CREATE TABLE decks(id INTEGER, name TEXT COLLATE unicase);
                CREATE TABLE cards(id INTEGER, nid INTEGER, did INTEGER, odid INTEGER);
                CREATE TABLE notes(id INTEGER, flds TEXT);
                INSERT INTO decks VALUES(1,'Deck');
                INSERT INTO cards VALUES(2,3,1,0);
                INSERT INTO notes VALUES(3,'Question' || char(31) || 'Answer');
            """)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.executescript("""
                CREATE TABLE sources(source_id TEXT,zotero_item_key TEXT,zotero_library_id INTEGER,title TEXT);
                CREATE TABLE source_documents(source_id TEXT,document_id TEXT,zotero_attachment_key TEXT);
                CREATE TABLE extractions(extraction_id TEXT,document_id TEXT,status TEXT);
                CREATE TABLE elements(element_id TEXT,extraction_id TEXT,kind TEXT,local_page INTEGER,content TEXT);
                INSERT INTO sources VALUES ('source','TESTKEY',1,'Synthetic source');
                INSERT INTO elements VALUES ('element','v1','text',1,'A test concept appears here.');
            """)
            db.execute("INSERT INTO source_documents VALUES ('source',?,'TESTPDF')", (digest,))
            db.execute("INSERT INTO extractions VALUES ('v1',?,'complete')", (digest,))
        self.store = ReviewStore(root / "review.sqlite")
        self.store.inventory(self.anki, "Deck")
        self.claim = self.store.add_claim(3, "A test concept appears.", "paraphrase")
        self.store.mark_decomposed(3)

    def review(self, candidate, stance="supports", page=1):
        return self.store.review(self.source, self.claim, candidate, self.pdf,
                                 stance, "Synthetic attestation", "Tester", checked_page=page)

    def test_match_requires_review_and_draft_rejects_conflict(self):
        candidate = self.store.search(self.source, self.claim, ["test concept"])[0]["candidate_id"]
        self.store.search(self.source, self.claim, ["test concept"])
        self.assertEqual(self.store.summary()["candidates"], 1)
        with self.assertRaises(ValueError):
            self.store.decide(self.source, self.claim, "supported", "Match only", "Tester")
        with self.assertRaises(ValueError):
            self.review(candidate, page=2)
        self.review(candidate)
        self.store.decide(self.source, self.claim, "supported", "Checked page", "Tester")
        self.assertIn("local PDF p. 1", self.store.draft(self.source, "Title", "Objective", [self.claim]))
        self.review(candidate, "contradicts")
        with self.assertRaises(ValueError):
            self.store.draft(self.source, "Title", "Objective", [self.claim])

    def test_search_matches_across_extraction_line_breaks(self):
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("UPDATE elements SET content='A test\n  concept appears here.'")
        matches = self.store.search(self.source, self.claim, ["test concept"])
        self.assertEqual([(row["element_id"], row["local_page"]) for row in matches], [("element", 1)])

    def test_chapter_citation_maps_local_book_and_printed_pages(self):
        root = self.pdf.parent
        manifest = root / "chapter.json"
        source = {"zotero_library_id": 1, "zotero_item_key": "TESTKEY",
                  "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf),
                  "source_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
                  "original_book_item_key": "BOOKKEY", "original_pdf_start": 180,
                  "printed_page_start": 159}
        manifest.write_text(json.dumps({"sources": [source]}), encoding="utf-8")
        queue = ReviewQueue(self.store, self.source, [manifest])
        self.assertEqual(queue.citation_pages("TESTKEY", source["source_sha256"], 7),
                         {"chapter_pdf_page": 7, "book_pdf_page": 186, "printed_page": 165})
        self.assertIsNone(queue.citation_pages("OTHER", source["source_sha256"], 7))
        source["original_pdf_start"] = None
        manifest.write_text(json.dumps({"sources": [source]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "page starts"):
            ReviewQueue(self.store, self.source, [manifest])

    def test_changed_source_and_card_invalidate_review(self):
        candidate = self.store.search(self.source, self.claim, ["concept"])[0]["candidate_id"]
        self.review(candidate)
        self.store.decide(self.source, self.claim, "supported", "Checked page", "Tester")
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("UPDATE elements SET local_page=2")
        with self.assertRaises(ValueError):
            self.store.draft(self.source, "Title", "Objective", [self.claim])
        with closing(sqlite3.connect(self.anki)) as db, db:
            db.execute("UPDATE notes SET flds='Changed'")
        self.assertEqual(self.store.inventory(self.anki, "Deck")["changed_cards"], 1)
        with self.assertRaises(ValueError):
            self.store.search(self.source, self.claim, ["concept"])
        self.assertNotEqual(self.store.add_claim(3, "A test concept appears.", "paraphrase"), self.claim)

    def test_queue_opens_original_and_records_separate_review_and_outcome(self):
        manifest = self.pdf.parent / "manifest.json"
        manifest.write_text(json.dumps({"sources": [{
            "zotero_library_id": 1, "zotero_item_key": "TESTKEY",
            "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf),
            "source_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
        }]}), encoding="utf-8")
        queue = ReviewQueue(self.store, self.source, [manifest])
        with HTTPServer(("127.0.0.1", 0), None) as server:
            port = server.server_port
            server.RequestHandlerClass = make_handler(queue, port)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"/claim/{self.claim}"
                origin = f"http://127.0.0.1:{port}"

                def request(method, path, **fields):
                    with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
                        conn.request(method, path, urlencode(fields) if fields else None,
                                     {"Origin": origin})
                        response = conn.getresponse()
                        return response.status, response.read()

                self.assertIn(b"1 pending", request("GET", "/")[1])
                token = re.search(rb'name="token" value="([^"]+)"', request("GET", base)[1])[1].decode()
                self.assertEqual(request("POST", base, action="search", token="wrong", terms="concept")[0], 403)
                self.assertEqual(request("POST", base, action="search", token=token, terms="concept")[0], 303)
                candidate = queue.candidates(self.claim)[0][0]
                page = f"{base}/candidate/{candidate}"
                self.assertIn(b"#page=1", request("GET", page)[1])
                self.assertEqual(request("GET", f"{base}/pdf/{candidate}"), (200, self.pdf.read_bytes()))
                fields = {"token": token, "reviewer": "Tester", "rationale": "Synthetic check"}
                self.assertEqual(request("POST", base, action="decide", status="supported", **fields)[0], 400)
                self.assertEqual(request("POST", page, action="review", stance="supports", **fields)[0], 400)
                self.assertEqual(request("POST", page, action="review", stance="supports", checked="yes", **fields)[0], 303)
                self.assertIn(b"1 pending", request("GET", "/")[1])
                self.assertEqual(request("POST", base, action="decide", status="supported", **fields)[0], 303)
                self.assertIn(b"0 pending", request("GET", "/")[1])
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_graph_uses_current_card_review_without_replacing_approved_post(self):
        root = self.pdf.parent
        manifest = root / "manifest.json"
        document = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        manifest.write_text(json.dumps({"sources": [{
            "zotero_library_id": 1, "zotero_item_key": "TESTKEY",
            "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf), "source_sha256": document,
        }]}), encoding="utf-8")
        candidate = self.store.search(self.source, self.claim, ["test concept"])[0]
        self.review(candidate["candidate_id"])
        self.store.decide(self.source, self.claim, "supported", "Old review", "Reviewer")
        profile = {"definition": "Test definition", "definition_sources": [
            {"claim_id": self.claim, "item": "TESTKEY", "page": 1}],
            "example": {"kind": "illustrative", "text": "Test example"}, "practice": "Test practice"}
        assignments = {self.claim: ["test"]}
        topics = ({"test": "Test"}, assignments, {"test": profile})
        editorial = root / "posts.sqlite"
        posts = PostQueue(editorial, ReviewQueue(self.store, self.source, [manifest]), topics=topics)
        old_post = posts.enqueue("Test post", "Recall", "What happened?", [self.claim], concepts=["test"])
        posts.decide(old_post, "approved", "Editor", "Approved wording")

        current_db = root / "current.sqlite"
        backup(self.store.path, current_db)
        current = ReviewStore(current_db)
        supported, qualified = current.enqueue_revisions("Deck", [{
            "note_id": 3, "card_id": 2, "before_fingerprint": digest("Question\x1fAnswer"),
            "fields": ["Current question", "Current answer"],
            "revised_claims": ["A narrower claim", "A claim with an uncertain detail"],
        }])
        for cid, stance, status in [(supported, "supports", "supported"), (qualified, "qualifies", "qualified")]:
            match = current.search(self.source, cid, ["test concept"])[0]
            current.review(self.source, cid, match["candidate_id"], self.pdf, stance, "Source note", "Reviewer",
                           checked_page=1)
            current.decide(self.source, cid, status, "Current review", "Reviewer")

        config = root / "feed.json"
        for name, data in {
            "feed.json": {"editorial_db": editorial.name, "review_db": self.store.path.name,
                          "source_db": self.source.name, "manifests": [manifest.name], "bibliography": "bib.json",
                          "graph_topics": "topics.json", "graph_review_db": current_db.name,
                          "graph_claim_topics": "current-topics.json"},
            "bib.json": [{"zotero_item_key": "TESTKEY", "document_sha256": document,
                          "authors": ["Test Author"], "year": 2016}],
            "topics.json": {"concepts": topics[0], "claims": assignments, "profiles": topics[2]},
            "current-topics.json": {"concepts": topics[0], "claims": {supported: ["test"]}},
        }.items():
            (root / name).write_text(json.dumps(data), encoding="utf-8")
        feed = open_private_feed(config)
        graph, _ = project_graph(feed)
        self.assertEqual([post["id"] for post in reader_posts(feed)], [old_post])
        [claim] = [node for node in graph["nodes"] if node["kind"] == "claim"]
        self.assertEqual(claim["id"], f"claim:{supported}")
        self.assertTrue(claim["evidence"])
        card = next(node for node in graph["nodes"] if node["kind"] == "anki")
        self.assertEqual((card["label"], card["qualifications"]), ("Current question", ["Current review"]))
        self.assertIn({"from": claim["id"], "relation": "RELATED_POST", "to": f"post:{old_post}"}, graph["edges"])
        feed.proposed_notes = frozenset({3})
        preview, _ = project_graph(feed)
        self.assertEqual((preview["counts"]["anki"], preview["proposed_anki"]), (0, 1))
        proposal = next(node for node in preview["nodes"] if node["kind"] == "anki_proposal")
        self.assertEqual(proposal["label"], "Current question")
        self.assertNotIn("card_id", proposal)
        self.assertNotIn("note_id", proposal)
        self.assertIn({"from": claim["id"], "relation": "PROPOSED_PRACTICE", "to": proposal["id"]}, preview["edges"])

    def test_study_post_feed_requires_current_evidence_and_exact_approval(self):
        manifest = self.pdf.parent / "manifest.json"
        manifest.write_text(json.dumps({"sources": [{
            "zotero_library_id": 1, "zotero_item_key": "TESTKEY",
            "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf),
            "source_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
        }]}), encoding="utf-8")
        posts = PostQueue(self.pdf.parent / "posts.sqlite", ReviewQueue(self.store, self.source, [manifest]))
        with self.assertRaisesRegex(ValueError, "current, unconflicted"):
            posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim])
        candidate = self.store.search(self.source, self.claim, ["test concept"])[0]["candidate_id"]
        self.review(candidate)
        self.store.decide(self.source, self.claim, "supported", "Original checked", "Reviewer")
        first = posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim])
        second = posts.enqueue("Revised title", "Recall the concept", "Can you recall it?", [self.claim])
        payload, status, *_ = posts.get(first)
        self.assertEqual(status, "pending")
        self.assertIn("original PDF p. 1", markdown(payload, first, status))
        self.assertEqual(posts.feed(), [])
        with self.assertRaisesRegex(ValueError, "manually approved"):
            posts.verify_feed(first)
        proof = posts.decide(first, "approved", "Editor", "Checked wording and page")
        self.assertEqual(proof, {"revision": first, "feed_verified": True, "claims": 1, "citations": 1})
        posts.decide(second, "changes_requested", "Editor", "The title needs work")
        self.assertEqual([row["revision"] for row in posts.feed()], [first])
        reference = {"claim_id": self.claim, "item": "TESTKEY", "page": 1}
        bridge = {
            "definition": "A source-based definition.", "definition_sources": [reference],
            "example": {"kind": "illustrative", "text": "A made-up classroom situation."},
            "practice": "Try it in a lesson.",
        }
        posts.topics = ({"test": "Test concept"}, {self.claim: ["test"]}, {"test": bridge})
        replacement = posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim],
                                    concepts=["test"], supersedes=first)
        self.assertEqual([row["revision"] for row in posts.feed()], [first])
        self.assertTrue(posts.decide(replacement, "approved", "Editor", "Reviewed the definition")["feed_verified"])
        [current] = posts.feed()
        self.assertEqual(current["revision"], replacement)
        self.assertEqual(current["concepts"][0]["example"]["citations"], [])
        self.assertEqual(current["concepts"][0]["citations"][0]["pdf_page"], 1)
        bridge["definition"] = "Edited but unreviewed definition."
        self.assertEqual([row["revision"] for row in posts.feed()], [first])
        competing = posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim],
                                  concepts=["test"], supersedes=first)
        with self.assertRaisesRegex(ValueError, "already has an approved replacement"):
            posts.decide(competing, "approved", "Editor", "Checked the amended definition")
        bridge["example"] = {"kind": "source", "text": "A sourced example.", "sources": [reference],
                             "interpretation": "A possible reading of the example."}
        refreshed = posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim],
                                  concepts=["test"], supersedes=replacement)
        self.assertTrue(posts.decide(refreshed, "approved", "Editor", "Checked the amended definition")["feed_verified"])
        self.assertEqual([row["revision"] for row in posts.feed()], [refreshed])
        payload, status, *_ = posts.get(refreshed)
        self.assertIn("**Interpretation:** A possible reading of the example.", markdown(payload, refreshed, status))
        bridge["example"]["interpretation"] = "Changed after editorial approval."
        self.assertEqual([row["revision"] for row in posts.feed()], [first])
        self.pdf.write_bytes(b"changed source bytes")
        self.assertEqual(posts.feed(), [])
        with self.assertRaisesRegex(ValueError, "Approval is recorded"):
            posts.verify_feed(first)

    def test_editorial_packet_groups_claims_and_does_not_record_approval(self):
        manifest = self.pdf.parent / "manifest.json"
        manifest.write_text(json.dumps({"sources": [{
            "zotero_library_id": 1, "zotero_item_key": "TESTKEY",
            "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf),
            "source_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
        }]}), encoding="utf-8")
        second = self.store.add_claim(3, "A <second> claim.", "paraphrase")
        for claim in (self.claim, second):
            candidate = self.store.search(self.source, claim, ["test concept"])[0]["candidate_id"]
            self.store.review(self.source, claim, candidate, self.pdf, "supports",
                              "Original checked", "Reviewer", checked_page=1)
            self.store.decide(self.source, claim, "supported", "Original checked", "Reviewer")
        posts = PostQueue(self.pdf.parent / "posts.sqlite", ReviewQueue(self.store, self.source, [manifest]))
        revision = posts.enqueue("Test post", "Recall the concept", "Can you recall it?", [self.claim, second])
        packet = self.pdf.parent / "packet.html"
        with (patch("anki_evidence.post_packet.shutil.which", return_value="pdftoppm"),
              patch("anki_evidence.post_packet.render_page", return_value=b"image bytes") as render):
            result = write_packet(posts, revision, packet)
        render.assert_called_once()
        self.assertEqual((result["pages"], result["verified_documents"], result["claims"]), (1, 1, 2))
        html = packet.read_text(encoding="utf-8")
        self.assertIn("Verified PDF SHA-256", html)
        self.assertIn("A &lt;second&gt; claim.", html)
        self.assertEqual(posts.get(revision)[1], "pending")
        self.assertEqual(posts.feed(), [])
        self.pdf.write_bytes(b"changed source bytes")
        with self.assertRaisesRegex(ValueError, "PDF missing or changed"):
            write_packet(posts, revision, self.pdf.parent / "stale.html")

    def test_private_app_reader_serves_only_current_approved_posts(self):
        root = self.pdf.parent
        manifest = root / "manifest.json"
        manifest.write_text(json.dumps({"sources": [{
            "zotero_library_id": 1, "zotero_item_key": "TESTKEY",
            "zotero_attachment_key": "TESTPDF", "source_pdf": str(self.pdf),
            "source_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
            "original_book_item_key": "BOOKKEY", "original_pdf_start": 100,
            "printed_page_start": 79,
        }]}), encoding="utf-8")
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("INSERT INTO elements VALUES ('another-element','v1','text',3,'A test concept also appears here.')")
        for candidate in self.store.search(self.source, self.claim, ["test concept"]):
            self.review(candidate["candidate_id"], page=candidate["local_page"])
        self.store.decide(self.source, self.claim, "supported", "Original checked", "Reviewer")
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("INSERT INTO elements VALUES ('unreviewed','v1','text',1,'Unreviewed same-page text.')")
        posts = PostQueue(root / "posts.sqlite", ReviewQueue(self.store, self.source, [manifest]))
        approved = posts.enqueue("Approved post", "Recall the concept", "Can you recall it?", [self.claim])
        posts.enqueue("Pending post", "Recall the concept", "Can you recall it?", [self.claim])
        posts.decide(approved, "approved", "Editor", "Checked the wording and page")
        approved_payload, approved_status, *_ = posts.get(approved)
        self.assertIn("chapter PDF p. 1; book PDF p. 100 (printed p. 79)",
                      markdown(approved_payload, approved, approved_status, posts.evidence.citation_pages))
        bibliography = root / "bibliography.json"
        bibliography.write_text(json.dumps([{
            "zotero_item_key": "TESTKEY",
            "document_sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
            "authors": ["First Author", "Second Author"], "year": 2014,
        }]), encoding="utf-8")
        config = root / "feed.json"
        topics = root / "topics.json"
        ref = {"claim_id": self.claim, "item": "TESTKEY", "page": 1}
        topics.write_text(json.dumps({
            "concepts": {"test-concept": "Test concept"}, "claims": {self.claim: ["test-concept"]},
            "profiles": {"test-concept": {
                "definition": "A reviewed definition.", "definition_sources": [ref],
                "example": {"kind": "source", "text": "An example found in the PDF.", "sources": [ref]},
                "practice": "Use a small classroom example.",
            }},
        }), encoding="utf-8")
        config.write_text(json.dumps({
            "editorial_db": "posts.sqlite", "review_db": self.store.path.name,
            "source_db": self.source.name, "manifests": ["manifest.json"], "bibliography": bibliography.name,
            "graph_topics": topics.name,
        }), encoding="utf-8")
        feed = open_private_feed(config)
        with closing(feed.queue.connect()) as db, self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            db.execute("DELETE FROM posts")
        pilot = Store(root / "pilot.sqlite")
        with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(pilot, feed)) as server:
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
                    conn.request("GET", "/frameworks")
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"Practice recall", response.read())
                    conn.request("GET", "/api/frameworks")
                    response = conn.getresponse()
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    payload = json.loads(response.read())
                    self.assertTrue(payload["knowledge_graph"])
                    [post] = payload["posts"]
                    self.assertEqual(post["id"], approved)
                    self.assertEqual(post["prompt"], "Can you recall it?")
                    self.assertEqual(post["claims"][0]["citations"], [{
                        "authors": ["First Author", "Second Author"], "year": 2014,
                        "title": "Synthetic source", "pages": [1, 3],
                        "chapter_pages": [1, 3], "book_pages": [100, 102],
                        "printed_pages": [79, 81],
                    }])
                    self.assertNotIn(str(root), repr(post))
                    identity, info = feed.bibliography.popitem()
                    conn.request("GET", "/api/frameworks")
                    missing = conn.getresponse()
                    self.assertEqual(missing.status, 503)
                    missing.read()
                    feed.bibliography[identity] = info
                    conn.request("GET", "/api/frameworks/graph")
                    graph = json.loads(conn.getresponse().read())
                    self.assertEqual(graph["counts"], {"concept": 1, "claim": 1, "pdf": 2, "post": 1, "anki": 1})
                    self.assertEqual(graph["unassigned"], 0)
                    self.assertEqual({edge["from"] for edge in graph["edges"]}, {f"claim:{self.claim}"})
                    self.assertEqual({edge["relation"] for edge in graph["edges"]},
                                     {"ABOUT", "SUPPORTED_BY", "TAUGHT_IN", "PRACTICED_BY"})
                    claim = next(node for node in graph["nodes"] if node["kind"] == "claim")
                    self.assertEqual(claim["reasoning"], "Original checked")
                    self.assertIn(f"post:{approved}", {node["id"] for node in graph["nodes"]})
                    self.assertNotIn(str(root), repr(graph))
                    pdf = next(node for node in graph["nodes"] if node["kind"] == "pdf")
                    self.assertEqual((pdf["page"], pdf["book_pdf_page"], pdf["printed_page"]),
                                     (1, 100, 79))
                    profile = next(node["profile"] for node in graph["nodes"] if node["kind"] == "concept")
                    self.assertEqual(profile["definition"], "A reviewed definition.")
                    page_one = next(node["id"] for node in graph["nodes"] if node["kind"] == "pdf" and node["page"] == 1)
                    page_three = next(node["id"] for node in graph["nodes"] if node["kind"] == "pdf" and node["page"] == 3)
                    self.assertEqual(claim["evidence"], {
                        page_one: {"page_notes": ["Synthetic attestation"], "passages": ["A test concept appears here."]},
                        page_three: {"page_notes": ["Synthetic attestation"], "passages": ["A test concept also appears here."]},
                    })
                    self.assertEqual(profile["sources"], [page_one])
                    self.assertEqual(profile["example"]["sources"], [page_one])
                    path = f"/api/frameworks/graph/pdf/{pdf['id'][4:]}"
                    conn.request("GET", path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader("Content-Type"), "application/pdf")
                    self.assertEqual(response.read(), self.pdf.read_bytes())
                    self.pdf.write_bytes(b"changed source bytes")
                    conn.request("GET", "/api/frameworks")
                    self.assertEqual(json.loads(conn.getresponse().read()), {"posts": [], "knowledge_graph": True})
                    conn.request("GET", path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 404)
                    response.read()
                self.assertEqual(pilot.summary()["attempts"], 0)
            finally:
                server.shutdown()
                thread.join(timeout=3)
