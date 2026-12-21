"""Read Zotero attachments, extract locally with Docling, store derived records.

The original bytes stay in Zotero. Only an explicitly approved manifest may be
committed to a local SQLite database. No remote Docling services are enabled.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import zlib
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

from book_chapters.pipeline import Zotero, digest
from . import folio_plan, ligatures, page_map
from .dependencies import canonical_versions, dependency_versions, versions_sha256

SCHEMA_VERSION = 1
OPTIONS = {
    "do_ocr": False,
    "do_table_structure": True,
    "generate_page_images": False,
    "generate_picture_images": False,
    "do_picture_description": False,
    "do_picture_classification": False,
    "enable_remote_services": False,
    "allow_external_plugins": False,
}
MAX_SOURCE_BYTES = 200 * 1024 * 1024
DOCLING_REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements-docling.txt"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_id(*parts) -> str:
    return sha256("\x1f".join(str(part) for part in parts).encode()).hexdigest()


def pinned_docling_version() -> str:
    pins = [line.strip().split("==", 1)[1] for line in DOCLING_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("docling==")]
    if len(pins) != 1 or not pins[0]:
        raise ValueError("requirements-docling.txt must contain exactly one Docling version pin")
    return pins[0]


def enclosure_path(attachment: dict) -> Path:
    href = attachment.get("links", {}).get("enclosure", {}).get("href", "")
    uri = urlsplit(href)
    if uri.scheme != "file":
        raise ValueError("Zotero attachment is not a local file")
    raw = unquote(uri.path)
    if raw.startswith("/") and raw[2:3] == ":":
        raw = raw[1:]
    path = Path(raw)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_SOURCE_BYTES:
        raise ValueError("Attachment is unavailable or exceeds local size limit")
    return path


def alternative_formats(item: dict, children: list[dict]) -> list[dict]:
    """Catalog attached non-PDFs and bibliographic online leads, without fetching."""
    candidates = []
    for child in children:
        data = child["data"]
        kind = data.get("contentType", "")
        if kind in {"text/html", "application/epub+zip", "application/xml", "text/xml", "text/plain"}:
            candidates.append({"kind": "local_attachment", "format": kind, "attachment_key": child["key"]})
    data = item["data"]
    if data.get("DOI"):
        candidates.append({"kind": "doi_landing", "format": "unknown", "url": "https://doi.org/" + data["DOI"].strip()})
    if data.get("url") and data["url"].startswith(("https://", "http://")):
        candidates.append({"kind": "zotero_url", "format": "unknown", "url": data["url"]})
    return candidates


def crossref_formats(doi: str) -> list[dict]:
    """Look up public DOI metadata only; never download or ingest source text."""
    if not doi:
        return []
    url = "https://api.crossref.org/works/" + quote(doi.strip(), safe="")
    request = Request(url, headers={"User-Agent": "Paideia-local-source-discovery/0.1 (metadata-only)",
                                    "Accept": "application/json"})
    try:
        with urlopen(request, timeout=12) as response:
            record = json.load(response)["message"]
    except (HTTPError, URLError, TimeoutError, KeyError, ValueError):
        return []
    candidates = []
    for link in record.get("link", []):
        kind = link.get("content-type", "")
        href = link.get("URL", "")
        if kind in {"text/html", "text/xml", "application/xml", "application/epub+zip", "application/xhtml+xml"} and href.startswith("https://"):
            candidates.append({"kind": "crossref_fulltext_lead", "format": kind, "url": href,
                               "intended_application": link.get("intended-application", "")})
    return candidates


def prepare(keys: list[str], client=None, search_online=False) -> dict:
    client = client or Zotero()
    client.connect()
    sources = []
    for key in dict.fromkeys(keys):
        item = client.item(key)
        if not item or item["data"]["itemType"] in ("attachment", "note", "annotation"):
            raise ValueError(f"Zotero source item unavailable: {key}")
        children = client.children(key)
        pdfs = [child for child in children
                if child["data"].get("contentType") == "application/pdf" and not child["data"].get("deleted")]
        if len(pdfs) != 1:
            raise ValueError(f"Expected exactly one PDF under Zotero item {key}; found {len(pdfs)}")
        path = enclosure_path(pdfs[0])
        data = item["data"]
        alternatives = alternative_formats(item, children)
        if search_online:
            alternatives.extend(crossref_formats(data.get("DOI", "")))
        sources.append({
            "zotero_item_key": key,
            "zotero_library_id": item["library"]["id"],
            "zotero_attachment_key": pdfs[0]["key"],
            "title": data.get("title", ""),
            "item_type": data["itemType"],
            "date": data.get("date", ""),
            "doi": data.get("DOI", ""),
            "book_title": data.get("bookTitle", ""),
            "pages": data.get("pages", ""),
            "original_book_item_key": None,
            "original_pdf_start": None,
            "printed_page_start": None,
            "source_pdf": str(path),
            "source_sha256": digest(path),
            "source_bytes": path.stat().st_size,
            "alternative_formats": alternatives,
            "citation_status": "needs_review",
        })
    return {"schema_version": SCHEMA_VERSION, "approved_local_only": False,
            "zotero_server_id": client.server_id, "created_at": now(), "sources": sources}


def validate_manifest(manifest: dict, client=None) -> list[tuple[dict, Path]]:
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported manifest version")
    if not manifest.get("sources"):
        raise ValueError("Manifest contains no sources")
    if len({(s["zotero_library_id"], s["zotero_item_key"]) for s in manifest["sources"]}) != len(manifest["sources"]):
        raise ValueError("Duplicate source items in manifest")
    if client and manifest["zotero_server_id"] != client.server_id:
        raise ValueError("Zotero database changed since manifest preparation")
    verified = []
    for source in manifest["sources"]:
        if source.get("ocr_mode", "none") not in {"none", "tesseract_full_page"}:
            raise ValueError(f"Unsupported OCR mode for {source['zotero_item_key']}")
        for locator in ("original_pdf_start", "printed_page_start"):
            value = source.get(locator)
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError(f"Invalid {locator} for {source['zotero_item_key']}")
        path = Path(source["source_pdf"])
        if not path.is_file() or path.stat().st_size != source["source_bytes"] or digest(path) != source["source_sha256"]:
            raise ValueError(f"Source PDF changed or vanished for {source['zotero_item_key']}")
        if client:
            item = client.item(source["zotero_item_key"])
            attachment = client.item(source["zotero_attachment_key"])
            if not item or not attachment or item["library"]["id"] != source["zotero_library_id"] or attachment["data"].get("parentItem") != source["zotero_item_key"]:
                raise ValueError(f"Zotero reference changed for {source['zotero_item_key']}")
        verified.append((source, path))
    return verified


def settings_for(source: dict) -> dict:
    settings = dict(OPTIONS)
    if source.get("ocr_mode") == "tesseract_full_page":
        settings["do_ocr"] = True
        settings["ocr_mode"] = "tesseract_full_page"
        settings["ocr_language"] = "eng"
    return settings


def docling_converter(settings=None):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions()
    settings = settings or OPTIONS
    for name, value in settings.items():
        if name in {"ocr_mode", "ocr_language", "ligature_repair"}:
            continue
        setattr(options, name, value)
    if settings.get("ocr_mode") == "tesseract_full_page":
        options.ocr_options = TesseractCliOcrOptions(lang=[settings["ocr_language"]], force_full_page_ocr=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def page_and_bbox(element) -> tuple[int | None, str]:
    if not element.prov:
        return None, "[]"
    page = element.prov[0].page_no
    boxes = [provenance.bbox.model_dump(mode="json") for provenance in element.prov]
    return page, json.dumps(boxes, ensure_ascii=False)


def extracted_rows(document, extraction_id: str):
    elements = []
    cells = []
    for kind, items in (("text", document.texts), ("table", document.tables), ("figure", document.pictures)):
        for index, item in enumerate(items):
            page, bbox = page_and_bbox(item)
            element_id = stable_id(extraction_id, kind, item.self_ref or index)
            content = item.text if kind == "text" else ""
            caption_refs = [ref.cref for ref in getattr(item, "captions", [])]
            detail = {}
            if kind == "table":
                detail = {"num_rows": item.data.num_rows, "num_cols": item.data.num_cols}
                for cell_index, cell in enumerate(item.data.table_cells):
                    cells.append((element_id, cell_index, cell.start_row_offset_idx, cell.end_row_offset_idx,
                                  cell.start_col_offset_idx, cell.end_col_offset_idx, cell.text,
                                  json.dumps(cell.bbox.model_dump(mode="json") if cell.bbox else None)))
            elements.append((element_id, extraction_id, kind, item.self_ref,
                             str(item.label), content, page, bbox,
                             json.dumps(caption_refs), json.dumps(detail), "unreviewed"))
    return elements, cells


class IngestStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS sources (
                source_id TEXT PRIMARY KEY, zotero_library_id INTEGER NOT NULL,
                zotero_item_key TEXT NOT NULL, title TEXT NOT NULL, item_type TEXT NOT NULL,
                date TEXT, doi TEXT, book_title TEXT, pages TEXT, citation_status TEXT NOT NULL,
                UNIQUE(zotero_library_id, zotero_item_key)
            );
            CREATE TABLE IF NOT EXISTS documents (
                document_id TEXT PRIMARY KEY, format TEXT NOT NULL, byte_size INTEGER NOT NULL,
                first_seen TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS source_documents (
                source_id TEXT NOT NULL REFERENCES sources(source_id),
                document_id TEXT NOT NULL REFERENCES documents(document_id),
                zotero_attachment_key TEXT NOT NULL,
                original_book_item_key TEXT, original_pdf_start INTEGER, printed_page_start INTEGER,
                PRIMARY KEY(source_id,document_id)
            );
            CREATE TABLE IF NOT EXISTS extractions (
                extraction_id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(document_id),
                engine TEXT NOT NULL, settings_json TEXT NOT NULL, docling_version TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status='complete'), created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS elements (
                element_id TEXT PRIMARY KEY, extraction_id TEXT NOT NULL REFERENCES extractions(extraction_id),
                kind TEXT NOT NULL CHECK(kind IN ('text','table','figure')),
                docling_ref TEXT, label TEXT, content TEXT, local_page INTEGER,
                bbox_json TEXT NOT NULL, caption_refs_json TEXT NOT NULL, detail_json TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'unreviewed'
                    CHECK(review_status IN ('unreviewed','verified','rejected'))
            );
            CREATE INDEX IF NOT EXISTS idx_elements_extraction_page ON elements(extraction_id,local_page);
            CREATE TABLE IF NOT EXISTS table_cells (
                table_id TEXT NOT NULL REFERENCES elements(element_id), cell_index INTEGER NOT NULL,
                row_start INTEGER, row_end INTEGER, col_start INTEGER, col_end INTEGER,
                content TEXT, bbox_json TEXT NOT NULL, PRIMARY KEY(table_id,cell_index)
            );
            CREATE TABLE IF NOT EXISTS docling_exports (
                extraction_id TEXT PRIMARY KEY REFERENCES extractions(extraction_id),
                export_sha256 TEXT NOT NULL, export_zlib BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS extraction_dependencies (
                extraction_id TEXT PRIMARY KEY REFERENCES extractions(extraction_id),
                dependencies_sha256 TEXT NOT NULL, dependencies_json TEXT NOT NULL
            );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(elements)")}
            if "review_status" not in columns:
                db.execute("ALTER TABLE elements ADD COLUMN review_status TEXT NOT NULL DEFAULT 'unreviewed'")
            db.execute("BEGIN IMMEDIATE")
            page_map.create_schema(db)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def has_extraction(self, extraction_id):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM extractions WHERE extraction_id=?", (extraction_id,)).fetchone() is not None

    @staticmethod
    def _link_source(db, source):
        document_id = source["source_sha256"]
        source_id = stable_id(source["zotero_library_id"], source["zotero_item_key"])
        db.execute("INSERT OR IGNORE INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (source_id, source["zotero_library_id"], source["zotero_item_key"], source["title"],
                    source["item_type"], source["date"], source["doi"], source["book_title"],
                    source["pages"], source["citation_status"]))
        db.execute("INSERT OR IGNORE INTO documents VALUES (?,?,?,?)",
                   (document_id, "application/pdf", source["source_bytes"], now()))
        db.execute("INSERT OR IGNORE INTO source_documents VALUES (?,?,?,?,?,?)",
                   (source_id, document_id, source["zotero_attachment_key"],
                    source.get("original_book_item_key"), source.get("original_pdf_start"),
                    source.get("printed_page_start")))

    def link_existing(self, source, pages, folio_review=None):
        with closing(self.connect()) as db, db:
            self._link_source(db, source)
            self._store_pages(db, source, pages, folio_review)

    @staticmethod
    def _store_pages(db, source, pages, folio_review):
        source_id = stable_id(source["zotero_library_id"], source["zotero_item_key"])
        document = source["source_sha256"]
        linked = db.execute("""SELECT zotero_attachment_key,original_book_item_key,original_pdf_start
                               FROM source_documents WHERE source_id=? AND document_id=?""",
                            (source_id, document)).fetchone()
        expected = (source["zotero_attachment_key"], source.get("original_book_item_key"),
                    source.get("original_pdf_start"))
        if linked != expected:
            raise ValueError("Existing attachment linkage differs from the approved intake")
        page_map.store_records(db, source_id, document, pages)
        page_map.apply_review(db, source_id, document, folio_review)

    def store(self, source: dict, document, version: str, settings: dict, pages, folio_review=None) -> dict:
        document_id = source["source_sha256"]
        settings_json = json.dumps(settings, sort_keys=True)
        extraction_id = stable_id(document_id, "docling", version, settings_json)
        elements, cells = extracted_rows(document, extraction_id)
        if any(row[6] is not None and not 1 <= row[6] <= len(pages) for row in elements):
            raise ValueError("Docling element is outside the stored PDF page range")
        if not any(row[2] == "text" and row[5].strip() for row in elements):
            raise ValueError("No extracted text; OCR or manual handling is required")
        export_bytes = json.dumps(document.export_to_dict(), ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")).encode("utf-8")
        export_sha256 = sha256(export_bytes).hexdigest()
        compressed_export = zlib.compress(export_bytes)
        dependencies = dependency_versions()
        dependencies_json = canonical_versions(dependencies)
        dependencies_sha256 = versions_sha256(dependencies)
        with closing(self.connect()) as db, db:
            self._link_source(db, source)
            db.execute("INSERT OR IGNORE INTO extractions VALUES (?,?,?,?,?,?,?)",
                       (extraction_id, document_id, "docling", settings_json, version, "complete", now()))
            db.executemany("""INSERT OR IGNORE INTO elements
                (element_id,extraction_id,kind,docling_ref,label,content,local_page,
                 bbox_json,caption_refs_json,detail_json,review_status)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", elements)
            db.executemany("INSERT OR IGNORE INTO table_cells VALUES (?,?,?,?,?,?,?,?)", cells)
            db.execute("INSERT OR IGNORE INTO docling_exports VALUES (?,?,?)",
                       (extraction_id, export_sha256, compressed_export))
            db.execute("INSERT OR IGNORE INTO extraction_dependencies VALUES (?,?,?)",
                       (extraction_id, dependencies_sha256, dependencies_json))
            self._store_pages(db, source, pages, folio_review)
        return {"source_key": source["zotero_item_key"], "extraction_id": extraction_id,
                "texts": sum(row[2] == "text" for row in elements),
                "tables": sum(row[2] == "table" for row in elements),
                "figures": sum(row[2] == "figure" for row in elements), "cells": len(cells)}

    def summary(self):
        with closing(self.connect()) as db:
            return {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                    for name in ("sources", "documents", "extractions", "elements", "table_cells")}


