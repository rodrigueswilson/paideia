"""Collection-wide AnkiConnect projection and Anki-owned review. No collection file access."""

from __future__ import annotations

from html.parser import HTMLParser
from html import escape
import base64
import binascii
import json
import mimetypes
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen


SEARCH_PAGE_SIZE = 100  # Transport batch; nextCursor continues through the entire collection.
INFO_BATCH_SIZE = 25
MEDIA_LIMIT = 8_000_000
FACE_TAGS = {"b", "strong", "i", "em", "u", "s", "p", "div", "span", "br", "hr",
             "ul", "ol", "li", "table", "thead", "tbody", "tr", "td", "th",
             "ruby", "rt", "rp", "sup", "sub", "blockquote", "pre", "code", "img", "audio", "video"}
VOID_TAGS = {"br", "hr", "img"}
SKIP_TAGS = {"script", "style", "iframe", "object", "embed", "svg", "form", "button"}
SOUND = re.compile(r"\[sound:([^\]/\\\x00]+)\]")
MEDIA_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml",
               "audio/mpeg", "audio/ogg", "audio/wav", "audio/webm", "audio/mp4",
               "video/mp4", "video/webm"}
SEARCH_STATES = {"due": "is:due", "new": "is:new", "learning": "is:learn",
                 "review": "is:review", "suspended": "is:suspended", "buried": "is:buried"}


class AnkiUnavailable(Exception):
    def __init__(self, message: str = "Anki unavailable", code: str | None = None):
        super().__init__(message)
        self.code = code


