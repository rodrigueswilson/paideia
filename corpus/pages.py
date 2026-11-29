"""Page records: physical page, whole-book page and printed folio.

The labelling rules mirror ``source_ingest.page_map.records`` (in progress on
``codex/anki-evidence-plan``) for the case without a reviewed parent book:
an explicit ``/PageLabels`` entry wins, otherwise a manifest printed-page
offset, otherwise no label. Parent-book reconciliation and reviewed folio
plans stay in ``page_map``; import them here once that module is committed.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from book_chapters.pipeline import check_pdf


@dataclass(frozen=True)
class Page:
    local_page: int
    book_pdf_page: int | None
    printed_page_label: str | None
    label_source: str
    width: float | None
    height: float | None
    pdf_text: str

    @property
    def text_sha256(self) -> str:
        return sha256(self.pdf_text.encode()).hexdigest()


def explicit_labels(reader):
    if "/PageLabels" not in reader.root_object:
        return None
    return list(reader.page_labels)


def page_records(path: Path, *, original_pdf_start: int | None = None,
                 printed_page_start: int | None = None, is_whole_book: bool = False) -> list[Page]:
    for name, value in (("original_pdf_start", original_pdf_start), ("printed_page_start", printed_page_start)):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError(f"Invalid {name}")
    reader = check_pdf(Path(path))
    labels = explicit_labels(reader)
    rows = []
    for local, page in enumerate(reader.pages, 1):
        if is_whole_book:
            physical = local
        elif original_pdf_start is not None:
            physical = original_pdf_start + local - 1
        else:
            physical = None
        if labels is not None and not (original_pdf_start is not None and not is_whole_book):
            label, basis = labels[local - 1], "attachment_pdf_label"
        elif printed_page_start is not None:
            label, basis = str(printed_page_start + local - 1), "manifest_offset"
        else:
            label, basis = None, "unavailable"
        box = page.mediabox
        rows.append(Page(local, physical, label, basis, float(box.width), float(box.height),
                         page.extract_text() or ""))
    if not rows:
        raise ValueError("PDF contains no pages")
    return rows


STAGE = "pages"
VERSION = "1"
COLUMNS = ("local_page", "book_pdf_page", "printed_page_label", "label_source", "width", "height",
           "pdf_text_sha256")


def current_hash(db, document_id: str) -> str:
    from .store import hash_value
    return hash_value([list(row) for row in db.execute(
        f"SELECT {','.join(COLUMNS)} FROM pages WHERE document_id=? ORDER BY local_page", (document_id,))])


def stage_function(path: Path):
    """Return the pages stage bound to one verified PDF path (the path is not recorded)."""

    def run(db, document_id, params):
        rows = page_records(path, original_pdf_start=params.get("original_pdf_start"),
                            printed_page_start=params.get("printed_page_start"),
                            is_whole_book=params.get("is_whole_book", False))
        db.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
        db.executemany("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?)",
                       [(document_id, row.local_page, row.book_pdf_page, row.printed_page_label, row.label_source,
                         row.width, row.height, row.pdf_text, row.text_sha256) for row in rows])
        return {"pages": len(rows), "labelled": sum(row.printed_page_label is not None for row in rows),
                "output_hash": current_hash(db, document_id)}

    return run
