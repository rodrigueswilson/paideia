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


    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]

    def test_a_repeated_decision_is_not_recorded_again(self):
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision="accept", definitions=self.members("c1"),
                         reviewer="owner", shown_at=R.now())
        self.assertEqual(self.count(), 3)
        # saving the same page again, or a double click, adds nothing
        self.assertEqual(R.review_concept(self.db, concept_id="c1", revision="rev1", decision="accept",
                                          definitions=self.members("c1"), reviewer="owner", shown_at=R.now()), [])
        self.assertEqual(R.review_concept(self.db, concept_id="c1", revision="rev1", decision=None,
                                          definitions=self.members("c1"), reviewer="owner"), [])
        self.assertEqual(self.count(), 3)
        # a different rationale or a different decision is recorded
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision="accept", definitions={},
                         reviewer="owner", rationale="checked p. 12")
        R.review_concept(self.db, concept_id="c1", revision="rev1", decision="defer", definitions={}, reviewer="owner")
        self.assertEqual(self.count(), 5)
        self.assertEqual(R.concept_detail(self.db, "c1")["status"], "deferred")
        # a different reject reason is a new decision
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o",
                         reason="too_generic")
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o",
                         reason="too_generic")
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="reject", definitions={}, reviewer="o",
                         reason="not_a_concept")
        self.assertEqual(self.count(), 7)

    def test_a_repeat_on_a_changed_concept_is_still_refused_as_stale(self):
        R.review_concept(self.db, concept_id="c2", revision="rev2", decision="defer", definitions={}, reviewer="owner")
        self.db.execute("UPDATE concepts SET revision='rev2b' WHERE concept_id='c2'")
        with self.assertRaisesRegex(ValueError, "changed after it was shown"):
            R.review_concept(self.db, concept_id="c2", revision="rev2", decision="defer", definitions={},
                             reviewer="owner")

    def test_a_repeated_merge_decision_is_not_recorded_again(self):
        merge = R.merge_queue(self.db)[0]
        args = dict(merge_id=merge["merge_id"], revision=merge["revision"], decision="merge", reviewer="owner")
        self.assertTrue(R.review_merge(self.db, keep="c1", **args))
        self.assertEqual(R.review_merge(self.db, keep="c1", **args), "")
        self.assertTrue(R.review_merge(self.db, keep="c2", **args))  # keeping the other concept is a new decision
        self.assertEqual(self.count(), 2)


class CitationTest(unittest.TestCase):
    def zotero(self, creators):
        attachments = S.Attachments(True)
        attachments._get = lambda url: json.dumps({"data": {"creators": creators}}).encode()
        return attachments

    def test_citation_names_authors_year_title_and_page(self):
        names = self.zotero([{"creatorType": "author", "lastName": "Jarvis", "firstName": "Scott"},
                             {"creatorType": "author", "lastName": "Pavlenko"},
                             {"creatorType": "editor", "lastName": "Ignored"}]).authors("AAAA0001")
        self.assertEqual(names, ["Jarvis", "Pavlenko"])
        self.assertEqual(S.citation(names, 2008, "Crosslinguistic <influence>", "12"),
                         "Jarvis &amp; Pavlenko (2008). <i>Crosslinguistic &lt;influence&gt;</i>, p. 12.")
        self.assertEqual(S.author_list(["A"]), "A")
        self.assertEqual(S.author_list(["A", "B", "C"]), "A, B & C")
        self.assertEqual(S.author_list(list("ABCDEF")), "A, B, C et al.")
        self.assertEqual(S.citation(["A"], None, None, None), "A (n.d.). <i>Untitled</i>, p. ?.")

    def test_editors_stand_in_when_no_author_is_named(self):
        self.assertEqual(self.zotero([{"creatorType": "editor", "lastName": "Gleason"},
                                      {"creatorType": "editor", "lastName": "Ratner"}]).authors("K"),
                         ["Gleason", "Ratner (Eds.)"])
        self.assertEqual(self.zotero([{"creatorType": "editor", "name": "Council"}]).authors("K"), ["Council (Ed.)"])
        self.assertEqual(self.zotero([]).authors("K"), [])

    def test_unreachable_zotero_is_said_and_retried(self):
        attachments = S.Attachments(True)

        def down(url):
            raise OSError("refused")

        attachments._get = down
        self.assertIsNone(attachments.authors("K"))
        self.assertIn("not loaded from Zotero", S.citation(None, 2001, "T", "3"))
        attachments._get = lambda url: json.dumps({"data": {"creators": [{"creatorType": "author", "lastName": "Odlin"}]}}).encode()
        self.assertEqual(attachments.authors("K"), ["Odlin"])
        self.assertIsNone(S.Attachments(False).authors("K"))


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


    def test_quotes_only_save_says_the_concept_is_still_open(self):
        fields, page = self.form("/concept/c1")
        self.assertIn("the concept stays open", page)
        origin = {"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://{self.host}"}
        body = urlencode({**fields, "def0": "accept", "decision": "", "reviewer": "owner"})
        for _ in range(2):  # the second save repeats the first and is accepted without a new row
            response, _ = self.request("POST", "/concept/c1", body, origin)
            self.assertEqual(response.status, 303)
            self.assertEqual(response.getheader("Location"), "/concept/c1?saved=here")
        response, page = self.request("GET", "/concept/c1?saved=here")
        self.assertIn("The concept is still open", page)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 2)  # d1 and d2 once each

    def test_a_carried_over_decision_counts_and_says_so(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            R.ensure_schema(db)
            decision_id = "dec-old"  # made before the definition moved, so written as a row here
            db.execute("""INSERT INTO decisions (decision_id, target_kind, target_id, revision, decision, reviewer,
                          decided_at) VALUES (?,?,?,?,?,?,?)""", (decision_id, "concept_definition", "d3",
                                                                   "old-revision", "accept", "owner", "2026-12-20"))
            current = R.current_revision(db, "concept_definition", "d3")
            db.execute("INSERT INTO decision_carryovers VALUES (?,?,?,?,?,?,?,?)",
                       (decision_id, "concept_definition", "d3", "old-revision", current,
                        "D-071 unit migration", "test", "2026-12-21T00:00:00+00:00"))
            db.commit()
            self.assertTrue(R.repeats(db, "concept_definition", "d3", current, "accept"))
        _, page = self.form("/concept/c1")
        self.assertIn("Decision carried over: D-071 unit migration", page)
        self.assertIn('<span class="tag status-accepted">accepted</span></legend>', page)

    def test_quote_citation_shows_author_year_title_and_page(self):
        _, page = self.form("/concept/c1")
        self.assertIn("(2008). <i>Transfer Book</i>, p. 12.", page)
        self.assertIn("Author not loaded from Zotero", page)  # Zotero lookups are off in these tests


    def test_next_link_does_not_claim_a_save(self):
        response, _ = self.request("GET", "/next")
        self.assertEqual(response.status, 303)
        self.assertEqual(response.getheader("Location"), "/concept/c1")


    def test_a_closed_connection_is_ignored_quietly(self):
        handler = self.server.RequestHandlerClass
        original = handler._get

        def aborted(self):
            raise ConnectionAbortedError(10053, "aborted by the browser")

        handler._get = aborted
        try:
            conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
            conn.request("GET", "/", headers={"Host": self.host})
            with self.assertRaises(Exception):  # no error page is attempted on the closed connection
                conn.getresponse()
            conn.close()
        finally:
            handler._get = original
        response, _ = self.request("GET", "/")
        self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main()