def ligature_repair(path: Path, settings: dict, folder: Path) -> tuple[Path, dict]:
    """The PDF Docling should read, and the extraction settings (D-072).

    When a font of the PDF maps ligature glyphs to their last letter only, Docling reads a repaired copy written
    in ``folder``, and the settings record the repair, so the extraction ID names it. The source's bytes, and so
    its document ID, are unchanged. Otherwise the PDF itself, with the settings unchanged."""
    if not any(row["status"] == "wrong" for row in ligatures.scan(path)):
        return path, settings
    repaired = Path(folder) / f"{digest(path)}.repaired.pdf"
    record = ligatures.repair(path, repaired)
    return repaired, {**settings, "ligature_repair": {"method": record["method"], "fixes": record["fixes"]}}


def missing_folios(verified, plans, parent):
    """Sources whose PDF has no reviewed printed folio plan, directly or through its parent book."""
    return [source["zotero_item_key"] for source, path in verified
            if page_map.select_review(source, page_map.records(source, path, parent), plans, parent) is None]


def ingest(manifest_path: Path, db_path: Path, commit=False, client=None, converter=None, *, book_manifest=None,
           folio_plans=(), without_folios=False, folio_dir=None):
    """Preview or ingest an approved manifest.

    A source with no reviewed folio plan, given or through its parent book, gets one made and
    auto-reviewed first in ``folio_dir`` (default: ``folios`` beside the manifest). Sources whose
    plans settle every page are ingested with them; pages left pending stop a commit, listed for
    review (D-066). ``without_folios=True`` skips this on purpose.
    """
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    client = client or Zotero()
    client.connect()
    verified = validate_manifest(manifest, client)
    plans = folio_plan.load_plans(folio_plans)
    parent = page_map.ParentBook(book_manifest, plans) if book_manifest else None
    page_map.check_plan_targets(plans, (source for source, _ in verified), parent)
    made, pending = {}, {}
    if not without_folios and (missing := missing_folios(verified, plans, parent)):
        folder = Path(folio_dir) if folio_dir else manifest_path.parent / "folios"
        for source, path in verified:
            if (key := source["zotero_item_key"]) in missing:
                plan_path, open_pages = folio_plan.auto_plan(path, key, folder)
                (pending if open_pages else made)[key] = (plan_path, open_pages)
        if made:
            plans = folio_plan.load_plans([*folio_plans, *(plan_path for plan_path, _ in made.values())])
            parent = page_map.ParentBook(book_manifest, plans) if book_manifest else None
            page_map.check_plan_targets(plans, (source for source, _ in verified), parent)
        if unsettled := set(missing_folios(verified, plans, parent)) - set(pending):
            raise ValueError("No reviewed printed folio plan for " + ", ".join(sorted(unsettled)) +
                             "; run plan-folios, review it and pass --folio-plan (or --without-folios)")
        if pending and commit:
            raise ValueError(folio_plan.review_needed(pending))
    folios = {**({"folio_plans_made": {key: str(path) for key, (path, _) in made.items()}} if made else {}),
              **({"folio_review_needed": {key: {"plan": str(path), "pdf_pages": folio_plan.page_ranges(pages)}
                                          for key, (path, pages) in pending.items()}} if pending else {})}
    repairs = sorted(source["zotero_item_key"] for source, path in verified
                     if any(row["status"] == "wrong" for row in ligatures.scan(path)))
    folios = {**folios, **({"ligature_repairs": repairs} if repairs else {})}
    if not commit:
        if parent or plans:
            for source, path in verified:
                if source["zotero_item_key"] in pending:
                    continue
                pages = page_map.records(source, path, parent)
                page_map.select_review(source, pages, plans, parent)
        return {"ready": len(verified) - len(pending),
                "local_pdf_bytes": sum(source["source_bytes"] for source, _ in verified), **folios}
    if manifest.get("approved_local_only") is not True:
        raise ValueError("Owner-approved local-only policy must be recorded in manifest before commit")
    version = importlib.metadata.version("docling")
    if version != pinned_docling_version():
        raise ValueError(f"Unreviewed Docling version: {version}")
    store = IngestStore(db_path)
    converters = {}
    results = []
    scratch = tempfile.TemporaryDirectory(prefix="paideia-ligatures-")
    for source, path in verified:
        pages = page_map.records(source, path, parent)
        if digest(path) != source["source_sha256"]:
            raise ValueError("Source PDF changed during page indexing")
        review = page_map.select_review(source, pages, plans, parent)
        read_path, settings = ligature_repair(path, settings_for(source), Path(scratch.name))
        settings_json = json.dumps(settings, sort_keys=True)
        extraction_id = stable_id(source["source_sha256"], "docling", version, settings_json)
        if store.has_extraction(extraction_id):
            if parent:
                parent.verify_unchanged()
            store.link_existing(source, pages, review)
            results.append({"source_key": source["zotero_item_key"], "status": "already_extracted"})
            continue
        mode = source.get("ocr_mode", "none")
        if converter is None and mode not in converters:
            converters[mode] = docling_converter(settings)
        active_converter = converter or converters[mode]
        result = active_converter.convert(str(read_path))
        if getattr(result.status, "value", result.status) != "success":
            raise RuntimeError(f"Docling did not complete source {source['zotero_item_key']}: {result.status}")
        if digest(path) != source["source_sha256"]:
            raise ValueError(f"Source PDF changed during conversion for {source['zotero_item_key']}")
        if parent:
            parent.verify_unchanged()
        counts = store.store(source, result.document, version, settings, pages, review)
        repaired = {"ligature_repair": len(settings["ligature_repair"]["fixes"])} if "ligature_repair" in settings else {}
        results.append({**counts, **repaired, "status": "ingested"})
    scratch.cleanup()
    return {"results": results, "database": store.summary(), **folios}


