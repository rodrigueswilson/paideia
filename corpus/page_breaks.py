"""Quotes that run across a page break (D-070).

A retrieval unit's text keeps everything Docling read in order, so a paragraph that runs onto the next page holds
the page's running header or footer in the middle ("...perceived to differ from\\nISSN: 1980-0614\\nthe variety...").
A quote has to match the unit text exactly, so it could not cross that text and stopped at the page's last word.

Here a quote may leave out a **page break**: one or more whole nodes of page furniture between the last body node
of one page and the first of the next. The quote is stored as the reader sees it, with the break replaced by one
space (or, when the page ends in a word broken by a hyphen, with nothing and the hyphen dropped). Its offsets
still span the unit text, break included, and the skipped text is shown wherever the quote is.

A node counts as page furniture only when code can tell, never because a model said so:

- Docling marked it as furniture (``page_header``, ``page_footer`` or the furniture layer); or
- it is short (at most ``MAX_FURNITURE`` characters) and either a bare page number, or its text, with digits
  ignored, recurs on at least ``REPEATS`` pages of the same extraction (a running header Docling read as body).

And it must sit at a page change: the body node before it ends on an earlier page than the body node after it
starts. Furniture in the middle of a page is never skipped.

**Page joins** (D-070 amendment) cover the other way a sentence gets split: Docling reads a page's footnotes,
sidebars, figures and captions after all of its body text, so on a first page the contact line, licence and
keyword box sit between "...are false cognates," and "otherwise called..." on the next page, often in other
units. A join links the end of a body text piece on page *p* to the start of the first body text piece on page
*p + 1*, and a quote may leave out what lies between, when code can tell all of this from the stored nodes:

- the first piece is body text (not furniture) and ends mid-sentence (no ``.``, ``!``, ``?`` or ``…`` at its end);
- every piece between them, in reading order, is on page *p* (by Docling's per-page character spans) or is page
  furniture: nothing of page *p + 1*'s body is skipped;
- the second piece is body text on page *p + 1* and opens in lower case, so the sentence visibly goes on.

The two parts may be in different units; such a quote keeps its first part in ``concept_definitions`` and its
end in ``concept_definition_ends``. The left-out text is shown wherever the quote is.
"""

from __future__ import annotations

import json
import re
import sqlite3

from . import checks

MAX_FURNITURE = 120  # characters: longer text is body, whatever its page
REPEATS = 3  # pages on which a running header's text must recur
_PAGE_NUMBER = re.compile(r"(?i)^\s*(?:page\s+)?(?:\d{1,4}|[ivxlc]{1,7})\s*$")
_FURNITURE_LABELS = {"page_header", "page_footer"}


def _shape(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.split())).casefold()


_NODE = ("text", "label", "content_layer", "is_furniture", "page_first", "page_last", "extraction_id")


def _pieces(db, unit) -> list[dict]:
    """The unit text's node pieces in order: offsets in the unit, pages and furniture facts of each node."""
    pieces, cursor = [], 0
    for span in json.loads(unit["node_ids_json"] or "[]"):
        if span.get("start") is None:
            continue
        row = db.execute(f"SELECT {', '.join(_NODE)} FROM nodes WHERE node_id=?", (span["node_id"],)).fetchone()
        if row is None:
            continue
        node = dict(zip(_NODE, row))
        piece = node["text"][span["start"]:span["end"]]
        pos = unit["text"].find(piece, cursor) if piece else -1
        if pos < 0:
            continue
        cursor = pos + len(piece)
        pieces.append({"start": pos, "end": cursor, "text": piece, "node": node})
    return pieces


_repeat_cache: dict[str, dict[str, int]] = {}  # an extraction's nodes never change: its id is a content hash


def clear_cache() -> None:
    _repeat_cache.clear()
    _join_cache.clear()


def _repeats(db, extraction_id: str) -> dict[str, int]:
    """Short node texts of an extraction (digits ignored) and the number of pages each occurs on."""
    if extraction_id not in _repeat_cache:
        pages: dict[str, set] = {}
        for text, page in db.execute("SELECT text, page_first FROM nodes WHERE extraction_id=? AND length(text)<=?",
                                     (extraction_id, MAX_FURNITURE)):
            if text and text.strip():
                pages.setdefault(_shape(text), set()).add(page)
        _repeat_cache[extraction_id] = {shape: len(p) for shape, p in pages.items()}
    return _repeat_cache[extraction_id]


