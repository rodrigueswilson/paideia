"""Prepare chapter manifests and apply reviewed chapters to local Zotero.

Only local files are read. Zotero writes require both manifest approval and an
explicit --commit invocation; the local API key is retained in memory only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from pypdf import PdfReader, PdfWriter

API = "http://127.0.0.1:23119/api"
# Zotero remembers an "Always Allow" grant per app name (D-036). Every Paideia
# writer must use this one name so a single grant covers all of them; changing
# it makes Zotero prompt again.
ZOTERO_APP_NAME = "Paideia reviewed paper additions"
KEY_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
MAX_PDF_BYTES = 200 * 1024 * 1024


def digest(path: Path, algorithm="sha256") -> str:
    value = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def check_pdf(path: Path) -> PdfReader:
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_PDF_BYTES:
        raise ValueError("PDF is missing, empty, or exceeds the 200 MB local processing limit")
    reader = PdfReader(path, strict=True)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDFs need separate owner handling")
    return reader


def bookmarks(reader: PdfReader) -> list[dict]:
    found = []

    def walk(nodes, depth=0):
        for node in nodes:
            if isinstance(node, list):
                walk(node, depth + 1)
                continue
            try:
                page = reader.get_destination_page_number(node) + 1
                title = str(node.title).strip()
            except (AttributeError, KeyError, ValueError):
                continue
            if title and 1 <= page <= len(reader.pages):
                found.append({"title": title, "start_page": page, "depth": depth})

    walk(reader.outline)
    return found


def page_label(reader: PdfReader, page_number: int) -> str:
    try:
        return str(reader.page_labels[page_number - 1])
    except (AttributeError, IndexError):
        return str(page_number)


def make_manifest(pdf: Path, book_key: str) -> dict:
    reader = check_pdf(pdf)
    marks = bookmarks(reader)
    candidates = []
    for index, mark in enumerate(marks):
        later = [m["start_page"] for m in marks[index + 1:]
                 if m["start_page"] > mark["start_page"] and m["depth"] <= mark["depth"]]
        end = min(later) - 1 if later else len(reader.pages)
        if end < mark["start_page"]:
            continue
        title = mark["title"]
        candidates.append({
            "include": bool(re.match(r"^(?:chapter\s+)?\d+[\s:-]+\S", title, re.I)),
            "title": title, "start_page": mark["start_page"], "end_page": end,
            "printed_pages": f"{page_label(reader, mark['start_page'])}-{page_label(reader, end)}",
            "authors": [], "doi": "", "bookmark_depth": mark["depth"],
        })
    return {
        "schema_version": 1, "approved": False,
        "source_pdf": str(pdf.resolve()), "source_sha256": digest(pdf),
        "source_pages": len(reader.pages), "zotero_book_key": book_key,
        "editors": [], "chapters": candidates,
        "review_notes": "Review include flags, chapter boundaries, printed pages, title, authors, editors, edition/year and DOI before setting approved=true.",
    }


def selected_chapters(manifest: dict) -> list[dict]:
    chapters = [c for c in manifest["chapters"] if c.get("include")]
    if not chapters:
        raise ValueError("No chapters selected; edit the manifest first")
    pages = manifest["source_pages"]
    ordered = sorted(chapters, key=lambda c: c["start_page"])
    last_end = 0
    for chapter in ordered:
        start, end = chapter["start_page"], chapter["end_page"]
        if not isinstance(start, int) or not isinstance(end, int) or not 1 <= start <= end <= pages:
            raise ValueError("Invalid chapter page bounds")
        if start <= last_end:
            raise ValueError("Selected chapters overlap")
        if not chapter.get("title", "").strip() or not chapter.get("printed_pages", "").strip():
            raise ValueError("Every chapter needs a title and printed page range")
        if not chapter.get("authors"):
            raise ValueError(f"Chapter authors missing: {chapter['title']}")
        last_end = end
    return ordered


def read_manifest(path: Path) -> tuple[dict, Path]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported manifest version")
    pdf = Path(manifest["source_pdf"])
    reader = check_pdf(pdf)
    if len(reader.pages) != manifest["source_pages"] or digest(pdf) != manifest["source_sha256"]:
        raise ValueError("Source PDF changed after planning")
    selected_chapters(manifest)
    return manifest, pdf


class Zotero:
    def __init__(self, base=API):
        self.base = base.rstrip("/")
        self.server_id = None
        self.key = None

    def request(self, path, method="GET", body=None, headers=None, allow_404=False):
        url = path if path.startswith("http://") else self.base + path
        req_headers = dict(headers or {})
        if self.server_id:
            req_headers["Zotero-Server-ID"] = self.server_id
        if self.key and method != "GET":
            req_headers["Zotero-API-Key"] = self.key
        request = Request(url, data=body, method=method, headers=req_headers)
        try:
            with urlopen(request, timeout=180) as response:
                raw = response.read()
                content_type = response.headers.get("Content-Type", "")
                parsed = json.loads(raw) if raw and content_type.startswith("application/json") else raw
                return response.status, parsed, response.headers
        except HTTPError as error:
            if allow_404 and error.code == 404:
                return 404, None, error.headers
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Zotero {method} {urlsplit(url).path} returned HTTP {error.code}: {detail}") from None

    def connect(self):
        self.server_id = self.request("/")[2]["Zotero-Server-ID"]

    def authorize(self, app_name=ZOTERO_APP_NAME):
        payload = json.dumps({"appName": app_name}).encode()
        result = self.request("/local/authorize", "POST", payload,
                              {"Content-Type": "application/json"})[1]
        if not result.get("remember"):
            raise RuntimeError("Choose Always Allow in Zotero; attachment uploads need multiple writes")
        self.key = result["key"]

    def item(self, key):
        return self.request(f"/users/0/items/{key}", allow_404=True)[1]

    def book_sections(self):
        items, start = [], 0
        while True:
            batch = self.request(f"/users/0/items?itemType=bookSection&limit=100&start={start}")[1]
            items.extend(batch)
            if len(batch) < 100:
                break
            start += 100
        return items

    def children(self, key):
        return self.request(f"/users/0/items/{key}/children?limit=100")[1]

    def create(self, records):
        if not records:
            return
        version = self.request("/users/0/items?limit=1")[2]["Last-Modified-Version"]
        result = self.request("/users/0/items", "POST", json.dumps(records, ensure_ascii=False).encode(),
                              {"Content-Type": "application/json", "If-Unmodified-Since-Version": version})[1]
        if result.get("failed") or len(result.get("success", {})) + len(result.get("unchanged", {})) != len(records):
            raise RuntimeError(f"Zotero item creation failed: {result.get('failed')}")

    def patch(self, key, version, changes):
        self.request(f"/users/0/items/{key}", "PATCH", json.dumps(changes).encode(),
                     {"Content-Type": "application/json", "If-Unmodified-Since-Version": str(version)})

    def upload(self, key, path: Path):
        item = self.item(key)
        md5 = digest(path, "md5")
        if item["data"].get("md5") == md5:
            return
        if item["data"].get("md5"):
            raise ValueError("Existing attachment has different content; review manually")
        endpoint = f"/users/0/items/{key}/file"
        headers = {"Content-Type": "application/x-www-form-urlencoded", "If-None-Match": "*"}
        fields = {"md5": md5, "filename": path.name, "filesize": path.stat().st_size,
                  "mtime": int(path.stat().st_mtime * 1000)}
        authorization = self.request(endpoint, "POST", urlencode(fields).encode(), headers)[1]
        if not authorization.get("exists"):
            url = authorization["url"]
            if urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
                raise RuntimeError("Zotero returned a nonlocal upload destination")
            body = authorization.get("prefix", "").encode() + path.read_bytes() + authorization.get("suffix", "").encode()
            status = self.request(url, "POST", body, {"Content-Type": authorization["contentType"]})[0]
            if status != 201:
                raise RuntimeError("PDF upload was not accepted")
            status = self.request(endpoint, "POST", urlencode({"upload": authorization["uploadKey"]}).encode(), headers)[0]
            if status != 204:
                raise RuntimeError("PDF upload was not registered")
        if self.item(key)["data"].get("md5") != md5:
            raise RuntimeError("Uploaded attachment hash did not verify")


def normalized(value):
    return "".join(char for char in value.casefold() if char.isalnum())


def item_key(zotero: Zotero):
    while True:
        key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(8))
        if zotero.item(key) is None:
            return key


def creators(names, kind):
    result = []
    for name in names:
        if not isinstance(name, dict) or not name.get("lastName"):
            raise ValueError("Creators must be objects with firstName and lastName")
        result.append({"firstName": name.get("firstName", ""), "lastName": name["lastName"], "creatorType": kind})
    return result


def matching_section(chapter, book, sections):
    title = normalized(chapter["title"])
    volume = normalized(book["data"]["title"])
    matches = [item for item in sections if normalized(item["data"].get("title", "")) == title
               and normalized(item["data"].get("bookTitle", "")) == volume]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous existing Zotero sections for {chapter['title']}")
    return matches[0] if matches else None


def split_chapter(reader, chapter, destination):
    if destination.exists():
        check = check_pdf(destination)
        if len(check.pages) == chapter["end_page"] - chapter["start_page"] + 1:
            if all(check.pages[i].extract_text() == reader.pages[chapter["start_page"] - 1 + i].extract_text()
                   for i in range(len(check.pages))):
                return
        raise ValueError("Existing split PDF differs; review before replacing")
    writer = PdfWriter()
    for page in range(chapter["start_page"] - 1, chapter["end_page"]):
        writer.add_page(reader.pages[page])
    # Carry reviewed printed-page labels (source_ingest label-pdf-copy) into the chapter.
    labels = (reader.page_labels[chapter["start_page"] - 1:chapter["end_page"]]
              if "/PageLabels" in reader.root_object else None)
    for index, label in enumerate(labels or []):
        writer.set_page_label(index, index, prefix=label)
    writer.add_metadata({"/Title": chapter["title"]})
    with destination.open("wb") as stream:
        writer.write(stream)
    written = PdfReader(destination)
    if len(written.pages) != chapter["end_page"] - chapter["start_page"] + 1:
        raise RuntimeError("Split page count verification failed")
    if labels is not None and written.page_labels != labels:
        raise RuntimeError("Split page label verification failed")


def book_pdf_status(client, book_key, pdf: Path, planned_key=None):
    """Whether the book item already holds this exact source PDF (the whole book is kept beside its chapters)."""
    md5 = digest(pdf, "md5")
    for child in client.children(book_key):
        data = child["data"]
        if data.get("contentType") == "application/pdf" and not data.get("deleted"):
            if data.get("md5") == md5:
                return "present", child["key"]
            if child["key"] == planned_key and data.get("md5") is None:
                return "resume", child["key"]
    return "missing", None


FULL_BOOK_TITLE = "Full book PDF (printed page labels)"


def apply(path: Path, commit=False, zotero=None):
    manifest, pdf = read_manifest(path)
    chapters = selected_chapters(manifest)
    client = zotero or Zotero()
    client.connect()
    if manifest.get("zotero_server_id") not in (None, client.server_id):
        raise ValueError("Zotero database changed since this manifest was prepared")
    manifest["zotero_server_id"] = client.server_id
    book = client.item(manifest["zotero_book_key"])
    if not book or book["data"]["itemType"] != "book":
        raise ValueError("Zotero book item is unavailable")
    sections = client.book_sections()
    existing = [matching_section(chapter, book, sections) for chapter in chapters]
    summary = {"selected": len(chapters), "existing_sections": sum(bool(x) for x in existing),
               "new_sections": sum(not x for x in existing),
               "book_pdf": {"present": "present", "resume": "will_attach", "missing": "will_attach"}[
                   book_pdf_status(client, book["key"], pdf, manifest.get("book_attachment_key"))[0]]}
    if not commit:
        return summary
    if manifest.get("approved") is not True:
        raise ValueError("Manifest must be reviewed and approved before --commit")
    if not manifest.get("editors"):
        if manifest.get("authored_book") is not True:
            raise ValueError("Book editors must be reviewed, or authored_book must be true")
        book_authors = {(c.get("firstName", ""), c.get("lastName", ""))
                        for c in book["data"].get("creators", []) if c.get("creatorType") == "author"}
        if not book_authors or any(
            {(c.get("firstName", ""), c.get("lastName", "")) for c in chapter["authors"]} != book_authors
            for chapter in chapters
        ):
            raise ValueError("Authored chapter creators must match the book authors")
    editor_creators = creators(manifest["editors"], "editor")
    for chapter in chapters:
        creators(chapter["authors"], "author")
    reader = check_pdf(pdf)
    if "/PageLabels" not in reader.root_object:
        raise ValueError("Source PDF has no printed page labels; run plan-folios and label-pdf-copy first")
    split_dir = path.parent / (path.stem + "_chapters")
    split_dir.mkdir(exist_ok=True)
    for number, chapter in enumerate(chapters, 1):
        split_chapter(reader, chapter, split_dir / f"chapter-{number:03d}.pdf")
        chapter.setdefault("item_key", item_key(client))
        chapter.setdefault("attachment_key", item_key(client))
    manifest.setdefault("book_attachment_key", item_key(client))
    planned = [chapter[k] for chapter in chapters for k in ("item_key", "attachment_key")] + [manifest["book_attachment_key"]]
    if len(set(planned)) != len(planned):
        raise ValueError("Duplicate planned item keys")
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    client.authorize()
    library_id = book["library"]["id"]
    book_uri = f"http://zotero.org/users/{library_id}/items/{book['key']}"
    for number, (chapter, match) in enumerate(zip(chapters, existing), 1):
        key = match["key"] if match else chapter["item_key"]
        section = client.item(key)
        if section is None:
            data = book["data"]
            record = {"key": key, "itemType": "bookSection", "title": chapter["title"],
                      "bookTitle": data["title"], "date": data.get("date", ""),
                      "pages": chapter["printed_pages"], "creators": creators(chapter["authors"], "author") + editor_creators,
                      "collections": data.get("collections", []), "relations": {"dc:relation": book_uri}}
            for field in ("publisher", "place", "ISBN", "language"):
                if data.get(field):
                    record[field] = data[field]
            if chapter.get("doi"):
                record["DOI"] = chapter["doi"]
            client.create([record])
            section = client.item(key)
        elif book_uri not in section["data"].get("relations", {}).get("dc:relation", []):
            raise ValueError(f"Existing chapter lacks link to this book: {chapter['title']}")
        pdf_children = [item for item in client.children(key) if item["data"].get("contentType") == "application/pdf"]
        split = split_dir / f"chapter-{number:03d}.pdf"
        if len(pdf_children) > 1:
            raise ValueError(f"Multiple existing PDFs for {chapter['title']}")
        if pdf_children:
            attachment = pdf_children[0]
            if attachment["data"].get("md5") is None and attachment["key"] == chapter["attachment_key"]:
                client.upload(attachment["key"], split)
            elif attachment["data"].get("md5") != digest(split, "md5"):
                raise ValueError(f"Existing PDF differs for {chapter['title']}")
        else:
            attachment_key = chapter["attachment_key"]
            attachment = client.item(attachment_key)
            if attachment is None:
                client.create([{"key": attachment_key, "itemType": "attachment", "title": "Chapter PDF",
                               "parentItem": key, "linkMode": "imported_file", "contentType": "application/pdf",
                               "filename": split.name}])
            elif attachment["data"].get("parentItem") != key:
                raise ValueError("Planned attachment key belongs to another item")
            client.upload(attachment_key, split)
        chapter["resolved_item_key"] = key
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    targets = [f"http://zotero.org/users/{library_id}/items/{c['resolved_item_key']}" for c in chapters]
    book = client.item(book["key"])
    relations = book["data"].get("relations", {})
    current = relations.get("dc:relation", [])
    if isinstance(current, str):
        current = [current]
    merged = list(dict.fromkeys(current + targets))
    if merged != current:
        client.patch(book["key"], book["version"], {"relations": {**relations, "dc:relation": merged}})
    status, _ = book_pdf_status(client, book["key"], pdf, manifest["book_attachment_key"])
    if status != "present":
        key = manifest["book_attachment_key"]
        attachment = client.item(key)
        if attachment is None:
            client.create([{"key": key, "itemType": "attachment", "title": FULL_BOOK_TITLE,
                           "parentItem": book["key"], "linkMode": "imported_file",
                           "contentType": "application/pdf", "filename": pdf.name}])
        elif attachment["data"].get("parentItem") != book["key"]:
            raise ValueError("Planned book attachment key belongs to another item")
        client.upload(key, pdf)
        summary["book_pdf"] = "attached"
    if book_pdf_status(client, book["key"], pdf)[0] != "present":
        raise RuntimeError("Full book PDF readback verification failed")
    for chapter in chapters:
        item = client.item(chapter["resolved_item_key"])
        if item["data"]["itemType"] != "bookSection" or len(client.children(item["key"])) < 1:
            raise RuntimeError("Zotero readback verification failed")
    return {**summary, "verified": len(chapters)}


def main():
    parser = argparse.ArgumentParser(description="Review-gated local PDF chapter to Zotero pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="Create a draft manifest from PDF bookmarks")
    plan.add_argument("--pdf", type=Path, required=True)
    plan.add_argument("--book-key", required=True)
    plan.add_argument("--out", type=Path, required=True)
    run = sub.add_parser("apply", help="Preview or apply a reviewed manifest")
    run.add_argument("manifest", type=Path)
    run.add_argument("--commit", action="store_true", help="Write reviewed chapters to Zotero")
    args = parser.parse_args()
    if args.command == "plan":
        if args.out.exists():
            parser.error("Manifest already exists; refusing to overwrite review")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        manifest = make_manifest(args.pdf, args.book_key)
        args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Draft manifest written: {len(manifest['chapters'])} bookmark candidates; review before applying")
    else:
        print(json.dumps(apply(args.manifest, args.commit), indent=2))