def main():
    parser = argparse.ArgumentParser(description="Local Docling source ingestion pilot")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="Create a private source manifest from Zotero")
    prep.add_argument("--keys", nargs="+", required=True)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--search-online", action="store_true", help="Query public Crossref DOI metadata for non-PDF full-text leads")
    run = sub.add_parser("ingest", help="Preview or ingest an approved manifest")
    run.add_argument("manifest", type=Path)
    run.add_argument("--db", type=Path, required=True)
    run.add_argument("--commit", action="store_true")
    run.add_argument("--book-manifest", type=Path, help="Use the approved parent PDF page labels")
    run.add_argument("--folio-plan", type=Path, action="append", default=[])
    run.add_argument("--without-folios", action="store_true",
                     help="Ingest sources that have no reviewed printed folio plan")
    run.add_argument("--folio-dir", type=Path,
                     help="Where missing folio plans are made and auto-reviewed (default: folios beside the manifest)")
    page_map.add_commands(sub)
    folio_plan.add_commands(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.out.exists():
            parser.error("Manifest exists; refusing to overwrite it")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        manifest = prepare(args.keys, search_online=args.search_online)
        args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"sources": len(manifest["sources"]),
                          "local_non_pdf": sum(any(x["kind"] == "local_attachment" for x in s["alternative_formats"])
                                               for s in manifest["sources"]),
                          "crossref_non_pdf_leads": sum(sum(x["kind"] == "crossref_fulltext_lead" for x in s["alternative_formats"])
                                                        for s in manifest["sources"])}))
    elif args.command == "ingest":
        page_map.check_private_path(args.folio_dir or args.manifest.parent / "folios")
        print(json.dumps(ingest(args.manifest, args.db, args.commit, book_manifest=args.book_manifest,
                                folio_plans=args.folio_plan, without_folios=args.without_folios,
                                folio_dir=args.folio_dir),
                         ensure_ascii=False, indent=2))
    else:
        command = folio_plan if args.command in {"plan-folios", "label-pdf-copy"} else page_map
        print(json.dumps(command.run_command(args), ensure_ascii=False, indent=2))