def is_furniture(db, node) -> bool:
    if node["is_furniture"] or node["content_layer"] == "furniture" or node["label"] in _FURNITURE_LABELS:
        return True
    text = (node["text"] or "").strip()
    if not text or len(text) > MAX_FURNITURE:
        return False
    return bool(_PAGE_NUMBER.match(text)) or _repeats(db, node["extraction_id"]).get(_shape(text), 0) >= REPEATS


def breaks(db, unit_id: str) -> list[dict]:
    """The unit's page breaks: ``{start, end, skipped, joiner}``, where ``unit_text[start:end]`` is what a quote
    may leave out (the furniture and the line breaks around it) and ``joiner`` what stands in its place."""
    try:
        row = db.execute("SELECT text, node_ids_json FROM units WHERE unit_id=?", (unit_id,)).fetchone()
    except sqlite3.OperationalError:  # a store without node offsets has no page breaks to find
        return []
    if row is None:
        return []
    unit = {"text": row[0], "node_ids_json": row[1]}
    pieces = _pieces(db, unit)
    out, i = [], 1
    while i < len(pieces) - 1:
        if not is_furniture(db, pieces[i]["node"]):
            i += 1
            continue
        j = i
        while j + 1 < len(pieces) and is_furniture(db, pieces[j + 1]["node"]):
            j += 1
        before, after = pieces[i - 1], pieces[j + 1] if j + 1 < len(pieces) else None
        if (after is not None and not is_furniture(db, before["node"])
                and (before["node"]["page_last"] or 0) < (after["node"]["page_first"] or 0)):
            text = unit["text"]
            hyphen = re.search(r"[^\W\d_]-$", text[before["start"]:before["end"]]) and re.match(r"[^\W\d_]", after["text"])
            out.append({"start": before["end"] - (1 if hyphen else 0), "end": after["start"],
                        "skipped": [p["text"] for p in pieces[i:j + 1]], "joiner": "" if hyphen else " "})
        i = j + 1
    return out


def reader_text(text: str, cuts: list[dict]) -> tuple[str, list[int]]:
    """The unit text with each page break replaced by its joiner, and for each character its offset in ``text``."""
    out, offsets, cursor = [], [], 0
    for cut in sorted(cuts, key=lambda c: c["start"]):
        out.append(text[cursor:cut["start"]])
        offsets.extend(range(cursor, cut["start"]))
        out.append(cut["joiner"])
        offsets.extend([cut["start"]] * len(cut["joiner"]))
        cursor = cut["end"]
    out.append(text[cursor:])
    offsets.extend(range(cursor, len(text)))
    return "".join(out), offsets


def locate(db, unit_id: str, quote: str, text: str | None = None):
    """``(start, end, stored_quote, skipped)`` for a quote that only aligns once the unit's page breaks are left
    out, or None. ``start``/``end`` are offsets in the unit text; ``stored_quote`` is the quote as the reader
    sees it (from the source text, not the caller's copy); ``skipped`` lists the furniture texts it leaves out."""
    if text is None:
        row = db.execute("SELECT text FROM units WHERE unit_id=?", (unit_id,)).fetchone()
        if row is None:
            return None
        text = row[0]
    cuts = breaks(db, unit_id)
    if not cuts:
        return None
    reader, offsets = reader_text(text, cuts)
    at = checks.locate(quote, reader)
    if not at:
        return None
    rs, re_ = at[0], at[1]
    start, end = offsets[rs], offsets[re_ - 1] + 1
    inside = [c for c in cuts if start < c["end"] and c["start"] < end]
    if not inside:
        return None  # aligned without crossing a break: the plain locator's business
    return start, end, reader[rs:re_], [s for c in inside for s in c["skipped"]]


def stored_quote(db, unit_id: str, start: int, end: int, text: str | None = None) -> tuple[str, list[str]]:
    """The quote a span stands for: the unit text, with the page breaks inside the span left out, and the
    furniture texts left out. A span with no break inside is the plain slice."""
    if text is None:
        text = db.execute("SELECT text FROM units WHERE unit_id=?", (unit_id,)).fetchone()[0]
    inside = [c for c in breaks(db, unit_id) if start < c["end"] and c["start"] < end]
    if not inside:
        return text[start:end], []
    reader, offsets = reader_text(text, inside)
    rs = offsets.index(start) if start in offsets else 0
    re_ = max(i for i, o in enumerate(offsets) if o < end) + 1
    return reader[rs:re_], [s for c in inside for s in c["skipped"]]