def _api_error_type(value) -> str | None:
    if not isinstance(value, dict):
        return None
    data = value.get("data")
    return data.get("type") if isinstance(data, dict) and isinstance(data.get("type"), str) else None


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "button"}:
            self.hidden += 1
        elif not self.hidden and tag in {"br", "div", "p", "li", "hr"}:
            self.parts.append("\n\n" if tag == "hr" else "\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "button"} and self.hidden:
            self.hidden -= 1
        elif not self.hidden and tag in {"div", "p", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain_front(html: str) -> str:
    parser = _PlainText()
    parser.feed(html)
    return " ".join("".join(parser.parts).split())[:1500]


def plain_answer(html: str) -> str:
    parser = _PlainText()
    parser.feed(html)
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)[:6000]


def answer_without_front(question_html: str, answer_html: str) -> str:
    """Remove only an exact leading repeat of the rendered question."""
    question = plain_answer(question_html)
    answer = plain_answer(answer_html)
    if question and answer.startswith(question + "\n"):
        return answer[len(question) + 1:]
    return "" if question and answer == question else answer


def media_url(card_id: int, filename: str) -> str:
    return "/api/anki/media?" + urlencode({"card_id": card_id, "filename": filename})


class _SafeFace(HTMLParser):
    """Keep structural card markup and local media; discard scripts and active content."""

    def __init__(self, card_id: int):
        super().__init__(convert_charrefs=True)
        self.card_id = card_id
        self.parts: list[str] = []
        self.media: set[str] = set()
        self.skipped: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skipped.append(tag)
            return
        if self.skipped or tag not in FACE_TAGS:
            return
        if tag in {"img", "audio", "video"}:
            values = dict(attrs)
            filename = values.get("src", "")
            if not valid_media_filename(filename):
                return
            self.media.add(filename)
            url = escape(media_url(self.card_id, filename), quote=True)
            if tag == "img":
                alt = escape(values.get("alt", ""), quote=True)[:300]
                self.parts.append(f'<img src="{url}" alt="{alt}" loading="lazy">')
            else:
                self.parts.append(f'<{tag} controls preload="none" src="{url}">')
        else:
            self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if self.skipped:
            if tag == self.skipped[-1]:
                self.skipped.pop()
            return
        if tag in FACE_TAGS and tag not in VOID_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self.skipped:
            return
        position = 0
        for match in SOUND.finditer(data):
            self.parts.append(escape(data[position:match.start()]))
            filename = match.group(1)
            if valid_media_filename(filename):
                self.media.add(filename)
                url = escape(media_url(self.card_id, filename), quote=True)
                self.parts.append(f'<audio controls preload="none" src="{url}"></audio>')
            position = match.end()
        self.parts.append(escape(data[position:]))


def valid_media_filename(filename: str) -> bool:
    return (isinstance(filename, str) and 0 < len(filename) <= 255
            and filename not in {".", ".."} and "/" not in filename and "\\" not in filename
            and not any(ord(char) < 32 for char in filename))


def safe_face(html: str, card_id: int) -> tuple[str, set[str]]:
    parser = _SafeFace(card_id)
    parser.feed(html)
    return "".join(parser.parts), parser.media


def safe_answer(question_html: str, answer_html: str, card_id: int) -> str:
    separator = re.search(r"<hr\b[^>]*\bid\s*=\s*['\"]?answer['\"]?[^>]*>", answer_html, re.I)
    if separator:
        body = answer_html[separator.end():]
    elif answer_html.startswith(question_html):
        body = answer_html[len(question_html):]
    else:
        text = escape(answer_without_front(question_html, answer_html))
        question_media = safe_face(question_html, card_id)[1]
        extra_media = []
        for match in re.finditer(r"<(?:img|audio|video)\b[^>]*>|\[sound:[^\]]+\]", answer_html, re.I):
            fragment, filenames = safe_face(match.group(), card_id)
            if filenames - question_media:
                extra_media.append(fragment)
                question_media.update(filenames)
        return text + "".join(extra_media)
    return safe_face(body, card_id)[0]


class AnkiConnect:
    def __init__(self, port: int = 8765):
        self.port = port

    def call(self, action: str, params: dict | None = None):
        body = json.dumps({"action": action, "version": 6, "params": params or {}}).encode()
        request = Request(f"http://127.0.0.1:{self.port}/", data=body,
                          headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=3) as response:
                if response.status != 200:
                    raise AnkiUnavailable("AnkiConnect returned an error")
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise AnkiUnavailable("AnkiConnect response is too large")
            payload = json.loads(raw)
            if not isinstance(payload, dict) or payload.get("error") is not None:
                raise AnkiUnavailable("AnkiConnect action failed")
            return payload["result"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise AnkiUnavailable("AnkiConnect is unavailable") from error

    def call_v1(self, method: str, params: dict | None = None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                           "params": params or {}}).encode()
        request = Request(f"http://127.0.0.1:{self.port}/api/v1", data=body,
                          headers={"Content-Type": "application/json"}, method="POST")
        max_response = 11_000_000 if method == "media.get" else 2_000_000
        try:
            with urlopen(request, timeout=5) as response:
                if response.status != 200:
                    raise AnkiUnavailable("AnkiConnect returned an error")
                raw = response.read(max_response + 1)
            if len(raw) > max_response:
                raise AnkiUnavailable("AnkiConnect response is too large")
            payload = json.loads(raw)
            if not isinstance(payload, dict) or payload.get("id") != 1:
                raise AnkiUnavailable("AnkiConnect returned an invalid response")
            if "error" in payload:
                raise AnkiUnavailable("AnkiConnect action failed", _api_error_type(payload["error"]))
            return payload["result"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise AnkiUnavailable("AnkiConnect is unavailable") from error

    def prepare_review(self, card_id: int, reviewable: bool = True) -> dict:
        reviewer = self._reviewer_card(card_id)
        if reviewer:
            if reviewer.get("side") == "question":
                self.call_v1("reviewer.showAnswer", {"stateToken": reviewer["stateToken"]})
                reviewer = self._reviewer_card(card_id)
            if not reviewer or reviewer.get("side") != "answer":
                raise AnkiUnavailable("Anki reviewer state changed")
            rendered = reviewer.get("rendered")
            answers = self._answers(reviewer.get("answers"))
            if not isinstance(rendered, dict) or not answers:
                raise AnkiUnavailable("Anki reviewer state is invalid")
            return {"front": plain_front(rendered["questionHtml"]),
                    "front_html": safe_face(rendered["questionHtml"], card_id)[0],
                    "answer": answer_without_front(rendered["questionHtml"], rendered["answerHtml"]),
                    "answer_html": safe_answer(rendered["questionHtml"], rendered["answerHtml"], card_id),
                    "answers": answers, "state_token": reviewer["stateToken"],
                    "reviewer_current": True}
        rendered = self.call_v1("cards.render", {"id": str(card_id)})
        if (not isinstance(rendered, dict) or rendered.get("cardId") != str(card_id)
                or not isinstance(rendered.get("questionHtml"), str)
                or not isinstance(rendered.get("answerHtml"), str)):
            raise AnkiUnavailable("Anki card render is invalid")
        if not reviewable:
            return {"front": plain_front(rendered["questionHtml"]),
                    "front_html": safe_face(rendered["questionHtml"], card_id)[0],
                    "answer": answer_without_front(rendered["questionHtml"], rendered["answerHtml"]),
                    "answer_html": safe_answer(rendered["questionHtml"], rendered["answerHtml"], card_id),
                    "answers": [], "state_token": None, "reviewer_current": False}
        card_snapshot = self.card_review_snapshot(card_id)
        prediction = self.call_v1("scheduling.predict", {"cardId": str(card_id)})
        if (not isinstance(prediction, dict) or prediction.get("cardId") != str(card_id)
                or not isinstance(prediction.get("stateToken"), str)
                or not isinstance(prediction.get("answers"), list)):
            raise AnkiUnavailable("Anki review state is invalid")
        answers = self._answers(prediction["answers"])
        if not answers:
            raise AnkiUnavailable("Anki has no available rating for this card")
        return {"front": plain_front(rendered["questionHtml"]),
                "front_html": safe_face(rendered["questionHtml"], card_id)[0],
                "answer": answer_without_front(rendered["questionHtml"], rendered["answerHtml"]),
                "answer_html": safe_answer(rendered["questionHtml"], rendered["answerHtml"], card_id),
                "answers": answers, "state_token": prediction["stateToken"],
                "reviewer_current": False, "card_snapshot": card_snapshot}

    def card_review_snapshot(self, card_id: int) -> dict:
        card = self.call_v1("cards.get", {"id": str(card_id)})
        if not isinstance(card, dict) or card.get("id") != str(card_id):
            raise AnkiUnavailable("Anki card state is invalid")
        return {key: card.get(key) for key in ("noteId", "deck", "homeDeck", "templateIndex",
                                               "modifiedAt", "scheduling")}

    @staticmethod
    def _answers(values) -> list[dict]:
        if not isinstance(values, list):
            return []
        return [{"rating": value["rating"], "label": value["label"]}
                for value in values if isinstance(value, dict)
                and value.get("rating") in {"again", "hard", "good", "easy"}
                and isinstance(value.get("label"), str)]

    def _reviewer_card(self, card_id: int) -> dict | None:
        state = self.call_v1("reviewer.get")
        if (isinstance(state, dict) and state.get("active") is True
                and isinstance(state.get("card"), dict)
                and state["card"].get("id") == str(card_id)
                and isinstance(state.get("stateToken"), str)):
            return state
        return None

    def grade(self, card_id: int, rating: str, elapsed_ms: int,
              card_snapshot: dict, answers: list[dict]) -> dict:
        if self.card_review_snapshot(card_id) != card_snapshot:
            raise AnkiUnavailable("Anki card changed since reveal", "conflict")
        # Learning-card predictions depend on the clock. Refresh the token immediately
        # before submission, while ensuring the user still sees the same choices.
        prediction = self.call_v1("scheduling.predict", {"cardId": str(card_id)})
        if (not isinstance(prediction, dict) or prediction.get("cardId") != str(card_id)
                or not isinstance(prediction.get("stateToken"), str)
                or self._answers(prediction.get("answers")) != answers):
            raise AnkiUnavailable("Anki rating choices changed since reveal", "conflict")
        result = self.call_v1("scheduling.answer", {
            "cardId": str(card_id), "rating": rating,
            "stateToken": prediction["stateToken"], "elapsedMs": elapsed_ms,
        })
        if not isinstance(result, dict):
            raise AnkiUnavailable("Anki did not confirm the review")
        return result

    def grade_reviewer(self, card_id: int, rating: str, state_token: str) -> dict:
        state = self._reviewer_card(card_id)
        if not state or state.get("side") != "answer" or state.get("stateToken") != state_token:
            raise AnkiUnavailable("Anki reviewer state changed")
        if rating not in {answer["rating"] for answer in self._answers(state.get("answers"))}:
            raise AnkiUnavailable("Anki no longer offers this rating")
        handle = self.call_v1("reviewer.answer", {"stateToken": state_token, "rating": rating})
        if not isinstance(handle, dict) or not isinstance(handle.get("operationId"), str):
            raise AnkiUnavailable("Anki did not start the review")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            operation = self.call_v1("operations.get", {"operationId": handle["operationId"]})
            if not isinstance(operation, dict):
                raise AnkiUnavailable("Anki review result is invalid")
            if operation.get("state") == "succeeded":
                return operation
            if operation.get("state") in {"failed", "cancelled"}:
                raise AnkiUnavailable("Anki rejected the review", _api_error_type(operation.get("error")))
            time.sleep(0.05)
        raise AnkiUnavailable("Anki review completion is unconfirmed")

    def card_exists(self, card_id: int) -> bool:
        card = self.call_v1("cards.get", {"id": str(card_id)})
        return isinstance(card, dict) and card.get("id") == str(card_id)

    def session_id(self) -> str:
        collection = self.call_v1("collection.get")
        if not isinstance(collection, dict) or not isinstance(collection.get("session"), str):
            raise AnkiUnavailable("Anki collection session is invalid")
        return collection["session"]

    def set_suspended(self, card_id: int, suspended: bool) -> bool:
        result = self.call_v1("cards.setSuspended", {"ids": [str(card_id)], "suspended": suspended})
        return self._single_change(result)

    def set_flag(self, card_id: int, flag: int) -> bool:
        result = self.call_v1("cards.setFlags", {"ids": [str(card_id)], "flag": flag})
        return self._single_change(result)

    @staticmethod
    def _single_change(result: dict) -> bool:
        if (not isinstance(result, dict) or not isinstance(result.get("items"), list)
                or len(result["items"]) != 1 or not isinstance(result["items"][0], dict)
                or result["items"][0].get("index") != 0
                or not isinstance(result["items"][0].get("result"), dict)
                or not isinstance(result["items"][0]["result"].get("changed"), bool)):
            raise AnkiUnavailable("Anki did not confirm the card change")
        return result["items"][0]["result"]["changed"]

    def undo_last(self) -> dict:
        handle = self.call_v1("collection.undo")
        if not isinstance(handle, dict) or not isinstance(handle.get("operationId"), str):
            raise AnkiUnavailable("Anki did not start undo")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            operation = self.call_v1("operations.get", {"operationId": handle["operationId"]})
            if not isinstance(operation, dict):
                raise AnkiUnavailable("Anki undo result is invalid")
            if operation.get("state") == "succeeded":
                result = operation.get("result")
                if (not isinstance(result, dict) or not isinstance(result.get("changed"), bool)
                        or not isinstance(result.get("label"), str)):
                    raise AnkiUnavailable("Anki undo result is invalid")
                return result
            if operation.get("state") in {"failed", "cancelled"}:
                raise AnkiUnavailable("Anki rejected undo")
            time.sleep(0.05)
        raise AnkiUnavailable("Anki undo completion is unconfirmed")

    def media_for_card(self, card_id: int, filename: str) -> tuple[bytes, str] | None:
        if not valid_media_filename(filename):
            return None
        mime = mimetypes.guess_type(filename)[0]
        if mime not in MEDIA_TYPES:
            return None
        rendered = self.call_v1("cards.render", {"id": str(card_id)})
        if not isinstance(rendered, dict) or rendered.get("cardId") != str(card_id):
            return None
        referenced = set()
        for face in ("questionHtml", "answerHtml"):
            if isinstance(rendered.get(face), str):
                referenced.update(safe_face(rendered[face], card_id)[1])
        if filename not in referenced:
            return None
        value = self.call_v1("media.get", {"filename": filename})
        if not isinstance(value, dict) or value.get("filename") != filename or not isinstance(value.get("data"), str):
            raise AnkiUnavailable("Anki returned invalid media")
        if len(value["data"]) > MEDIA_LIMIT * 4 // 3 + 4:
            raise AnkiUnavailable("Anki media exceeds feed size limit")
        try:
            data = base64.b64decode(value["data"], validate=True)
        except (ValueError, binascii.Error) as error:
            raise AnkiUnavailable("Anki returned invalid media") from error
        if len(data) > MEDIA_LIMIT:
            raise AnkiUnavailable("Anki media exceeds feed size limit")
        return data, mime

    def is_reviewable(self, card_id: int) -> bool:
        if self._reviewer_card(card_id):
            return True
        for condition in ("is:due", "is:new"):
            ids = self.call("findCards", {"query": f"cid:{card_id} {condition}"})
            if isinstance(ids, list) and card_id in ids:
                return True
        return False

    def deck_names(self) -> list[str]:
        names = self.call("deckNames")
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise AnkiUnavailable("Anki deck list is invalid")
        return sorted(set(names), key=str.casefold)

    def search_page(self, text: str = "", deck: str = "", state: str = "",
                    cursor: str | None = None) -> dict:
        if (not isinstance(text, str) or len(text) > 300 or not isinstance(deck, str)
                or len(deck) > 255 or state not in {"", *SEARCH_STATES}):
            raise ValueError("Invalid Anki search")
        clauses = []
        if text.strip():
            clauses.append(f"({text.strip()})")
        if deck:
            if deck not in self.deck_names():
                raise ValueError("Unknown Anki deck")
            escaped = deck.replace('"', '\\"')
            clauses.extend((f'deck:"{escaped}"', f'-deck:"{escaped}::*"'))
        if state:
            clauses.append(SEARCH_STATES[state])
        return self.cards_page(cursor, " ".join(clauses))

    def cards_page(self, cursor: str | None = None, query: str = "") -> dict:
        params = {"query": query, "limit": SEARCH_PAGE_SIZE}
        if cursor:
            params["cursor"] = cursor
        page = self.call_v1("cards.search", params)
        if (not isinstance(page, dict) or not isinstance(page.get("ids"), list)
                or not (page.get("nextCursor") is None or isinstance(page.get("nextCursor"), str))):
            raise AnkiUnavailable("Anki card search returned an invalid page")
        ids = []
        for value in page["ids"]:
            if not isinstance(value, str) or not value.isdecimal():
                raise AnkiUnavailable("Anki card search returned an invalid ID")
            ids.append(int(value))
        reviewer = self.call_v1("reviewer.get")
        current_id = None
        if isinstance(reviewer, dict) and reviewer.get("active") is True:
            card = reviewer.get("card")
            if isinstance(card, dict) and isinstance(card.get("id"), str) and card["id"].isdecimal():
                current_id = int(card["id"])
        if cursor is None and not query and current_id is not None:
            ids = [current_id, *(value for value in ids if value != current_id)]
        elif current_id is not None and not query:
            ids = [value for value in ids if value != current_id]
        return {"cards": self._project_cards(ids, current_id), "next_cursor": page["nextCursor"]}

    def study_queue(self) -> dict:
        queued = self.call_v1("scheduling.getQueue", {"fetchLimit": 1})
        if (not isinstance(queued, dict) or not isinstance(queued.get("cards"), list)
                or any(not isinstance(queued.get(key), int) or isinstance(queued.get(key), bool)
                       or queued[key] < 0 for key in ("newCount", "learningCount", "reviewCount"))):
            raise AnkiUnavailable("Anki study queue is invalid")
        reviewer = self.call_v1("reviewer.get")
        current_id = None
        if isinstance(reviewer, dict) and reviewer.get("active") is True:
            card = reviewer.get("card")
            if isinstance(card, dict) and isinstance(card.get("id"), str) and card["id"].isdecimal():
                current_id = int(card["id"])
        ids = [current_id] if current_id is not None else []
        if not ids and queued["cards"]:
            first = queued["cards"][0]
            if (not isinstance(first, dict) or not isinstance(first.get("cardId"), str)
                    or not first["cardId"].isdecimal()):
                raise AnkiUnavailable("Anki study queue has an invalid card")
            ids = [int(first["cardId"])]
        cards = self._project_cards(ids, current_id)
        if ids and not cards:
            raise AnkiUnavailable("Anki study card is unavailable")
        return {"card": cards[0] if cards else None,
                "counts": {key: queued[key] for key in ("newCount", "learningCount", "reviewCount")}}

    def _project_cards(self, ids: list[int], current_id: int | None) -> list[dict]:
        records = []
        for start in range(0, len(ids), INFO_BATCH_SIZE):
            batch = self.call("cardsInfo", {"cards": ids[start:start + INFO_BATCH_SIZE]})
            if not isinstance(batch, list):
                raise AnkiUnavailable("Anki card details returned an invalid shape")
            records.extend(batch)
        by_id = {row.get("cardId"): row for row in records if isinstance(row, dict)}
        cards = []
        for card_id in ids:
            row = by_id.get(card_id)
            if not row or not isinstance(row.get("deckName"), str) or not isinstance(row.get("question"), str):
                continue
            queue = row.get("queue")
            state = ("reviewing" if card_id == current_id else
                     "suspended" if queue == -1 else
                     "buried" if queue in (-2, -3) else
                     "new" if queue == 0 else
                     "learning" if queue in (1, 3) else "review")
            cards.append({"type": "anki_card", "id": card_id, "deck": row["deckName"],
                          "front": plain_front(row["question"]) or "Open this card in Anki to view its front.",
                          "front_html": safe_face(row["question"], card_id)[0],
                          "flag": row.get("flags", 0) if isinstance(row.get("flags", 0), int) else 0,
                          "state": state, "reviewer_current": card_id == current_id})
        return cards


def interleave_anki(items: list[dict], cards: list[dict]) -> list[dict]:
    if not cards:
        return items
    current = [card for card in cards if card.get("reviewer_current")]
    cards = [card for card in cards if not card.get("reviewer_current")]
    result = current[:1]
    card_index = 0
    for index, item in enumerate(items, 1):
        result.append(item)
        if index % 3 == 0 and card_index < len(cards):
            result.append(cards[card_index])
            card_index += 1
    result.extend(cards[card_index:])
    return result
