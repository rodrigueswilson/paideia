"""Feed projection and Anki HTTP boundary with synthetic records."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import base64
from io import BytesIO
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from paideia_feed.adapter import project_feed
from paideia_feed.anki import AnkiConnect, AnkiUnavailable, answer_without_front, interleave_anki, plain_answer, plain_front, safe_answer, safe_face
from paideia_feed.corrections import (CLAIM_ID, CONCEPT_ID, OLD, PDF_ID,
                                      POST_ID, REVISED)
from paideia_feed.server import handler_for


POSTS = {"posts": [{"id": "revision-1", "title": "Study post", "objective": "Learn a distinction",
                    "prompt": "Explain it", "claims": [{"text": "Reviewed assertion", "citations": []}],
                    "concepts": [{"title": "Concept A"}]}]}
GRAPH = {
    "nodes": [
        {"id": "claim:1", "kind": "claim", "label": "Reviewed assertion", "status": "supported"},
        {"id": "claim:2", "kind": "claim", "label": "Qualified assertion", "status": "qualified"},
        {"id": "claim:3", "kind": "claim", "label": "Rejected assertion", "status": "rejected"},
        {"id": "concept:a", "kind": "concept", "label": "Concept A",
         "profile": {"definition": "Reviewed definition", "sources": ["pdf:abc"],
                     "example": {"kind": "source", "text": "Example", "sources": ["pdf:abc"]},
                     "practice": "Try it"}},
        {"id": "pdf:abc", "kind": "pdf", "label": "Source title", "authors": ["A. Author"],
         "year": 2024, "page": 3},
    ],
    "edges": [
        {"from": "claim:1", "to": "concept:a", "relation": "ABOUT"},
        {"from": "claim:1", "to": "pdf:abc", "relation": "SUPPORTED_BY"},
    ],
}


class FeedTests(unittest.TestCase):
    def test_study_queue_uses_native_order_and_counts(self):
        def api(method, params=None):
            if method == "scheduling.getQueue":
                self.assertEqual(params, {"fetchLimit": 1})
                return {"cards": [{"cardId": "42", "queue": "learning"}],
                        "newCount": 3, "learningCount": 1, "reviewCount": 2}
            if method == "reviewer.get":
                return {"active": False}
            raise AssertionError(method)
        with (patch.object(AnkiConnect, "call_v1", side_effect=api),
              patch.object(AnkiConnect, "call", return_value=[
                  {"cardId": 42, "deckName": "Test", "question": "<b>Native first</b>", "queue": 1}])):
            queue = AnkiConnect().study_queue()
        self.assertEqual(queue["card"]["id"], 42)
        self.assertEqual(queue["card"]["front"], "Native first")
        self.assertEqual(queue["counts"], {"newCount": 3, "learningCount": 1, "reviewCount": 2})

    def test_study_queue_rejects_invalid_native_card(self):
        with patch.object(AnkiConnect, "call_v1", side_effect=[
            {"cards": [{"cardId": "bad"}], "newCount": 1,
             "learningCount": 0, "reviewCount": 0}, {"active": False}]):
            with self.assertRaises(AnkiUnavailable):
                AnkiConnect().study_queue()

    def test_study_queue_endpoint_returns_native_card(self):
        queue = {"card": {"type": "anki_card", "id": 42, "front": "Synthetic question",
                          "deck": "Test", "state": "learning"},
                 "counts": {"newCount": 0, "learningCount": 1, "reviewCount": 0}}
        with patch.object(AnkiConnect, "study_queue", return_value=queue):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/api/anki/study") as response:
                    self.assertEqual(json.load(response), queue)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_v1_preserves_structured_anki_error_type(self):
        class Reply(BytesIO):
            status = 200
        payload = {"jsonrpc": "2.0", "id": 1,
                   "error": {"code": 1003, "message": "Editor open",
                             "data": {"type": "editorConflict"}}}
        with patch("paideia_feed.anki.urlopen", return_value=Reply(json.dumps(payload).encode())):
            with self.assertRaises(AnkiUnavailable) as caught:
                AnkiConnect().call_v1("reviewer.answer", {"stateToken": "synthetic", "rating": "good"})
        self.assertEqual(caught.exception.code, "editorConflict")

    def test_reviewer_completion_failure_preserves_error_type(self):
        reviewer = {"active": True, "side": "answer", "card": {"id": "99"},
                    "stateToken": "reviewer-token", "answers": [{"rating": "good", "label": "1d"}]}
        def call(method, params=None):
            return {"reviewer.get": reviewer, "reviewer.answer": {"operationId": "op-1"},
                    "operations.get": {"state": "failed", "error": {"data": {"type": "editorConflict"}}}}[method]
        with patch.object(AnkiConnect, "call_v1", side_effect=call):
            with self.assertRaises(AnkiUnavailable) as caught:
                AnkiConnect().grade_reviewer(99, "good", "reviewer-token")
        self.assertEqual(caught.exception.code, "editorConflict")

    def test_learning_grade_refreshes_prediction_before_submitting(self):
        snapshot = {"modifiedAt": "same", "scheduling": {"queue": "learning"}}
        answers = [{"rating": "again", "label": "<1m"},
                   {"rating": "good", "label": "10m"}]
        calls = []
        def api(method, params=None):
            calls.append((method, params))
            if method == "scheduling.predict":
                return {"cardId": "42", "stateToken": "fresh-token", "answers": answers}
            if method == "scheduling.answer":
                return {"cardId": "42", "reviewId": "one-review"}
            raise AssertionError(method)
        with (patch.object(AnkiConnect, "card_review_snapshot", return_value=snapshot),
              patch.object(AnkiConnect, "call_v1", side_effect=api)):
            result = AnkiConnect().grade(42, "again", 3000, snapshot, answers)
        self.assertEqual(result["reviewId"], "one-review")
        self.assertEqual([entry[0] for entry in calls], ["scheduling.predict", "scheduling.answer"])
        self.assertEqual(calls[-1][1]["stateToken"], "fresh-token")

    def test_learning_grade_rejects_changed_card_without_answering(self):
        with (patch.object(AnkiConnect, "card_review_snapshot",
                           return_value={"scheduling": {"queue": "review"}}),
              patch.object(AnkiConnect, "call_v1") as api):
            with self.assertRaises(AnkiUnavailable) as caught:
                AnkiConnect().grade(42, "again", 3000,
                                    {"scheduling": {"queue": "learning"}},
                                    [{"rating": "again", "label": "<1m"}])
        self.assertEqual(caught.exception.code, "conflict")
        api.assert_not_called()

    def test_learning_grade_rejects_changed_choices_without_answering(self):
        snapshot = {"scheduling": {"queue": "learning"}}
        def api(method, params=None):
            if method == "scheduling.predict":
                return {"cardId": "42", "stateToken": "fresh-token",
                        "answers": [{"rating": "again", "label": "2m"}]}
            raise AssertionError("A changed rating must not reach Anki's answer action")
        with (patch.object(AnkiConnect, "card_review_snapshot", return_value=snapshot),
              patch.object(AnkiConnect, "call_v1", side_effect=api) as calls):
            with self.assertRaises(AnkiUnavailable) as caught:
                AnkiConnect().grade(42, "again", 3000, snapshot,
                                    [{"rating": "again", "label": "<1m"}])
        self.assertEqual(caught.exception.code, "conflict")
        self.assertEqual(calls.call_count, 1)

    def test_grade_editor_conflict_has_actionable_response(self):
        review = {"front": "Question", "front_html": "Question", "answer": "Answer",
                  "answer_html": "Answer", "answers": [{"rating": "good", "label": "1d"}],
                  "state_token": "synthetic-token", "reviewer_current": True}
        with (patch.object(AnkiConnect, "card_exists", return_value=True),
              patch.object(AnkiConnect, "is_reviewable", return_value=True),
              patch.object(AnkiConnect, "prepare_review", return_value=review),
              patch.object(AnkiConnect, "session_id", return_value="synthetic-session"),
              patch.object(AnkiConnect, "grade_reviewer",
                           side_effect=AnkiUnavailable("Anki rejected review", "editorConflict")) as grade):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            def post(path, body):
                return urlopen(Request(base + path, json.dumps(body).encode(),
                                       {"Content-Type": "application/json", "Origin": base}))
            try:
                with post("/api/anki/reveal", {"card_id": 99}) as response:
                    permit = json.load(response)["permit"]
                with self.assertRaises(HTTPError) as caught:
                    post("/api/anki/grade", {"permit": permit, "rating": "good", "elapsed_ms": 1000})
                self.assertEqual(caught.exception.code, 409)
                self.assertIn("open card editor", json.load(caught.exception)["error"])
                grade.assert_called_once_with(99, "good", "synthetic-token")
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_safe_card_html_keeps_local_media_and_removes_active_content(self):
        html = ('<div onclick="bad()"><b>Term</b><img src="diagram.png" onerror="bad()">'
                '[sound:spoken.mp3]<script>alert(1)</script>'
                '<img src="https://example.invalid/track.png"><iframe src="evil"></iframe></div>')
        result, media = safe_face(html, 42)
        self.assertIn('<b>Term</b>', result)
        self.assertIn('/api/anki/media?card_id=42&amp;filename=diagram.png', result)
        self.assertIn('<audio controls preload="none"', result)
        self.assertEqual(media, {"diagram.png", "spoken.mp3"})
        for unsafe in ('onclick', 'onerror', 'alert', 'iframe', 'https://'):
            self.assertNotIn(unsafe, result)
        answer = safe_answer('Front', 'Front<hr id=answer><p><i>Back</i><img src="back.png"></p>', 42)
        self.assertNotIn('Front', answer)
        self.assertIn('<i>Back</i>', answer)
        self.assertIn('back.png', answer)
        occlusion = safe_answer('<button>Toggle Masks</button><img src="question.svg"><img src="base.png">',
                                '<button>Toggle Masks</button><img src="answer.svg"><img src="base.png">', 42)
        self.assertIn('answer.svg', occlusion)
        self.assertNotIn('question.svg', occlusion)
        self.assertNotIn('base.png', occlusion)
        self.assertNotIn('Toggle Masks', occlusion)

    def test_media_read_requires_card_reference_and_supported_type(self):
        def v1(method, params=None):
            if method == 'cards.render':
                return {'cardId': '42', 'questionHtml': '<img src="diagram.png">',
                        'answerHtml': '[sound:spoken.mp3]'}
            if method == 'media.get':
                return {'filename': params['filename'], 'data': base64.b64encode(b'PNG fixture').decode()}
            raise AssertionError(method)
        with patch.object(AnkiConnect, 'call_v1', side_effect=v1) as api:
            anki = AnkiConnect()
            self.assertIsNone(anki.media_for_card(42, 'other.png'))
            self.assertIsNone(anki.media_for_card(42, '../diagram.png'))
            self.assertIsNone(anki.media_for_card(42, 'diagram.html'))
            self.assertEqual(anki.media_for_card(42, 'diagram.png'), (b'PNG fixture', 'image/png'))
            self.assertEqual([call.args[0] for call in api.call_args_list],
                             ['cards.render', 'cards.render', 'media.get'])

    def test_media_route_serves_sandboxed_svg_and_rejects_bad_requests(self):
        with patch.object(AnkiConnect, 'media_for_card', side_effect=lambda card_id, filename:
                          (b'<svg/>', 'image/svg+xml') if card_id == 42 and filename == 'mask.svg' else None):
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(base + '/api/anki/media?card_id=42&filename=mask.svg') as response:
                    self.assertEqual(response.read(), b'<svg/>')
                    self.assertEqual(response.headers.get_content_type(), 'image/svg+xml')
                    self.assertTrue(response.headers['Content-Security-Policy'].startswith('sandbox;'))
                for query, status in [('card_id=42&filename=unlinked.svg', 404),
                                      ('card_id=42&filename=mask.svg&extra=1', 400)]:
                    with self.assertRaises(HTTPError) as error:
                        urlopen(base + '/api/anki/media?' + query)
                    self.assertEqual(error.exception.code, status)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_anki_projection_uses_live_ids_and_never_returns_answer(self):
        replies = {
            "cardsInfo": [
                {"cardId": 10, "deckName": "German", "queue": 0, "question": "<div>Haus<br>house</div><script>bad()</script>", "answer": "secret"},
                {"cardId": 11, "deckName": "Other", "queue": -1, "question": "Other deck"},
                {"cardId": 12, "deckName": "German", "queue": 2, "question": "<b>Neu</b>", "answer": "hidden"},
            ],
        }
        def call(action, params=None):
            self.assertEqual(action, "cardsInfo")
            return replies[action]
        def call_v1(method, params=None):
            if method == "cards.search":
                self.assertEqual(params["query"], "")
                return {"ids": ["10", "11", "12"], "nextCursor": None}
            return {"active": False}
        with (patch.object(AnkiConnect, "call", side_effect=call),
              patch.object(AnkiConnect, "call_v1", side_effect=call_v1)):
            cards = AnkiConnect().cards_page()["cards"]
        self.assertEqual([(card["id"], card["state"]) for card in cards],
                         [(10, "new"), (11, "suspended"), (12, "review")])
        self.assertEqual(cards[1]["deck"], "Other")
        self.assertEqual(cards[0]["front"], "Haus house")
        self.assertNotIn("secret", json.dumps(cards))
        self.assertEqual([item["type"] for item in interleave_anki([{"type": "post"}] * 4, cards)],
                         ["post", "post", "post", "anki_card", "post", "anki_card", "anki_card"])
        self.assertEqual(plain_front("<style>hide</style><p>safe</p>"), "safe")
        self.assertEqual(plain_answer("<p>Front</p><hr><div>Back<br>line</div><script>bad()</script>"),
                         "Front\nBack\nline")
        self.assertEqual(answer_without_front("<p>Front</p>", "<p>Front</p><hr><div>Back<br>line</div>"),
                         "Back\nline")
        self.assertEqual(answer_without_front("<p>Front</p>", "<p>Different</p><hr><p>Back</p>"),
                         "Different\nBack")

    def test_anki_unavailable_preserves_frameworks_feed(self):
        projected = project_feed(POSTS, GRAPH)
        with (patch("paideia_feed.server.load_feed", return_value=projected),
              patch.object(AnkiConnect, "cards_page", side_effect=AnkiUnavailable())):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767, "German"))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/api/feed") as response:
                    body = json.load(response)
                self.assertEqual(body["anki"]["state"], "unavailable")
                self.assertEqual(body["counts"]["anki_card"], 0)
                self.assertEqual(body["items"], projected["items"])
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_anki_pages_continue_across_decks_without_card_cap(self):
        projected = project_feed(POSTS, GRAPH)
        def cards_page(cursor=None):
            if cursor is None:
                return {"cards": [{"type": "anki_card", "id": 10, "deck": "German"}],
                        "next_cursor": "opaque-next"}
            self.assertEqual(cursor, "opaque-next")
            return {"cards": [{"type": "anki_card", "id": 11, "deck": "Other"}],
                    "next_cursor": None}
        with (patch("paideia_feed.server.load_feed", return_value=projected),
              patch.object(AnkiConnect, "cards_page", side_effect=cards_page),
              patch.object(AnkiConnect, "deck_names", return_value=["German", "Other"])):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/api/feed") as response:
                    first = json.load(response)
                self.assertEqual(first["anki"]["next_cursor"], "opaque-next")
                self.assertEqual(first["counts"]["anki_card"], 1)
                self.assertEqual(first["anki"]["decks"], ["German", "Other"])
                with urlopen(base + "/api/anki/cards?cursor=opaque-next") as response:
                    second = json.load(response)
                self.assertEqual(second["cards"][0]["deck"], "Other")
                self.assertIsNone(second["next_cursor"])
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_search_combines_exact_deck_state_and_anki_text_across_pages(self):
        queries = []
        def legacy(action, params=None):
            if action == "deckNames":
                return ["German", "German::Verbs", "Other"]
            if action == "cardsInfo":
                return [{"cardId": value, "deckName": "German", "question": "Front"}
                        for value in params["cards"]]
            raise AssertionError(action)
        def v1(method, params=None):
            if method == "cards.search":
                queries.append(params.copy())
                return {"ids": ["10"] if "cursor" not in params else ["11"],
                        "nextCursor": "next" if "cursor" not in params else None}
            return {"active": False}
        with (patch.object(AnkiConnect, "call", side_effect=legacy),
              patch.object(AnkiConnect, "call_v1", side_effect=v1)):
            anki = AnkiConnect()
            first = anki.search_page("1929", "German", "review")
            second = anki.search_page("1929", "German", "review", first["next_cursor"])
            with self.assertRaises(ValueError):
                anki.search_page(deck="Unknown")
            with self.assertRaises(ValueError):
                anki.search_page(state="invalid")
        self.assertEqual([card["id"] for card in first["cards"] + second["cards"]], [10, 11])
        self.assertEqual(queries[0]["query"], '(1929) deck:"German" -deck:"German::*" is:review')
        self.assertEqual(queries[1]["cursor"], "next")

    def test_search_route_validates_and_returns_matching_cards(self):
        def result(text="", deck="", state="", cursor=None):
            self.assertEqual((text, deck, state, cursor), ("1929", "German", "new", None))
            return {"cards": [{"type": "anki_card", "id": 42}], "next_cursor": None}
        with patch.object(AnkiConnect, "search_page", side_effect=result):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/api/anki/search?q=1929&deck=German&state=new") as response:
                    self.assertEqual(json.load(response)["cards"][0]["id"], 42)
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + "/api/anki/search?state=invalid&state=new")
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_active_reviewer_card_precedes_other_cards_and_uses_its_timings(self):
        def legacy(action, params=None):
            if action == "cardsInfo":
                return [{"cardId": value, "deckName": "German", "question": str(value)}
                        for value in params["cards"]]
            raise AssertionError(action)
        reviewer = {"active": True, "side": "answer", "card": {"id": "99", "deck": {"name": "German"}},
                    "stateToken": "reviewer-token", "rendered": {"questionHtml": "Current", "answerHtml": "Current answer"},
                    "answers": [{"rating": "again", "label": "<1m"}, {"rating": "good", "label": "<10m"}]}
        def v1(method, params=None):
            if method == "cards.search":
                return {"ids": ["10", "11"], "nextCursor": "next"}
            return reviewer
        with (patch.object(AnkiConnect, "call", side_effect=legacy),
              patch.object(AnkiConnect, "call_v1", side_effect=v1)):
            anki = AnkiConnect()
            page = anki.cards_page()
            cards = page["cards"]
            self.assertEqual([card["id"] for card in cards], [99, 10, 11])
            self.assertEqual(page["next_cursor"], "next")
            self.assertEqual(interleave_anki([{"type": "post"}], cards)[0]["id"], 99)
            review = anki.prepare_review(99)
            self.assertEqual(review["answer"], "Current answer")
            self.assertEqual(review["answers"], [{"rating": "again", "label": "<1m"},
                                                 {"rating": "good", "label": "<10m"}])
            self.assertTrue(review["reviewer_current"])

    def test_reviewer_grade_waits_for_anki_completion(self):
        reviewer = {"active": True, "side": "answer", "card": {"id": "99"},
                    "stateToken": "reviewer-token", "answers": [{"rating": "good", "label": "1d"}]}
        def call(method, params=None):
            return {"reviewer.get": reviewer, "reviewer.answer": {"operationId": "op-1"},
                    "operations.get": {"state": "succeeded", "result": {"cardId": "99"}}}[method]
        with patch.object(AnkiConnect, "call_v1", side_effect=call) as api:
            result = AnkiConnect().grade_reviewer(99, "good", "reviewer-token")
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual([entry.args[0] for entry in api.call_args_list],
                         ["reviewer.get", "reviewer.answer", "operations.get"])

    def test_nonreviewable_card_reveals_without_rating_or_prediction(self):
        def v1(method, params=None):
            if method == "reviewer.get":
                return {"active": False}
            if method == "cards.render":
                return {"cardId": "42", "questionHtml": "Front", "answerHtml": "Front<br>Back"}
            raise AssertionError(f"Unexpected Anki action: {method}")
        with patch.object(AnkiConnect, "call_v1", side_effect=v1) as api:
            result = AnkiConnect().prepare_review(42, reviewable=False)
        self.assertEqual(result["answer"], "Back")
        self.assertEqual(result["answers"], [])
        self.assertIsNone(result["state_token"])
        self.assertEqual([entry.args[0] for entry in api.call_args_list],
                         ["reviewer.get", "cards.render"])

    def test_open_card_revalidates_and_requires_same_origin(self):
        with (patch.object(AnkiConnect, "card_exists", side_effect=lambda value: value == 10),
              patch.object(AnkiConnect, "call", return_value=True) as action):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767, "German"))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                request = lambda card_id, origin: Request(
                    base + "/api/anki/open", json.dumps({"card_id": card_id}).encode(),
                    {"Content-Type": "application/json", "Origin": origin})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request(10, "http://other.invalid"))
                self.assertEqual(error.exception.code, 403)
                with self.assertRaises(HTTPError) as error:
                    urlopen(request(11, base))
                self.assertEqual(error.exception.code, 409)
                self.assertEqual(action.call_count, 0)
                with urlopen(request(10, base)) as response:
                    self.assertTrue(json.load(response)["opened"])
                self.assertEqual([call.args[0] for call in action.call_args_list],
                                 ["guiBrowse", "guiSelectCard"])
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_review_uses_anki_rating_once_after_reveal(self):
        review = {"front": "Question", "front_html": "Question", "answer": "Question Answer",
                  "answer_html": "Question Answer", "answers": [
            {"rating": "again", "label": "1m"}, {"rating": "good", "label": "1d"}],
            "state_token": "anki-state-token"}
        with (patch.object(AnkiConnect, "card_exists", return_value=True),
              patch.object(AnkiConnect, "is_reviewable", return_value=True),
              patch.object(AnkiConnect, "prepare_review", return_value=review.copy()),
              patch.object(AnkiConnect, "session_id", return_value="synthetic-session"),
              patch.object(AnkiConnect, "undo_last", return_value={"label": "Review", "changed": True}) as undo,
              patch.object(AnkiConnect, "grade", return_value={"cardId": "10"}) as grade):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767, "German"))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            def post(path, body, origin=base):
                return urlopen(Request(base + path, json.dumps(body).encode(),
                                       {"Content-Type": "application/json", "Origin": origin}))
            try:
                with self.assertRaises(HTTPError) as error:
                    post("/api/anki/grade", {"permit": "unknown", "rating": "good", "elapsed_ms": 1000})
                self.assertEqual(error.exception.code, 409)
                with self.assertRaises(HTTPError) as error:
                    post("/api/anki/reveal", {"card_id": 10}, "http://other.invalid")
                self.assertEqual(error.exception.code, 403)
                with post("/api/anki/reveal", {"card_id": 10}) as response:
                    revealed = json.load(response)
                self.assertEqual(revealed["answer"], "Question Answer")
                self.assertNotIn("state_token", revealed)
                with self.assertRaises(HTTPError) as error:
                    post("/api/anki/grade", {"permit": revealed["permit"],
                                             "rating": "easy", "elapsed_ms": 1000})
                self.assertEqual(error.exception.code, 409)
                grade.assert_not_called()
                with post("/api/anki/reveal", {"card_id": 10}) as response:
                    revealed = json.load(response)
                with post("/api/anki/grade", {"permit": revealed["permit"],
                                               "rating": "good", "elapsed_ms": 1500}) as response:
                    graded = json.load(response)
                    self.assertTrue(graded["graded"])
                    self.assertIsInstance(graded["undo"], str)
                grade.assert_called_once_with(10, "good", 1500, None, review["answers"])
                with post("/api/anki/undo", {"token": graded["undo"]}) as response:
                    self.assertEqual(json.load(response)["label"], "Review")
                undo.assert_called_once()
                with self.assertRaises(HTTPError) as error:
                    post("/api/anki/undo", {"token": graded["undo"]})
                self.assertEqual(error.exception.code, 409)
                with self.assertRaises(HTTPError) as error:
                    post("/api/anki/grade", {"permit": revealed["permit"],
                                             "rating": "good", "elapsed_ms": 1500})
                self.assertEqual(error.exception.code, 409)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_card_actions_validate_and_use_native_anki_methods(self):
        with (patch.object(AnkiConnect, "card_exists", return_value=True),
              patch.object(AnkiConnect, "session_id", return_value="synthetic-session"),
              patch.object(AnkiConnect, "set_suspended", return_value=True) as suspend,
              patch.object(AnkiConnect, "set_flag", return_value=True) as flag):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            def post(body):
                return urlopen(Request(base + "/api/anki/card-action", json.dumps(body).encode(),
                                       {"Content-Type": "application/json", "Origin": base}))
            try:
                with self.assertRaises(HTTPError) as error:
                    post({"card_id": 42, "action": "set_flag", "flag": 8})
                self.assertEqual(error.exception.code, 400)
                with self.assertRaises(HTTPError) as error:
                    post({"card_id": 42, "action": "bury"})
                self.assertEqual(error.exception.code, 400)
                with post({"card_id": 42, "action": "set_suspended", "suspended": True}) as response:
                    self.assertTrue(json.load(response)["changed"])
                with post({"card_id": 42, "action": "set_flag", "flag": 3}) as response:
                    self.assertTrue(json.load(response)["changed"])
                suspend.assert_called_once_with(42, True)
                flag.assert_called_once_with(42, 3)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_native_action_results_reject_per_item_failure(self):
        with patch.object(AnkiConnect, "call_v1", return_value={"items": [{"index": 0, "result": {"changed": True}}]}) as api:
            self.assertTrue(AnkiConnect().set_flag(42, 2))
            self.assertEqual(api.call_args.args[0], "cards.setFlags")
            self.assertEqual(api.call_args.args[1], {"ids": ["42"], "flag": 2})
        with patch.object(AnkiConnect, "call_v1", return_value={"items": [{"index": 0, "error": {"message": "fail"}}]}):
            with self.assertRaises(AnkiUnavailable):
                AnkiConnect().set_suspended(42, True)

    def test_native_undo_waits_for_anki_result(self):
        def api(method, params=None):
            if method == "collection.undo":
                return {"operationId": "undo-op"}
            if method == "operations.get":
                self.assertEqual(params, {"operationId": "undo-op"})
                return {"state": "succeeded", "result": {"label": "Suspend Card", "changed": True}}
            raise AssertionError(method)
        with patch.object(AnkiConnect, "call_v1", side_effect=api) as call:
            result = AnkiConnect().undo_last()
        self.assertEqual(result, {"label": "Suspend Card", "changed": True})
        self.assertEqual([entry.args[0] for entry in call.call_args_list],
                         ["collection.undo", "operations.get"])

    def test_source_checked_correction_reaches_all_feed_views(self):
        graph = {"nodes": [
            {"id": CLAIM_ID, "kind": "claim", "label": OLD, "status": "supported"},
            {"id": CONCEPT_ID, "kind": "concept", "label": "Translanguaging reflection",
             "profile": {"definition": OLD, "sources": [PDF_ID]}},
            {"id": PDF_ID, "kind": "pdf", "label": "Translanguaging and Literacies", "page": 14},
        ], "edges": [{"from": CLAIM_ID, "to": PDF_ID, "relation": "SUPPORTED_BY"}]}
        posts = {"posts": [{"id": POST_ID, "title": "Open resources and reflect on languages",
                            "claims": [{"text": OLD, "citations": [{"pages": [14]}]}],
                            "concepts": [{"id": "translanguaging-reflection", "definition": OLD}]}]}
        items = project_feed(posts, graph)["items"]
        claim = next(row for row in items if row["id"] == CLAIM_ID)
        post = next(row for row in items if row["id"] == POST_ID)
        concept = next(row for row in items if row["id"] == CONCEPT_ID)
        for row in (claim, post["claims"][0], post["concepts"][0], concept["profile"]):
            key = "definition" if "definition" in row else "text"
            self.assertEqual(row[key], REVISED)
            self.assertEqual(row["editorial_correction"]["original"], OLD)

        graph["nodes"][2]["page"] = 15
        items = project_feed(posts, graph)["items"]
        claim = next(row for row in items if row["id"] == CLAIM_ID)
        self.assertEqual(claim["text"], OLD)
        self.assertNotIn("editorial_correction", claim)

    def test_interleaves_existing_types_with_status_and_provenance(self):
        data = project_feed(POSTS, GRAPH)
        self.assertEqual(data["counts"], {"post": 1, "claim": 2, "concept": 1})
        self.assertEqual([item["type"] for item in data["items"]], ["post", "claim", "concept", "claim"])
        claim = next(item for item in data["items"] if item.get("id") == "claim:1")
        self.assertEqual(claim["concepts"][0]["label"], "Concept A")
        self.assertEqual(claim["sources"][0]["page"], 3)
        concept = next(item for item in data["items"] if item.get("id") == "concept:a")
        self.assertEqual(concept["profile"]["sources"][0]["pdf_id"], "pdf:abc")
        self.assertNotIn("Rejected assertion", [item.get("text") for item in data["items"]])

    def test_http_is_read_only_and_requires_loopback_host(self):
        projected = project_feed(POSTS, GRAPH)
        with patch("paideia_feed.server.load_feed", return_value=projected):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/api/feed") as response:
                    body = json.load(response)
                    self.assertEqual(body["counts"], projected["counts"])
                    self.assertEqual(body["source_port"], 8767)
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(base + "/api/feed", b"{}", {"Content-Type": "application/json"}))
                self.assertEqual(error.exception.code, 405)
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(base + "/api/feed", headers={"Host": "other.invalid"}))
                self.assertEqual(error.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)

    def test_unavailable_source_returns_clear_error(self):
        with patch("paideia_feed.server.load_feed", side_effect=OSError("synthetic failure")):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(8767))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with self.assertRaises(HTTPError) as error:
                    urlopen(f"http://127.0.0.1:{server.server_port}/api/feed")
                self.assertEqual(error.exception.code, 503)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