# ---- page joins (D-070 amendment) --------------------------------------------------------------------------------

TEXT_LABELS = {"text", "list_item", "paragraph"}
_TERMINAL = re.compile(r"[.!?\u2026][\"'\u201d\u2019)\]]*$")
_NODE_ROW = ("text", "label", "content_layer", "is_furniture", "page_first", "page_last", "extraction_id", "boxes_json")


def page_boxes(node) -> list[tuple[int, int, int, dict | None]] | None:
    """Docling's per-page character spans of a node with their boxes, ``(page, start, end, bbox)``, when the spans
    are valid (in order, inside the text, each with a page); else None."""
    try:
        boxes = json.loads(node["boxes_json"] or "[]")
    except ValueError:
        return None
    spans, last = [], 0
    for box in boxes:
        span = box.get("charspan")
        if not (isinstance(span, list) and len(span) == 2 and all(isinstance(x, int) for x in span)):
            return None
        start, end = span
        if not (last <= start <= end <= len(node["text"] or "")) or box.get("page") is None:
            return None
        spans.append((box["page"], start, end, box.get("bbox")))
        last = end
    return spans or None


def _page_spans(node) -> list[tuple[int, int, int]] | None:
    """Docling's per-page character spans of a node, ``(page, start, end)``, when they are valid; else None."""
    boxes = page_boxes(node)
    return [(page, start, end) for page, start, end, _ in boxes] if boxes else None


def _sequence(db, extraction_id: str) -> tuple[list[dict], dict[str, str]]:
    """The extraction's chunk text as page pieces in reading order, each ``{unit, start, end, page, text, node}``
    with offsets in its unit's text, and the unit texts."""
    pieces, texts = [], {}
    for unit_id, text, node_ids in db.execute("""SELECT unit_id, text, node_ids_json FROM units
                                                  WHERE extraction_id=? AND kind='chunk' ORDER BY ordinal""",
                                               (extraction_id,)):
        texts[unit_id], cursor = text, 0
        for span in json.loads(node_ids or "[]"):
            if span.get("start") is None:
                continue
            row = db.execute(f"SELECT {', '.join(_NODE_ROW)} FROM nodes WHERE node_id=?",
                             (span["node_id"],)).fetchone()
            if row is None:
                continue
            node = dict(zip(_NODE_ROW, row))
            piece = (node["text"] or "")[span["start"]:span["end"]]
            pos = text.find(piece, cursor) if piece else -1
            if pos < 0:
                continue
            cursor = pos + len(piece)
            pages = _page_spans(node)
            if pages is None:
                same = node["page_first"] if node["page_first"] == node["page_last"] else None
                pages = [(same, span["start"], span["end"])]
            for page, lo, hi in pages:
                lo, hi = max(lo, span["start"]), min(hi, span["end"])
                if hi > lo:
                    start = pos + lo - span["start"]
                    end = pos + hi - span["start"]
                    pieces.append({"unit": unit_id, "start": start, "end": end, "page": page,
                                   "text": text[start:end], "node": node})
    return pieces, texts


def _is_body_text(db, piece) -> bool:
    return piece["node"]["label"] in TEXT_LABELS and not is_furniture(db, piece["node"]) and bool(piece["text"].strip())


def join_pairs(db, pieces: list[dict]) -> list[tuple[int, int]]:
    """The join rule over page pieces in reading order (each ``{page, text, node}``): pairs ``(i, j)`` where piece
    *i* is body text ending mid-sentence on page *p*, every piece between is on page *p* or furniture, and piece *j*
    is body text on page *p + 1* that opens in lower case. Used for quotes (``joins``) and at unit build (D-071)."""
    out = []
    for i, a in enumerate(pieces):
        if a["page"] is None or not _is_body_text(db, a) or _TERMINAL.search(a["text"].rstrip()):
            continue
        j = i + 1
        while j < len(pieces) and (pieces[j]["page"] == a["page"] or is_furniture(db, pieces[j]["node"])):
            j += 1
        if j >= len(pieces):
            continue
        b = pieces[j]
        if b["page"] == a["page"] + 1 and _is_body_text(db, b) and b["text"].lstrip()[:1].islower():
            out.append((i, j))
    return out


_join_cache: dict[str, list[dict]] = {}


