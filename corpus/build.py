"""Build or refresh a corpus store for one PDF: pages, convert, structure, sentences, index."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from book_chapters.pipeline import check_pdf, digest

from . import convert, pages, search, sentences, structure
from .runner import Stage, run_stage
from .store import connect, hash_value, now, summary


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
    results.append(run_stage(db, stage, extraction_id, structure.current_hash(db, extraction_id), force=force))
    stage = Stage(search.STAGE, search.VERSION, search.run, dict(search.DEFAULT_PARAMS), search.current_hash)
    results.append(run_stage(db, stage, extraction_id, sentences.current_hash(db, extraction_id), force=force))
    return results


def build(db_path, pdf_path, *, docling_json=None, converter=None, original_pdf_start=None,
          printed_page_start=None, is_whole_book=False, zotero_library_id=None, zotero_item_key=None,
          force=False, load_document=convert.load_document) -> dict:
    pdf_path = Path(pdf_path)
    db = connect(db_path)
    try:
        document_id = register_document(db, pdf_path, zotero_library_id=zotero_library_id,
                                        zotero_item_key=zotero_item_key)
        results = []
        page_params = {"original_pdf_start": original_pdf_start, "printed_page_start": printed_page_start,
                       "is_whole_book": is_whole_book}
        stage = Stage(pages.STAGE, pages.VERSION, pages.stage_function(pdf_path), page_params, pages.current_hash)
        results.append(run_stage(db, stage, document_id, document_id, force=force))
        if docling_json is not None:
            json_sha = sha256(Path(docling_json).read_bytes()).hexdigest()
            params = {"mode": "import_json"}
            input_hash = hash_value({"document_id": document_id, "docling_json_sha256": json_sha})
        else:
            params = {"mode": "convert", "docling_version": convert.PINNED_DOCLING,
                      "settings": dict(convert.OPTIONS)}
            input_hash = document_id
        stage = Stage(convert.STAGE, convert.VERSION,
                      convert.stage_function(pdf_path, docling_json=docling_json, converter=converter),
                      params, convert.current_hash)
        converted = run_stage(db, stage, document_id, input_hash, force=force)
        results.append(converted)
        extraction_id = converted["summary"]["extraction_id"]
        results.extend(structure_stages(db, extraction_id, load_document=load_document, force=force))
        bad = sentences.verify(db, extraction_id)
        if bad:
            raise ValueError(f"{len(bad)} sentences do not match their stored offsets")
        return {"document_id": document_id, "extraction_id": extraction_id,
                "stages": [{key: result[key] for key in ("stage", "status", "run_id")} | result["summary"]
                           for result in results],
                "store": summary(db)}
    finally:
        db.close()
