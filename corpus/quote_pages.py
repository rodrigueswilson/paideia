"""Printed page of a quote inside a retrieval unit: the page where the quote starts, not the unit's last page.

A unit (chunk or table row) can span pages. Its ``locators_json`` carries no usable character spans for chunks,
so the start page has to come from the nodes the unit is built from:

1. find the node whose text holds the quote's first character (``units.node_ids_json`` gives each node's exact
   slice, in unit order);
2. inside that node, use Docling's per-page character spans when they are valid (``sentences._charspans``);
3. when they are not (Docling sometimes overruns them), or the unit has no node offsets (table rows), keep the
   candidate pages whose own PDF text holds the quote's opening letters; one match decides.

When nothing narrows it to one page, the result is the honest range of candidate pages ("8–9"), never a guess.
"""

from __future__ import annotations

import json

from . import sentences as S

PROBE = 24  # letters of the quote's opening matched against a page's PDF text


def _candidates(db, unit, start: int) -> list[int]:
    cursor = 0
    for span in json.loads(unit["node_ids_json"] or "[]"):
        if span.get("start") is None:
            continue
        node = db.execute("SELECT text, pages_json, boxes_json FROM nodes WHERE node_id=?",
                          (span["node_id"],)).fetchone()
        if node is None:
            continue
        piece = node["text"][span["start"]:span["end"]]
        pos = unit["text"].find(piece, cursor) if piece else -1
        if pos < 0:
            continue
        cursor = pos + len(piece)
        if pos <= start < cursor:
            local = span["start"] + start - pos
            pages, _ = S._segment_pages(node, local, local + 1)
            return pages
    pages = [loc.get("page") for loc in json.loads(unit["locators_json"] or "[]") if loc.get("page")]
    return list(dict.fromkeys(pages))


def quote_pages(db, unit_id: str, char_start: int, char_end: int | None = None) -> tuple[str, list[int]] | None:
    """``(document_id, pages)`` for the quote's start: one page when known, else the candidate range."""
    unit = db.execute("""SELECT u.text, u.node_ids_json, u.locators_json, e.document_id
                         FROM units u JOIN extractions e USING(extraction_id) WHERE u.unit_id=?""",
                      (unit_id,)).fetchone()
    if unit is None:
        return None
    pages = _candidates(db, unit, char_start)
    if len(pages) > 1:
        end = char_end if char_end is not None else len(unit["text"])
        probe = S.letters(unit["text"][char_start:end])[:PROBE]
        if probe:
            hits = [page for page in pages if probe in S.letters(_pdf_text(db, unit["document_id"], page))]
            if len(hits) == 1:
                pages = hits
    return unit["document_id"], pages


def _pdf_text(db, document_id: str, page: int) -> str:
    row = db.execute("SELECT pdf_text FROM pages WHERE document_id=? AND local_page=?", (document_id, page)).fetchone()
    return row[0] if row and row[0] else ""


def page_label(db, unit_id: str, char_start: int, char_end: int | None = None) -> str | None:
    """Printed label (reviewed folio first) of the quote's start page; a range "8–9" when it stays ambiguous."""
    found = quote_pages(db, unit_id, char_start, char_end)
    if not found or not found[1]:
        return None
    document_id, pages = found

    def label(page: int) -> str:
        row = db.execute("""SELECT COALESCE(reviewed_folio, printed_page_label) FROM pages
                            WHERE document_id=? AND local_page=?""", (document_id, page)).fetchone()
        return row[0] if row and row[0] else f"pdf p. {page}"

    return label(pages[0]) if len(pages) == 1 else f"{label(pages[0])}–{label(pages[-1])}"
