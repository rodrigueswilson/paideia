"""Pages stage: physical page, whole-book page, printed folio and its provenance.

The page records come from ``source_ingest.page_map``: ``records`` (explicit
``/PageLabels``, manifest offsets, or reconciliation with an approved parent
book) and ``select_review`` (reviewed folio plans). This module only stores
them, either from a PDF or from the ``source_pages`` table of an existing
ingest store.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from book_chapters.pipeline import check_pdf
from source_ingest import folio_plan, page_map

from .store import hash_value

STAGE = "pages"
VERSION = "2"
COLUMNS = ("local_page", "book_pdf_page", "printed_page_label", "label_source", "parent_document_id",
           "reviewed_folio", "folio_review_id", "width", "height", "pdf_text_sha256")


def plain_source(document_id: str, *, original_pdf_start=None, printed_page_start=None, is_whole_book=False) -> dict:
    """A minimal intake record for a PDF built without an ingest manifest."""
    for name, value in (("original_pdf_start", original_pdf_start), ("printed_page_start", printed_page_start)):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError(f"Invalid {name}")
    return {"source_sha256": document_id, "item_type": "book" if is_whole_book else "document",
            "original_pdf_start": original_pdf_start, "printed_page_start": printed_page_start}


NO_REVIEW = ("No reviewed printed folio plan for this PDF; run `python -m source_ingest plan-folios`, "
             "review it and pass --folio-plan (or --without-folios)")


def has_review(path: Path, source: dict, *, book_manifest=None, folio_plans=()) -> bool:
    """Whether the PDF's pages have reviewed printed folios (D-066), directly or through its parent book."""
    plans = folio_plan.load_plans(folio_plans)
    parent = page_map.ParentBook(book_manifest, plans) if book_manifest else None
    page_map.check_plan_targets(plans, [source], parent)
    pages = page_map.records(source, path, parent)
    return page_map.select_review({**source, "source_pdf": str(path)}, pages, plans, parent) is not None


def require_review(path: Path, source: dict, *, book_manifest=None, folio_plans=()) -> None:
    """Refuse a PDF whose pages have no reviewed printed folios (D-066)."""
    if not has_review(path, source, book_manifest=book_manifest, folio_plans=folio_plans):
        raise ValueError(NO_REVIEW)


def require_ingest_review(source_db, source_id: str, document_id: str) -> None:
    """Refuse an ingest-store source whose pages lack reviewed printed folios (D-066)."""
    if not page_map.folio_columns(source_db):
        raise ValueError("The ingest store predates reviewed folios; " + NO_REVIEW)
    missing = source_db.execute("""SELECT COUNT(*) FROM source_pages WHERE source_id=? AND document_id=?
                                   AND folio_review_id IS NULL""", (source_id, document_id)).fetchone()[0]
    if missing:
        raise ValueError(f"{missing} pages of this source have no reviewed printed folio in the ingest store; "
                         "ingest it with its reviewed --folio-plan (or pass --without-folios)")


def page_rows(path: Path, source: dict, *, book_manifest=None, folio_plans=()) -> list[tuple]:
    """Return ``(Page, reviewed_folio, folio_review_id, width, height)`` per page."""
    plans = folio_plan.load_plans(folio_plans)
    parent = page_map.ParentBook(book_manifest, plans) if book_manifest else None
    page_map.check_plan_targets(plans, [source], parent)
    pages = page_map.records(source, path, parent)
    review = page_map.select_review({**source, "source_pdf": str(path)}, pages, plans, parent)
    if parent:
        parent.verify_unchanged()
    revision, labels = review if review else (None, [None] * len(pages))
    boxes = [page.mediabox for page in check_pdf(Path(path)).pages]
    return [(page, labels[index], revision, float(boxes[index].width), float(boxes[index].height))
            for index, page in enumerate(pages)]


def store(db, document_id: str, rows) -> None:
    db.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
    db.executemany(
        """INSERT INTO pages (document_id, local_page, book_pdf_page, printed_page_label, label_source,
           parent_document_id, reviewed_folio, folio_review_id, width, height, pdf_text, pdf_text_sha256)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(document_id, page.local_page, page.book_pdf_page, page.printed_page_label, page.label_source,
          page.parent_document_id, folio, revision, width, height, page.pdf_text,
          sha256(page.pdf_text.encode()).hexdigest()) for page, folio, revision, width, height in rows])


def current_hash(db, document_id: str) -> str:
    return hash_value([list(row) for row in db.execute(
        f"SELECT {','.join(COLUMNS)} FROM pages WHERE document_id=? ORDER BY local_page", (document_id,))])


def _summary(db, document_id, rows):
    return {"pages": len(rows), "labelled": sum(row[0].printed_page_label is not None for row in rows),
            "reviewed_folios": sum(row[1] is not None for row in rows), "output_hash": current_hash(db, document_id)}


def stage_function(path: Path, source: dict, *, book_manifest=None, folio_plans=()):
    """The pages stage bound to one verified PDF and its intake record; paths are not recorded."""

    def run(db, document_id, params):
        rows = page_rows(path, source, book_manifest=book_manifest, folio_plans=folio_plans)
        store(db, document_id, rows)
        return _summary(db, document_id, rows)

    return run


def ingest_stage_function(source_db, source_id: str):
    """The pages stage reading an ingest store's ``source_pages`` rows (no PDF needed)."""

    def run(db, document_id, params):
        folio = page_map.folio_columns(source_db)
        sql = f"""SELECT local_page, book_pdf_page, printed_page_label, label_source, parent_document_id, pdf_text
                  {', reviewed_folio, folio_review_id' if folio else ''}
                  FROM source_pages WHERE source_id=? AND document_id=? ORDER BY local_page"""
        rows = []
        for row in source_db.execute(sql, (source_id, document_id)):
            page = page_map.Page(*row[:6])
            rows.append((page, row[6] if folio else None, row[7] if folio else None, None, None))
        if not rows:
            raise ValueError("The ingest store has no page records for this source")
        store(db, document_id, rows)
        return _summary(db, document_id, rows)

    return run


def ingest_input_hash(source_db, source_id: str, document_id: str) -> str:
    folio = page_map.folio_columns(source_db)
    extra = ", reviewed_folio, folio_review_id" if folio else ""
    return hash_value([list(row) for row in source_db.execute(
        f"""SELECT local_page, book_pdf_page, printed_page_label, label_source, parent_document_id,
            pdf_text{extra} FROM source_pages WHERE source_id=? AND document_id=? ORDER BY local_page""",
        (source_id, document_id))])
