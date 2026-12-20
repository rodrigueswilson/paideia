"""Concept review (D-042): decisions bound to exact revisions, and the loopback review server's guards."""

from __future__ import annotations

from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import urlencode

from corpus import concept_review as R
from corpus import concept_review_server as S

TEXT = "Negative transfer is the use of a first-language pattern where the second language differs. More text here."
QUOTE = TEXT[:93]

SCHEMA = """
CREATE TABLE extractions (extraction_id TEXT PRIMARY KEY, document_id TEXT);
CREATE TABLE documents (document_id TEXT PRIMARY KEY, page_count INTEGER);
INSERT INTO documents VALUES ('doc1', 30), ('doc2', 20);
CREATE TABLE source_meta (document_id TEXT PRIMARY KEY, zotero_item_key TEXT NOT NULL, title TEXT, item_type TEXT,
                          year INTEGER, doi TEXT, batch TEXT);
CREATE TABLE units (unit_id TEXT PRIMARY KEY, extraction_id TEXT, text TEXT, node_ids_json TEXT, locators_json TEXT);
CREATE TABLE nodes (node_id TEXT PRIMARY KEY, text TEXT, pages_json TEXT, boxes_json TEXT);
CREATE TABLE pages (document_id TEXT, local_page INTEGER, printed_page_label TEXT, reviewed_folio TEXT, pdf_text TEXT);
CREATE TABLE concepts (concept_id TEXT PRIMARY KEY, pref_label TEXT NOT NULL, lang TEXT NOT NULL DEFAULT 'en',
    scope_note TEXT, norm_key TEXT NOT NULL, origin TEXT NOT NULL, status TEXT NOT NULL, revision TEXT NOT NULL,
    stats_json TEXT, seed_refs_json TEXT, run_id TEXT, created_at TEXT NOT NULL);
CREATE TABLE concept_aliases (alias_id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, label TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'en', kind TEXT NOT NULL, origin TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE concept_definitions (definition_id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, concept_revision TEXT NOT NULL,
    unit_id TEXT NOT NULL, char_start INTEGER NOT NULL, char_end INTEGER NOT NULL, quote TEXT NOT NULL,
    strength TEXT NOT NULL, origin TEXT NOT NULL, search_rank INTEGER, status TEXT NOT NULL DEFAULT 'candidate',
    run_id TEXT NOT NULL);
CREATE TABLE concept_merges (merge_id TEXT PRIMARY KEY, concept_a TEXT NOT NULL, concept_b TEXT NOT NULL,
    method TEXT NOT NULL, score REAL, status TEXT NOT NULL, run_id TEXT);
CREATE TABLE concept_merge_verdicts (merge_id TEXT PRIMARY KEY, relation TEXT NOT NULL, broader_id TEXT, run_id TEXT NOT NULL);
INSERT INTO extractions VALUES ('x1', 'doc1'), ('x2', 'doc2');
INSERT INTO source_meta VALUES ('doc1', 'AAAA0001', 'Transfer Book', 'book', 2008, NULL, NULL),
                               ('doc2', 'BBBB0002', 'Transfer Paper', 'journalArticle', 2020, NULL, NULL);
INSERT INTO pages VALUES ('doc1', 1, '12', NULL, ''), ('doc2', 1, '75', NULL, '');
INSERT INTO concepts VALUES
    ('c1', 'negative transfer', 'en', NULL, 'negative transfer', 'extracted', 'candidate', 'rev1', NULL, NULL, NULL, 'now'),
    ('c2', 'interference', 'en', NULL, 'interference', 'agent', 'candidate', 'rev2', NULL, NULL, NULL, 'now'),
    ('c3', 'transfer', 'en', NULL, 'transfer', 'extracted', 'candidate', 'rev3', NULL, NULL, NULL, 'now');
INSERT INTO concept_merges VALUES ('0123456789abcdef', 'c1', 'c2', 'embedding', 0.9, 'candidate', 'r'),
                                  ('fedcba9876543210', 'c1', 'c3', 'embedding', 0.8, 'candidate', 'r');
INSERT INTO concept_merge_verdicts VALUES ('0123456789abcdef', 'same', NULL, 'r'),
                                          ('fedcba9876543210', 'related', NULL, 'r');
"""


