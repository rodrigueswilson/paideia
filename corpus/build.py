"""Build or refresh a corpus store: pages, convert (or import), structure, sentences, index."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from book_chapters.pipeline import check_pdf, digest
from source_ingest import folio_plan, page_map

from . import convert, pages, search, sentences, structure
from .runner import Stage, run_stage
from .store import connect, hash_value, now, stable_id, summary


def register_document(db, path: Path, *, zotero_library_id=None, zotero_item_key=None) -> str:
    reader = check_pdf(path)
    document_id = digest(path)
    size = path.stat().st_size
    existing = db.execute("SELECT byte_size, page_count FROM documents WHERE document_id=?", (document_id,)).fetchone()
    if existing and (existing["byte_size"], existing["page_count"]) != (size, len(reader.pages)):
        raise ValueError("Stored document record differs from the PDF with the same hash")
    with db:
        db.execute("""INSERT INTO documents (document_id, format, byte_size, page_count, zotero_library_id,
                      zotero_item_key, first_seen) VALUES (?,?,?,?,?,?,?) ON CONFLICT(document_id) DO NOTHING""",
                   (document_id, "application/pdf", size, len(reader.pages), zotero_library_id, zotero_item_key, now()))
        if zotero_item_key:
            db.execute("""UPDATE documents SET zotero_library_id=COALESCE(zotero_library_id, ?),
                          zotero_item_key=COALESCE(zotero_item_key, ?) WHERE document_id=?""",
                       (zotero_library_id, zotero_item_key, document_id))
    return document_id


def node_input_hash(db, extraction_id: str) -> str:
    row = db.execute("SELECT docling_json_sha256 FROM extractions WHERE extraction_id=?", (extraction_id,)).fetchone()
    return hash_value({"extraction_id": extraction_id, "docling_json_sha256": row[0]})


def structure_stages(db, extraction_id: str, *, load_document=convert.load_document, force=False,
                     structure_params=None, sentence_params=None) -> list[dict]:
    """Run structure, sentences and index for an extraction already in the store."""
    results = []
    stage = Stage(structure.STAGE, structure.VERSION, structure.stage_function(load_document),
                  {**structure.DEFAULT_PARAMS, **(structure_params or {})}, structure.current_hash)
    results.append(run_stage(db, stage, extraction_id, node_input_hash(db, extraction_id), force=force))
    stage = Stage(sentences.STAGE, sentences.VERSION, sentences.run,
                  {**sentences.DEFAULT_PARAMS, **(sentence_params or {})}, sentences.current_hash)
    # Page text confirms character-span repairs, so it is part of the sentence stage's input.
    document_id = db.execute("SELECT document_id FROM extractions WHERE extraction_id=?",
                             (extraction_id,)).fetchone()[0]
    sentence_input = hash_value({"nodes": structure.current_hash(db, extraction_id),
                                 "pages": pages.current_hash(db, document_id)})
    results.append(run_stage(db, stage, extraction_id, sentence_input, force=force))
    stage = Stage(search.STAGE, search.VERSION, search.run, dict(search.DEFAULT_PARAMS), search.current_hash)
    results.append(run_stage(db, stage, extraction_id, sentences.current_hash(db, extraction_id), force=force))
    return results


def manifest_source(manifest_path: Path, item_key: str) -> dict:
    """Read one source record from an approved ``source_ingest`` manifest."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    found = [source for source in manifest.get("sources", []) if source.get("zotero_item_key") == item_key]
    if len(found) != 1:
        raise ValueError("The manifest must contain exactly one source with that Zotero item key")
    return found[0]


def _report(document_id, extraction_id, results, db) -> dict:
    bad = sentences.verify(db, extraction_id)
    if bad:
        raise ValueError(f"{len(bad)} sentences do not match their stored offsets")
    return {"document_id": document_id, "extraction_id": extraction_id,
            "stages": [{key: result[key] for key in ("stage", "status", "run_id")} | result["summary"]
                       for result in results],
            "store": summary(db)}