def joins(db, extraction_id: str) -> list[dict]:
    """The extraction's page joins: ``{from_unit, from_end, to_unit, to_start, skipped, joiner, page}``, where
    ``from_end`` and ``to_start`` are offsets in the two units' texts and ``skipped`` lists what lies between."""
    if extraction_id in _join_cache:
        return _join_cache[extraction_id]
    try:
        pieces, texts = _sequence(db, extraction_id)
    except sqlite3.OperationalError:  # a store without node offsets or boxes has no joins to find
        return []
    out = []
    for i, j in join_pairs(db, pieces):
        a, b = pieces[i], pieces[j]
        tail, head = a["text"].rstrip(), b["text"].lstrip()
        if a["unit"] == b["unit"] and all(is_furniture(db, p["node"]) for p in pieces[i + 1:j]):
            continue  # nothing but furniture inside one unit: an ordinary page break (``breaks``)
        hyphen = re.search(r"[^\W\d_]-$", tail) and head[:1].isalpha()
        out.append({"from_unit": a["unit"], "from_end": a["start"] + len(tail) - (1 if hyphen else 0),
                    "to_unit": b["unit"], "to_start": b["end"] - len(head),
                    "skipped": [p["text"].strip() for p in pieces[i + 1:j] if p["text"].strip()],
                    "joiner": "" if hyphen else " ", "page": a["page"]})
    _join_cache[extraction_id] = out
    return out


def across(db, extraction_id: str, quote: str) -> list[dict]:
    """Every place where the quote aligns across a page join: ``{unit_id, char_start, char_end, end_unit_id,
    end_char, quote, skipped}``. ``char_end`` is in ``unit_id``'s text; when the quote ends in another unit,
    ``end_unit_id``/``end_char`` say where, else they are None and ``char_end`` is the end."""
    found = []
    texts = {}
    for join in joins(db, extraction_id):
        for unit in (join["from_unit"], join["to_unit"]):
            if unit not in texts:
                texts[unit] = db.execute("SELECT text FROM units WHERE unit_id=?", (unit,)).fetchone()[0]
        left = texts[join["from_unit"]][:join["from_end"]]
        right = texts[join["to_unit"]][join["to_start"]:]
        reader = left + join["joiner"] + right
        at = checks.locate(quote, reader)
        if not at or not (at[0] < len(left) and at[1] > len(left) + len(join["joiner"])):
            continue
        end = join["to_start"] + at[1] - len(left) - len(join["joiner"])
        other = join["to_unit"] != join["from_unit"]
        found.append({"unit_id": join["from_unit"], "char_start": at[0],
                      "char_end": join["from_end"] if other else end,
                      "end_unit_id": join["to_unit"] if other else None, "end_char": end if other else None,
                      "quote": reader[at[0]:at[1]], "skipped": join["skipped"]})
    return found


def definition_end(db, definition_id: str) -> tuple[str, int] | None:
    """Where a definition's quote ends when that is in a later unit than it starts (``concept_definition_ends``)."""
    try:
        row = db.execute("SELECT end_unit_id, char_end FROM concept_definition_ends WHERE definition_id=?",
                         (definition_id,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return (row[0], row[1]) if row else None


def span_quote(db, unit_id: str, start: int, end: int, cont: tuple[str, int] | None = None,
               quote: str | None = None) -> tuple[str, list[str]]:
    """The quote a stored span stands for, and the text it leaves out: across a page join (to ``cont`` when the
    quote ends in another unit), else across page breaks (``stored_quote``). A join inside one unit spans the same
    offsets as the plain slice, so given the stored ``quote`` it applies only when the quote leaves out its text."""
    try:
        row = db.execute("SELECT text, extraction_id FROM units WHERE unit_id=?", (unit_id,)).fetchone()
    except sqlite3.OperationalError:  # a minimal store: no joins, only page breaks
        return stored_quote(db, unit_id, start, end)
    if row is None:
        return "", []
    text, extraction_id = row
    for join in joins(db, extraction_id):
        if join["from_unit"] != unit_id or not (start < join["from_end"]):
            continue
        if cont and join["to_unit"] == cont[0] and join["from_end"] == end and join["to_start"] < cont[1]:
            right = db.execute("SELECT text FROM units WHERE unit_id=?", (cont[0],)).fetchone()[0]
            return text[start:end] + join["joiner"] + right[join["to_start"]:cont[1]], join["skipped"]
        if not cont and join["to_unit"] == unit_id and join["from_end"] <= join["to_start"] < end:
            joined = text[start:join["from_end"]] + join["joiner"] + text[join["to_start"]:end]
            if quote is None or quote == joined:
                return joined, join["skipped"]
    return stored_quote(db, unit_id, start, end, text)
