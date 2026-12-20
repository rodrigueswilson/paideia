"""Disposable loopback feed for browser review-flow checks; never connects to Anki."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import time
from unittest.mock import patch

import paideia_feed.server as feed_server


CARDS = [
    {"type": "anki_card", "id": card_id, "deck": "Synthetic UX Test", "state": "new",
     "front": f"Synthetic question {card_id}?", "front_html": f"Synthetic question {card_id}?",
     "flag": 0, "reviewer_current": False}
    for card_id in (101, 102, 103)
]


class FakeAnki:
    graded: list[tuple[int, str]] = []
    search_delay = 0.0
    fail_grade_once = False
    fail_grade_editor_conflict = False
    fail_search_once = False
    paginate_search = False

    def __init__(self, port: int = 8765):
        pass

    def cards_page(self, cursor=None):
        return {"cards": CARDS, "next_cursor": None}

    def search_page(self, query="", deck="", state="", cursor=None):
        if type(self).fail_search_once:
            type(self).fail_search_once = False
            raise feed_server.AnkiUnavailable("Synthetic search interruption")
        if self.search_delay:
            time.sleep(self.search_delay)
        if self.paginate_search:
            return {"cards": CARDS[2:] if cursor else CARDS[:2],
                    "next_cursor": None if cursor else "synthetic-next"}
        return {"cards": CARDS, "next_cursor": None}

    def study_queue(self):
        remaining = [card for card in CARDS if card["id"] not in {card_id for card_id, _ in self.graded}]
        return {"card": remaining[0] if remaining else None,
                "counts": {"newCount": len(remaining), "learningCount": 0, "reviewCount": 0}}

    def deck_names(self):
        return ["Synthetic UX Test"]

    def card_exists(self, card_id):
        return card_id in {101, 102, 103}

    def is_reviewable(self, card_id):
        return self.card_exists(card_id)

    def prepare_review(self, card_id, reviewable=True):
        return {"front": f"Synthetic question {card_id}?",
                "front_html": f"Synthetic question {card_id}?",
                "answer": f"Synthetic answer {card_id}.",
                "answer_html": f"Synthetic answer {card_id}.",
                "answers": [{"rating": "again", "label": "1m"},
                            {"rating": "good", "label": "1d"}],
                "state_token": f"synthetic-{card_id}", "reviewer_current": False}

    def session_id(self):
        return "synthetic-session"

    def grade(self, card_id, rating, elapsed_ms, card_snapshot, answers):
        if type(self).fail_grade_editor_conflict:
            type(self).fail_grade_editor_conflict = False
            raise feed_server.AnkiUnavailable("Synthetic editor conflict", "editorConflict")
        if type(self).fail_grade_once:
            type(self).fail_grade_once = False
            raise feed_server.AnkiUnavailable("Synthetic grade interruption")
        self.graded.append((card_id, rating))
        return {"cardId": str(card_id)}

    def undo_last(self):
        if self.graded:
            self.graded.pop()
            return {"label": "Synthetic review", "changed": True}
        return {"label": "", "changed": False}


def synthetic_feed(_port):
    return {"items": [], "counts": {"post": 0, "claim": 0, "concept": 0}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--search-delay", type=float, default=0.0)
    parser.add_argument("--fail-grade-once", action="store_true")
    parser.add_argument("--fail-grade-editor-conflict", action="store_true")
    parser.add_argument("--fail-search-once", action="store_true")
    parser.add_argument("--paginate-search", action="store_true")
    args = parser.parse_args()
    FakeAnki.search_delay = max(0.0, min(args.search_delay, 3.0))
    FakeAnki.fail_grade_once = args.fail_grade_once
    FakeAnki.fail_grade_editor_conflict = args.fail_grade_editor_conflict
    FakeAnki.fail_search_once = args.fail_search_once
    FakeAnki.paginate_search = args.paginate_search
    with (patch.object(feed_server, "AnkiConnect", FakeAnki),
          patch.object(feed_server, "load_feed", synthetic_feed)):
        server = ThreadingHTTPServer(("127.0.0.1", 8795), feed_server.handler_for(8767))
        print("Synthetic review fixture: http://127.0.0.1:8795/", flush=True)
        try:
            server.serve_forever()
        finally:
            server.server_close()