def build(db_path, pdf_path, *, docling_json=None, converter=None, original_pdf_start=None,
          printed_page_start=None, is_whole_book=False, zotero_library_id=None, zotero_item_key=None,
          source_manifest=None, book_manifest=None, folio_plans=(), force=False,
          load_document=convert.load_document, docling_trial_version=None, without_folios=False,
          folio_dir=None) -> dict:
    """Build from a PDF.

    With ``source_manifest`` the page map follows that approved intake record, plus
    ``book_manifest`` and ``folio_plans`` exactly as in ``source_ingest``. Otherwise
    the offsets given here are used, with any folio plan of this PDF.

    The PDF needs a reviewed printed folio plan (D-066), given in ``folio_plans`` or
    through the parent book. Without one, a plan is made and auto-reviewed in ``folio_dir``
    (default: ``folios`` beside the source manifest, else beside the store) and used when it
    settles every page; pending pages stop the build, listed for review.
    ``without_folios=True`` builds without a plan on purpose.
    """
    pdf_path = Path(pdf_path)
    folio_plans = tuple(folio_plans)
    db = connect(db_path)
    try:
        if source_manifest is not None:
            if not zotero_item_key:
                raise ValueError("A source manifest needs the Zotero item key of the source")
            source = manifest_source(source_manifest, zotero_item_key)
            if digest(pdf_path) != source["source_sha256"]:
                raise ValueError("The PDF differs from the approved intake record")
            zotero_library_id = source["zotero_library_id"]
            intake = {key: source.get(key) for key in ("item_type", "title", "pages", "original_pdf_start",
                                                       "printed_page_start", "original_book_item_key",
                                                       "zotero_attachment_key")}
        else:
            if book_manifest:
                raise ValueError("A book manifest needs the source manifest it was reviewed with")
            source = pages.plain_source(digest(pdf_path), original_pdf_start=original_pdf_start,
                                        printed_page_start=printed_page_start, is_whole_book=is_whole_book)
            intake = {key: source[key] for key in ("item_type", "original_pdf_start", "printed_page_start")}
        made = None
        if not without_folios and not pages.has_review(pdf_path, source, book_manifest=book_manifest,
                                                         folio_plans=folio_plans):
            folder = Path(folio_dir) if folio_dir else auto_folio_dir(db_path, source_manifest)
            name = zotero_item_key or f"{pdf_path.stem}.{source['source_sha256'][:12]}"
            made, open_pages = folio_plan.auto_plan(pdf_path, name, folder)
            if open_pages:
                raise ValueError(folio_plan.review_needed({name: (made, open_pages)}))
            folio_plans = (*folio_plans, made)
            pages.require_review(pdf_path, source, book_manifest=book_manifest, folio_plans=folio_plans)
        document_id = register_document(db, pdf_path, zotero_library_id=zotero_library_id,
                                        zotero_item_key=zotero_item_key)
        results = []
        stage = Stage(pages.STAGE, pages.VERSION,
                      pages.stage_function(pdf_path, source, book_manifest=book_manifest, folio_plans=folio_plans),
                      {"intake": intake}, pages.current_hash)
        page_input = hash_value({"document_id": document_id,
                                 "book_manifest_sha256": digest(Path(book_manifest)) if book_manifest else None,
                                 "folio_plans_sha256": sorted(digest(Path(plan)) for plan in folio_plans)})
        results.append(run_stage(db, stage, document_id, page_input, force=force))
        if docling_json is not None:
            json_sha = sha256(Path(docling_json).read_bytes()).hexdigest()
            params = {"mode": "import_json"}
            input_hash = hash_value({"document_id": document_id, "docling_json_sha256": json_sha})
        else:
            params = {"mode": "convert", "docling_version": convert.docling_version(docling_trial_version),
                      "trial": docling_trial_version is not None, "settings": dict(convert.OPTIONS)}
            input_hash = document_id
        stage = Stage(convert.STAGE, convert.VERSION,
                      convert.stage_function(pdf_path, docling_json=docling_json, converter=converter,
                                             trial_version=docling_trial_version),
                      params, convert.current_hash)
        converted = run_stage(db, stage, document_id, input_hash, force=force)
        results.append(converted)
        extraction_id = converted["summary"]["extraction_id"]
        results.extend(structure_stages(db, extraction_id, load_document=load_document, force=force))
        report = _report(document_id, extraction_id, results, db)
        return {**report, "folio_plan_made": str(made)} if made else report
    finally:
        db.close()


def auto_folio_dir(db_path, source_manifest=None) -> Path:
    """Where ``build`` keeps the folio plans it makes: beside the source manifest, else beside the store."""
    return Path(source_manifest or db_path).resolve().parent / "folios"


def choose_document(source_db, source_id: str, *, attachment_key=None, extraction_id=None) -> tuple:
    """The ingested document of a source: ``(document_id, format, byte_size, choice)``.

    A source may hold several documents, for example an original PDF and its labelled copy
    (D-066). ``attachment_key`` or ``extraction_id`` picks one. Otherwise documents whose page
    text and reviewed folios are identical are the same pages relabelled, and the newest
    (the current Zotero attachment) is used; documents that differ need ``attachment_key``.
    """
    linked = source_db.execute("""SELECT sd.document_id, d.format, d.byte_size, sd.zotero_attachment_key,
                                         d.first_seen FROM source_documents sd JOIN documents d USING(document_id)
                                  WHERE sd.source_id=? ORDER BY d.first_seen""", (source_id,)).fetchall()
    if not linked:
        raise ValueError("Expected exactly one ingested document for that Zotero item")
    if attachment_key is not None:
        linked = [row for row in linked if row[3] == attachment_key]
        if len(linked) != 1:
            raise ValueError("No ingested document of that Zotero item has that attachment key")
        return (*linked[0][:3], "attachment_key")
    if extraction_id is not None and len(linked) > 1:
        owner = source_db.execute("SELECT document_id FROM extractions WHERE extraction_id=?",
                                  (extraction_id,)).fetchone()
        linked = [row for row in linked if owner and row[0] == owner[0]]
        if len(linked) != 1:
            raise ValueError("That extraction belongs to no ingested document of this Zotero item")
        return (*linked[0][:3], "extraction")
    if len(linked) == 1:
        return (*linked[0][:3], "only")
    has_folios = page_map.folio_columns(source_db)
    folio = "reviewed_folio" if has_folios else "NULL"
    pages = [source_db.execute(f"""SELECT pdf_text, {folio} FROM source_pages WHERE source_id=? AND document_id=?
                                   ORDER BY local_page""", (source_id, row[0])).fetchall() for row in linked]
    if any(not rows or rows != pages[0] for rows in pages):
        found = ", ".join(f"{row[3]} ({row[4][:10]})" for row in linked)
        raise ValueError(f"This Zotero item has {len(linked)} ingested documents whose pages differ "
                         f"(attachments {found}); pass --attachment-key")
    return (*linked[-1][:3], "newest_of_identical")