def make_store(path) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        locators = json.dumps([{"page": 1, "charspan": None}])
        db.executemany("INSERT INTO units VALUES (?,?,?,?,?)",
                       [("u1", "x1", TEXT, "[]", locators), ("u2", "x2", TEXT, "[]", locators)])
        rows = [("d1", "c1", "u1", QUOTE, "defines", "local"), ("d2", "c1", "u1", QUOTE, "defines", "agent"),
                ("d3", "c1", "u2", QUOTE, "partial", "agent"), ("d4", "c2", "u2", TEXT[:40], "partial", "agent")]
        db.executemany("INSERT INTO concept_definitions VALUES (?,?,?,?,0,?,?,?,?,NULL,'candidate','run')",
                       [(i, c, {"c1": "rev1", "c2": "rev2"}[c], u, len(q), q, s, o) for i, c, u, q, s, o in rows])
        db.commit()


class ConceptReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "store.sqlite"
        make_store(self.path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        R.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def members(self, concept_id, index=0):
        group = R.grouped_definitions(self.db, concept_id)[index]
        return {m["definition_id"]: ("accept", m["revision"]) for m in group["members"]}

    def test_queue_puts_concepts_defined_in_more_sources_first(self):
        queue = R.concept_queue(self.db)
        self.assertEqual([(c["concept_id"], c["n_sources"], c["status"]) for c in queue],
                         [("c1", 2, "candidate"), ("c2", 1, "candidate")])  # c3 has no definition

    def test_same_quote_from_two_finders_is_one_entry_and_one_decision_covers_both(self):
        groups = R.grouped_definitions(self.db, "c1")
        self.assertEqual([(len(g["members"]), g["found_by"], g["page"]) for g in groups],
                         [(2, ["agent", "local"], "12"), (1, ["agent"], "75")])
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision=None, definitions=self.members("c1"),
                         reviewer="owner")
        self.assertEqual(R.grouped_definitions(self.db, "c1")[0]["status"], "accepted")

    def test_accepting_a_concept_needs_an_accepted_definition_and_writes_nothing_otherwise(self):
        with self.assertRaisesRegex(ValueError, "at least one definition"):
            R.review_concept(self.db, concept_id="c1", revision="rev1", decision="accept", definitions={},
                             reviewer="owner")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision="accept", definitions=self.members("c1"),
                         reviewer="owner", shown_at=R.now())
        self.assertEqual(R.concept_detail(self.db, "c1")["status"], "accepted")
        detail = json.loads(self.db.execute("SELECT detail_json FROM decisions WHERE target_kind='concept'").fetchone()[0])
        self.assertIn("elapsed_s", detail)
        # the candidate rows themselves are never changed
        self.assertEqual(self.db.execute("SELECT status FROM concepts WHERE concept_id='c1'").fetchone()[0], "candidate")

    def test_stale_revision_is_refused_and_a_changed_concept_is_open_again(self):
        with self.assertRaisesRegex(ValueError, "changed after it was shown"):
            R.review_concept(self.db, concept_id="c2", revision="old", decision="defer", definitions={}, reviewer="owner")
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="defer", definitions={}, reviewer="owner")
        self.assertEqual(R.concept_detail(self.db, "c2")["status"], "deferred")
        self.db.execute("UPDATE concepts SET revision='rev2b' WHERE concept_id='c2'")
        self.assertEqual(R.concept_detail(self.db, "c2")["status"], "candidate")

    def test_reject_needs_a_reason_and_other_needs_a_rationale(self):
        with self.assertRaisesRegex(ValueError, "reason"):
            R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o")
        with self.assertRaisesRegex(ValueError, "rationale"):
            R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o",
                             reason="other")
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o",
                         reason="too_generic")
        self.assertEqual(R.concept_detail(self.db, "c2")["status"], "rejected")

    def test_definition_of_another_concept_is_refused(self):
        with self.assertRaisesRegex(ValueError, "does not belong"):
            R.review_concept(self.db, concept_id="c2", revision="rev2", decision=None,
                             definitions={"d1": ("accept", "x")}, reviewer="owner")

    def test_merge_queue_scope_and_merge_names_the_kept_concept(self):
        queue = R.merge_queue(self.db)
        self.assertEqual([m["merge_id"] for m in queue], ["0123456789abcdef"])  # "related" is not queued
        merge = queue[0]
        with self.assertRaisesRegex(ValueError, "which concept to keep"):
            R.review_merge(self.db, merge_id=merge["merge_id"], revision=merge["revision"], decision="merge",
                           reviewer="owner")
        R.review_merge(self.db, merge_id=merge["merge_id"], revision=merge["revision"], decision="merge",
                       reviewer="owner", keep="c1")
        self.assertEqual(R.merge_queue(self.db)[0]["status"], "merged")
        self.assertEqual(R.progress(self.db)["merges"]["merged"], 1)
        # a concept revision change reopens the pair
        self.db.execute("UPDATE concepts SET revision='rev2b' WHERE concept_id='c2'")
        self.assertEqual(R.merge_queue(self.db)[0]["status"], "candidate")


class ReviewServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "store.sqlite"
        make_store(self.path)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        self.port = self.server.server_port
        self.server.RequestHandlerClass = S.make_handler(self.path, self.port, "owner", S.Attachments(False))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host = f"127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        all_headers = {"Host": self.host, **(headers or {})}
        conn.request(method, path, body=body, headers=all_headers)
        response = conn.getresponse()
        data = response.read().decode("utf-8", errors="replace")
        conn.close()
        return response, data

    def form(self, path):
        response, page = self.request("GET", path)
        self.assertEqual(response.status, 200)
        return dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', page)), page

    def test_get_needs_the_exact_host_and_pages_carry_a_strict_csp(self):
        response, _ = self.request("GET", "/", headers={"Host": "localhost:1"})
        self.assertEqual(response.status, 403)
        response, page = self.request("GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn("default-src 'none'", response.getheader("Content-Security-Policy"))
        # "no-referrer" would make browsers send Origin: null on form posts, which the Origin check refuses
        self.assertEqual(response.getheader("Referrer-Policy"), "same-origin")
        self.assertIn("negative transfer", page)
        self.assertNotIn("<script", page)

    def test_post_needs_origin_and_token(self):
        fields, _ = self.form("/concept/c2")
        body = urlencode({**fields, "decision": "defer", "reviewer": "owner"})
        form_headers = {"Content-Type": "application/x-www-form-urlencoded"}
        response, _ = self.request("POST", "/concept/c2", body, form_headers)  # no Origin
        self.assertEqual(response.status, 403)
        response, _ = self.request("POST", "/concept/c2", urlencode({**fields, "token": "x", "decision": "defer",
                                                                    "reviewer": "owner"}),
                                   {**form_headers, "Origin": f"http://{self.host}"})
        self.assertEqual(response.status, 403)
        response, _ = self.request("POST", "/concept/c2", body, {**form_headers, "Origin": f"http://{self.host}"})
        self.assertEqual(response.status, 303)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT target_id, decision FROM decisions").fetchall(), [("c2", "defer")])

    def test_accept_through_the_form_and_errors_are_shown(self):
        fields, page = self.form("/concept/c1")
        origin = {"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://{self.host}"}
        response, page = self.request("POST", "/concept/c1", urlencode({**fields, "decision": "accept",
                                                                        "reviewer": "owner"}), origin)
        self.assertEqual(response.status, 400)
        self.assertIn("Accept at least one definition", page)
        response, _ = self.request("POST", "/concept/c1", urlencode({**fields, "def0": "accept", "decision": "accept",
                                                                    "reviewer": "owner"}), origin)
        self.assertEqual(response.status, 303)
        self.assertEqual(response.getheader("Location"), "/concept/c2?saved=next")
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT target_kind, target_id, decision FROM decisions ORDER BY target_kind, target_id")
            self.assertEqual(rows.fetchall(), [("concept", "c1", "accept"), ("concept_definition", "d1", "accept"),
                                               ("concept_definition", "d2", "accept")])


if __name__ == "__main__":
    unittest.main()
