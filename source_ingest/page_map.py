"""Page-level source provenance for local PDF intake and database-first review."""

from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from book_chapters.pipeline import check_pdf, digest, read_manifest, selected_chapters
from .page_text import repair_line_wraps


PAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS source_pages (
    source_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    local_page INTEGER NOT NULL CHECK(local_page >= 1),
    book_pdf_page INTEGER CHECK(book_pdf_page >= 1),
    printed_page_label TEXT,
    label_source TEXT NOT NULL CHECK(label_source IN
        ('parent_pdf_label','attachment_pdf_label','manifest_offset','unavailable')),
    parent_document_id TEXT,
    pdf_text TEXT NOT NULL,
    PRIMARY KEY(source_id, document_id, local_page),
    FOREIGN KEY(source_id, document_id) REFERENCES source_documents(source_id, document_id)
);
CREATE INDEX IF NOT EXISTS idx_source_pages_parent ON source_pages(parent_document_id, book_pdf_page);
"""
PAGE_FIELDS = ("local_page", "book_pdf_page", "printed_page_label", "label_source", "parent_document_id", "pdf_text")


@dataclass(frozen=True)
class Page:
    local_page: int
    book_pdf_page: int | None
    printed_page_label: str | None
    label_source: str
    parent_document_id: str | None
    pdf_text: str


class ParentBook:
    """Reconcile reviewed split pages with the hash-checked parent."""

    def __init__(self, manifest_path, plans=None):
        self.manifest, self.path = read_manifest(manifest_path)
        if self.manifest.get("approved") is not True or not self.manifest.get("zotero_book_key"):
            raise ValueError("Page mapping requires an approved parent book manifest")
        self.reader = check_pdf(self.path)
        self.labels = explicit_labels(self.reader)
        self.plan = (plans or {}).get(self.manifest["source_sha256"])
        if self.plan and len(self.plan.labels) != len(self.reader.pages):
            raise ValueError("Parent folio plan does not match the verified page count")
        chapters = selected_chapters(self.manifest)
        self.chapters = {chapter.get("resolved_item_key"): chapter for chapter in chapters}
        if None in self.chapters or len(self.chapters) != len(chapters):
            raise ValueError("Each reviewed chapter requires a unique matched item")

    def verify_unchanged(self):
        if digest(self.path) != self.manifest["source_sha256"]:
            raise ValueError("Parent book PDF changed during page indexing")

    def for_chapter(self, source, reader):
        chapter = self.chapters.get(source["zotero_item_key"])
        if (not chapter or source.get("item_type") != "bookSection"
                or source.get("original_book_item_key") != self.manifest["zotero_book_key"]
                or source["zotero_attachment_key"] != chapter.get("attachment_key")
                or source.get("original_pdf_start") != chapter["start_page"]
                or source.get("title") != chapter["title"]
                or source.get("pages") != chapter["printed_pages"]):
            raise ValueError("Chapter intake differs from the approved parent mapping")
        first, last = chapter["start_page"], chapter["end_page"]
        if len(reader.pages) != last - first + 1:
            raise ValueError("Chapter page count differs from the parent range")
        for local, physical in enumerate(range(first, last + 1), 1):
            split, original = reader.pages[local - 1], self.reader.pages[physical - 1]
            text = split.extract_text() or ""
            if page_stream(split) != page_stream(original) or text != (original.extract_text() or ""):
                raise ValueError(f"Chapter PDF page {local} differs from book PDF page {physical}")
            label = self.labels[physical - 1] if self.labels is not None else None
            if label is None:
                label, basis = offset_label(source, local)
            else:
                basis = "parent_pdf_label"
            yield Page(local, physical, label, basis, self.manifest["source_sha256"], text)


def explicit_labels(reader):
    if "/PageLabels" not in reader.root_object:
        return None
    return reader.page_labels


def page_stream(page):
    contents = page.get_contents()
    return contents.get_data() if contents is not None else b""


def offset_label(source, local):
    start = source.get("printed_page_start")
    if start is not None:
        return str(start + local - 1), "manifest_offset"
    return None, "unavailable"


def records(source, path, parent=None):
    reader = check_pdf(path)
    if parent is not None and source.get("item_type") == "bookSection":
        return list(parent.for_chapter(source, reader))
    labels = explicit_labels(reader)
    rows = []
    for local, page in enumerate(reader.pages, 1):
        start = source.get("original_pdf_start")
        physical = start + local - 1 if start is not None else None
        if source.get("item_type") == "book":
            physical = local
        if physical is not None and source.get("item_type") != "book":
            label, basis = offset_label(source, local)
        elif labels is not None:
            label, basis = labels[local - 1], "attachment_pdf_label"
        else:
            label, basis = offset_label(source, local)
        rows.append(Page(local, physical, label, basis,
                         source["source_sha256"] if source.get("item_type") == "book" else None,
                         page.extract_text() or ""))
    if not rows:
        raise ValueError("PDF contains no pages")
    return rows


def table_exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_pages'").fetchone() is not None


def page_rows(db, source_id, document):
    return [Page(*row) for row in db.execute(
        """SELECT local_page, book_pdf_page, printed_page_label, label_source, parent_document_id, pdf_text
           FROM source_pages WHERE source_id=? AND document_id=? ORDER BY local_page""", (source_id, document))]


def store_records(db, source_id, document, pages):
    """Insert or upgrade provenance, preserving completed maps on repeat intake."""
    existing = page_rows(db, source_id, document)
    if existing and len(existing) != len(pages):
        raise ValueError("Stored page count differs from the verified attachment")
    priority = {"unavailable": 0, "manifest_offset": 1, "attachment_pdf_label": 2, "parent_pdf_label": 3}
    updates = []
    for index, page in enumerate(pages):
        if page.local_page != index + 1:
            raise ValueError("Page records must include consecutive local pages")
        if existing:
            old = existing[index]
            if (old.pdf_text != page.pdf_text or old.local_page != page.local_page
                    or (old.book_pdf_page is not None and page.book_pdf_page is not None
                        and old.book_pdf_page != page.book_pdf_page)
                    or (old.parent_document_id and page.parent_document_id
                        and old.parent_document_id != page.parent_document_id)):
                raise ValueError("Stored page identity differs from the verified attachment")
            if priority[old.label_source] == priority[page.label_source] and old.printed_page_label != page.printed_page_label:
                raise ValueError("Conflicting printed labels from the same provenance")
            label_row = old if priority[old.label_source] > priority[page.label_source] else page
            page = Page(page.local_page, page.book_pdf_page or old.book_pdf_page,
                        label_row.printed_page_label, label_row.label_source,
                        page.parent_document_id or old.parent_document_id, page.pdf_text)
            if page == old:
                continue
        updates.append((source_id, document, *(getattr(page, field) for field in PAGE_FIELDS)))
    db.executemany("""INSERT INTO source_pages
        (source_id,document_id,local_page,book_pdf_page,printed_page_label,label_source,parent_document_id,pdf_text)
        VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(source_id, document_id, local_page) DO UPDATE SET
        book_pdf_page=excluded.book_pdf_page, printed_page_label=excluded.printed_page_label,
        label_source=excluded.label_source, parent_document_id=excluded.parent_document_id""", updates)


def printed_value(label):
    """Keep Roman numerals and prefixes while preserving existing integer coordinates."""
    return int(label) if label and label.isascii() and label.isdecimal() and str(int(label)) == label else label


def folio_columns(db):
    return "folio_review_id" in {row[1] for row in db.execute("PRAGMA table_info(source_pages)")}


def label_fields(db):
    if folio_columns(db):
        return ("CASE WHEN p.folio_review_id IS NOT NULL THEN p.reviewed_folio ELSE p.printed_page_label END",
                "CASE WHEN p.folio_review_id IS NOT NULL THEN 'reviewed_folio' ELSE p.label_source END")
    return "p.printed_page_label", "p.label_source"


def select_review(source, pages, plans, parent):
    from .folio_plan import verify_input

    found = plans.get(source["source_sha256"])
    parent_plan = parent.plan if parent and source.get("original_book_item_key") else None
    if found:
        verify_input(found, Path(source["source_pdf"]), len(pages))
    parent_folios = tuple(parent_plan.labels[page.book_pdf_page - 1] for page in pages) if parent_plan else None
    if found and parent_folios is not None and found.labels != parent_folios:
        raise ValueError("Reviewed attachment and parent folios disagree")
    if found:
        return found.revision, found.labels
    if parent_plan:
        return parent_plan.revision, parent_folios
    return None


def apply_review(db, source_id, document, review):
    if review is None:
        return
    revision, labels = review
    db.executemany("""UPDATE source_pages SET reviewed_folio=?,folio_review_id=?
                      WHERE source_id=? AND document_id=? AND local_page=?""",
                   ((label, revision, source_id, document, page)
                    for page, label in enumerate(labels, 1)))


def reviewed_ordinals(db, library, item, document):
    if not folio_columns(db):
        return set()
    return {page for (page,) in db.execute("""SELECT p.local_page FROM source_pages p JOIN sources s USING(source_id)
                    WHERE s.zotero_library_id=? AND s.zotero_item_key=? AND p.document_id=?
                      AND p.folio_review_id IS NOT NULL""", (library, item, document))}


def stored_coordinates(db, library, item, document):
    if not table_exists(db):
        return {}
    label_sql, _ = label_fields(db)
    return {local: {"chapter_pdf_page": local, "book_pdf_page": book, "printed_page": printed_value(label)}
            for local, book, label in db.execute(
                f"""SELECT p.local_page,p.book_pdf_page,{label_sql} FROM source_pages p
                   JOIN sources s USING(source_id)
                   WHERE s.zotero_library_id=? AND s.zotero_item_key=? AND p.document_id=?""",
                (library, item, document))}


def cite_coordinates(source, local):
    """Resolve a book citation, with compatibility for pre-index intake manifests."""
    indexed = source.get("indexed_pages", {})
    if indexed:
        if local not in indexed:
            raise ValueError("Citation page is outside the stored page map")
        return indexed[local]
    start, printed = source.get("original_pdf_start"), source.get("printed_page_start")
    if not start:
        return {"chapter_pdf_page": local, "book_pdf_page": None, "printed_page": None}
    return {"chapter_pdf_page": local, "book_pdf_page": start + local - 1,
            "printed_page": printed + local - 1 if printed is not None else None}


def book_window(db_path, library, book, parent_document, first, last):
    """Read contiguous book pages, including blank pages, without accessing a PDF."""
    if not 1 <= first <= last:
        raise ValueError("Choose a positive inclusive book PDF page range")
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not table_exists(db):
            raise ValueError("The source database has no page index")
        label_sql, basis_sql = label_fields(db)
        rows = db.execute(f"""SELECT p.book_pdf_page,{label_sql},{basis_sql},p.local_page,
                                   s.zotero_item_key,p.document_id,p.pdf_text
                            FROM source_pages p JOIN sources s USING(source_id)
                            JOIN source_documents d USING(source_id, document_id)
                            WHERE s.zotero_library_id=? AND d.original_book_item_key=?
                              AND p.parent_document_id=? AND p.book_pdf_page BETWEEN ? AND ?
                            ORDER BY p.book_pdf_page""", (library, book, parent_document, first, last)).fetchall()
    if [row[0] for row in rows] != list(range(first, last + 1)):
        raise ValueError("Book page range is incomplete or ambiguous in the source index")
    keys = ("book_pdf_page", "printed_page_label", "label_source", "chapter_pdf_page", "item", "document", "pdf_text")
    return [dict(zip(keys, row)) for row in rows]


def check_private_path(path):
    root = Path(__file__).resolve().parents[1] / "data"
    if not path.resolve().is_relative_to(root):
        raise ValueError("Keep private page text in the repository's ignored data directory")


def private_json(path, value):
    check_private_path(path)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def create_schema(db):
    for statement in PAGE_SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    if not folio_columns(db):
        db.execute("ALTER TABLE source_pages ADD COLUMN reviewed_folio TEXT")
        db.execute("ALTER TABLE source_pages ADD COLUMN folio_review_id TEXT")


def check_plan_targets(plans, sources, parent):
    documents = {source["source_sha256"] for source in sources}
    if parent:
        documents.add(parent.manifest["source_sha256"])
    if set(plans) - documents:
        raise ValueError("A folio plan does not match an intake PDF or its parent")


def backfill(db_path, book_manifest, intakes, commit=False, *, plans=None):
    """Index approved chapter attachments already in the derived store."""
    from .pipeline import stable_id, validate_manifest

    plans = plans or {}
    parent = ParentBook(book_manifest, plans)
    pending = []
    seen = set()
    for path in intakes:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        if manifest.get("approved_local_only") is not True:
            raise ValueError("Backfill requires approved local-only intake manifests")
        for source, attachment in validate_manifest(manifest):
            if source.get("item_type") != "bookSection":
                raise ValueError("Backfill requires Book Sections linked to the approved parent")
            source_id = stable_id(source["zotero_library_id"], source["zotero_item_key"])
            document = source["source_sha256"]
            if (source_id, document) in seen:
                raise ValueError("Duplicate chapter attachment in backfill")
            seen.add((source_id, document))
            pages = records(source, attachment, parent)
            if digest(attachment) != document:
                raise ValueError("Chapter PDF changed during page indexing")
            pending.append((source_id, document, source, pages, select_review(source, pages, plans, parent)))
    check_plan_targets(plans, (source for _, _, source, _, _ in pending), parent)

    parent.verify_unchanged()
    mode = "rw" if commit else "ro"
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + f"?mode={mode}", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        if commit:
            db.execute("BEGIN IMMEDIATE")
        for source_id, document, source, pages, _ in pending:
            found = db.execute("""SELECT d.zotero_attachment_key,d.original_book_item_key,d.original_pdf_start
                FROM source_documents d WHERE d.source_id=? AND d.document_id=?
                AND EXISTS(SELECT 1 FROM extractions x WHERE x.document_id=d.document_id AND x.status='complete')""",
                (source_id, document)).fetchone()
            expected = (source["zotero_attachment_key"], source["original_book_item_key"], source["original_pdf_start"])
            if found != expected:
                raise ValueError("Backfill requires a completed extraction linked to the approved chapter")
            outside = db.execute("""SELECT 1 FROM elements e JOIN extractions x USING(extraction_id)
                WHERE x.document_id=? AND (e.local_page<1 OR e.local_page>?) LIMIT 1""",
                (document, len(pages))).fetchone()
            if outside:
                raise ValueError("An extracted element is outside its verified attachment page range")
        if commit:
            create_schema(db)
            for source_id, document, _, pages, review in pending:
                store_records(db, source_id, document, pages)
                apply_review(db, source_id, document, review)
    return {"chapters": len(pending), "pages": sum(len(pages) for _, _, _, pages, _ in pending),
            "parent_labels": sum(page.label_source == "parent_pdf_label" for _, _, _, pages, _ in pending for page in pages),
            "committed": commit}


def add_commands(sub):
    fill = sub.add_parser("index-book-pages", help="Backfill page records from reviewed local chapter PDFs")
    fill.add_argument("--db", type=Path, required=True)
    fill.add_argument("--book-manifest", type=Path, required=True)
    fill.add_argument("--intake", type=Path, nargs="+", required=True)
    fill.add_argument("--commit", action="store_true")
    fill.add_argument("--folio-plan", type=Path, action="append", default=[])
    query = sub.add_parser("book-pages", help="Read a range of exact book pages from SQLite")
    query.add_argument("--db", type=Path, required=True)
    query.add_argument("--library", type=int, required=True)
    query.add_argument("--book", required=True, help="Parent Zotero item key")
    query.add_argument("--parent-sha256", required=True)
    query.add_argument("--first", type=int, required=True, help="First whole-book PDF page, inclusive")
    query.add_argument("--last", type=int, required=True, help="Last whole-book PDF page, inclusive")
    query.add_argument("--out", type=Path, help="Write private page text and coordinates under ignored data")
    query.add_argument("--topic", help="Write passage-review input for this topic instead of complete page rows")


def run_command(args):
    if args.command == "index-book-pages":
        from .folio_plan import load_plans
        return backfill(args.db, args.book_manifest, args.intake, args.commit, plans=load_plans(args.folio_plan))
    rows = book_window(args.db, args.library, args.book, args.parent_sha256, args.first, args.last)
    if args.topic and not args.out:
        raise ValueError("Topic-based review input requires a private output path")
    if args.out:
        payload = passage_group(rows, args.topic, args.parent_sha256) if args.topic else rows
        private_json(args.out, payload)
    return [{key: value for key, value in row.items() if key != "pdf_text"} for row in rows]


def passage_group(rows, topic, parent_document):
    """Prepare source windows without joining text across page boundaries."""
    from book_chapters.sentence_evidence import sentences

    segments = []
    for page in rows:
        units = [unit for unit in sentences(repair_line_wraps(page["pdf_text"])) if unit]
        for start in range(0, len(units), 3):
            segments.append({"number": len(segments) + 1, "book_pdf_page": page["book_pdf_page"],
                             "chapter_pdf_page": page["chapter_pdf_page"],
                             "printed_page": printed_value(page["printed_page_label"]),
                             "excerpt": " ".join(units[start:start + 4])})
    return [{"id": f"{parent_document[:12]}:{rows[0]['book_pdf_page']}-{rows[-1]['book_pdf_page']}",
             "heading": topic, "original_pdf_sha256": parent_document, "segments": segments,
             "pages": [{key: value for key, value in row.items() if key != "pdf_text"} for row in rows]}]