def build_from_ingest(db_path, source_db_path, *, zotero_library_id: int, zotero_item_key: str,
                      extraction_id: str | None = None, force=False, load_document=convert.load_document,
                      without_folios=False, attachment_key=None) -> dict:
    """Build from an existing ``source_ingest`` store: its page map and its saved Docling export.

    Every page must carry a reviewed printed folio in the ingest store (D-066), unless
    ``without_folios=True``. When the item has several documents, ``choose_document`` picks one.

    Opens the ingest store read-only. Reads neither the PDF nor Zotero, and does not run
    Docling. Extractions ingested before exports were saved have no ``docling_exports`` row;
    rebuild those from the PDF with ``build``.
    """
    source_db = sqlite3.connect(f"file:{Path(source_db_path).resolve().as_posix()}?mode=ro", uri=True)
    db = connect(db_path)
    try:
        source_id = stable_id(zotero_library_id, zotero_item_key)
        document_id, kind, size, choice = choose_document(source_db, source_id, attachment_key=attachment_key,
                                                          extraction_id=extraction_id)
        if not source_db.execute("SELECT 1 FROM sqlite_master WHERE name='docling_exports'").fetchone():
            raise ValueError("The ingest store predates saved Docling exports; rebuild from the PDF")
        saved_rows = source_db.execute(
            """SELECT e.extraction_id, e.settings_json FROM extractions e JOIN docling_exports x USING(extraction_id)
               WHERE e.document_id=? ORDER BY e.created_at""", (document_id,)).fetchall()
        saved = [row[0] for row in saved_rows]
        # D-072: an export made from a ligature-repaired copy supersedes the document's others
        repaired = [row[0] for row in saved_rows if "ligature_repair" in json.loads(row[1] or "{}")]
        if extraction_id is None and len(repaired) == 1:
            extraction_id = repaired[0]
        if extraction_id is None:
            if len(saved) != 1:
                raise ValueError(f"{len(saved)} saved Docling exports for this document; pass an extraction ID")
            extraction_id = saved[0]
        elif extraction_id not in saved:
            raise ValueError("That extraction has no saved Docling export")
        if not without_folios:
            pages.require_ingest_review(source_db, source_id, document_id)
        page_count = source_db.execute("SELECT COUNT(*) FROM source_pages WHERE source_id=? AND document_id=?",
                                       (source_id, document_id)).fetchone()[0]
        existing = db.execute("SELECT byte_size, page_count FROM documents WHERE document_id=?",
                              (document_id,)).fetchone()
        if existing and (existing["byte_size"], existing["page_count"]) != (size, page_count):
            raise ValueError("Stored document record differs from the ingest store")
        with db:
            db.execute("""INSERT INTO documents (document_id, format, byte_size, page_count, zotero_library_id,
                          zotero_item_key, first_seen) VALUES (?,?,?,?,?,?,?) ON CONFLICT(document_id) DO NOTHING""",
                       (document_id, kind, size, page_count, zotero_library_id, zotero_item_key, now()))
        results = []
        stage = Stage(pages.STAGE, pages.VERSION, pages.ingest_stage_function(source_db, source_id),
                      {"from": "ingest_store"}, pages.current_hash)
        results.append(run_stage(db, stage, document_id,
                                 pages.ingest_input_hash(source_db, source_id, document_id), force=force))
        export_sha = source_db.execute("SELECT export_sha256 FROM docling_exports WHERE extraction_id=?",
                                       (extraction_id,)).fetchone()[0]
        stage = Stage(convert.STAGE, convert.VERSION, convert.ingest_stage_function(source_db, extraction_id),
                      {"mode": "ingest_export"}, convert.current_hash)
        results.append(run_stage(db, stage, document_id,
                                 hash_value({"extraction_id": extraction_id, "export_sha256": export_sha}),
                                 force=force))
        results.extend(structure_stages(db, extraction_id, load_document=load_document, force=force))
        return {**_report(document_id, extraction_id, results, db), "document_choice": choice}
    finally:
        db.close()
        source_db.close()
