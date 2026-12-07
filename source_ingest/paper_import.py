"""Review-gated local PDF article import into Zotero.

The article and its PDF are created only through Zotero's loopback API. The
manifest is private and source-hashed; no PDF bytes are sent to a web API.
"""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from book_chapters.pipeline import (ZOTERO_APP_NAME, Zotero, check_pdf, creators, digest,
                                    item_key, normalized)


def validate_metadata(metadata):
    required = ("title", "publicationTitle", "date", "DOI", "pages", "creators")
    if any(not metadata.get(key) for key in required):
        raise ValueError("Journal title, article title, date, DOI, pages and authors are required")
    creators(metadata["creators"], "author")
    return {"itemType": "journalArticle", "title": metadata["title"],
            "publicationTitle": metadata["publicationTitle"],
            "date": metadata["date"], "DOI": metadata["DOI"],
            "pages": metadata["pages"], "volume": metadata.get("volume", ""),
            "issue": metadata.get("issue", ""),
            "url": metadata.get("url", ""), "language": metadata.get("language", ""),
            "creators": creators(metadata["creators"], "author")}


def _same_doi(left, right):
    return left.strip().lower().removeprefix("https://doi.org/") == \
           right.strip().lower().removeprefix("https://doi.org/")


def _record_hash(record):
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def find_existing(zotero, record):
    """Find exact bibliographic matches; a conflicting same-title DOI blocks writes."""
    found = {}
    for q, mode in ((record["title"], "titleCreatorYear"), (record["DOI"], "everything")):
        params = urlencode({"q": q, "qmode": mode, "limit": 100, "format": "json"})
        rows = zotero.request("/users/0/items?" + params)[1]
        if len(rows) == 100:
            raise ValueError("Zotero search limit reached; review duplicates manually")
        for item in rows:
            data = item.get("data", {})
            if data.get("itemType") != "journalArticle":
                continue
            doi_match = data.get("DOI") and _same_doi(data["DOI"], record["DOI"])
            title_match = normalized(data.get("title", "")) == normalized(record["title"])
            if title_match and data.get("DOI") and not doi_match:
                raise ValueError("Same title has a conflicting DOI in Zotero")
            if doi_match or (title_match and not data.get("DOI")):
                found[item["key"]] = item
    if len(found) > 1:
        raise ValueError("Multiple existing Zotero records match this article")
    return next(iter(found.values()), None)


def plan(pdf, metadata, zotero=None):
    pdf = Path(pdf).resolve()
    reader = check_pdf(pdf)
    record = validate_metadata(metadata)
    client = zotero or Zotero()
    client.connect()
    existing = find_existing(client, record)
    planned_item_key = existing["key"] if existing else item_key(client)
    planned_attachment_key = item_key(client)
    while planned_attachment_key == planned_item_key:
        planned_attachment_key = item_key(client)
    return {"schema_version": 1, "approved": False,
            "zotero_server_id": client.server_id,
            "source_pdf": str(pdf), "source_sha256": digest(pdf),
            "source_bytes": pdf.stat().st_size, "source_pages": len(reader.pages),
            "record": record, "record_sha256": _record_hash(record),
            "existing_item_key": existing["key"] if existing else None,
            "planned_item_key": planned_item_key,
            "planned_attachment_key": planned_attachment_key}


def _read_manifest(path):
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported paper import manifest")
    pdf = Path(manifest["source_pdf"])
    reader = check_pdf(pdf)
    if (digest(pdf) != manifest["source_sha256"] or
            pdf.stat().st_size != manifest["source_bytes"] or
            len(reader.pages) != manifest["source_pages"]):
        raise ValueError("Paper PDF changed since planning")
    validate_metadata(manifest["record"])
    if _record_hash(manifest["record"]) != manifest.get("record_sha256"):
        raise ValueError("Paper citation changed since planning")
    return manifest, pdf


def apply(manifest_path, commit=False, zotero=None):
    manifest_path = Path(manifest_path)
    manifest, pdf = _read_manifest(manifest_path)
    client = zotero or Zotero()
    client.connect()
    if client.server_id != manifest["zotero_server_id"]:
        raise ValueError("Zotero instance changed since planning")
    existing = find_existing(client, manifest["record"])
    if existing and existing["key"] != manifest["planned_item_key"]:
        raise ValueError("A different Zotero record now matches; review before applying")
    item_key_value = existing["key"] if existing else manifest["planned_item_key"]
    children = client.children(item_key_value) if existing else []
    pdf_children = [x for x in children if x["data"].get("contentType") == "application/pdf"]
    if len(pdf_children) > 1:
        raise ValueError("Multiple PDFs under the matching Zotero item")
    expected_md5 = digest(pdf, "md5")
    if pdf_children and pdf_children[0]["data"].get("md5") not in (None, expected_md5):
        raise ValueError("Existing Zotero PDF differs from the supplied file")
    summary = {"existing_item": bool(existing), "existing_pdf": bool(pdf_children),
               "pdf_pages": len(check_pdf(pdf).pages)}
    if not commit:
        return summary
    if manifest.get("approved") is not True:
        raise ValueError("Manifest must be reviewed and approved before commit")
    if not existing or not pdf_children or pdf_children[0]["data"].get("md5") != expected_md5:
        client.authorize(ZOTERO_APP_NAME)
    if not existing:
        client.create([{"key": item_key_value, **manifest["record"]}])
    if pdf_children:
        attachment_key = pdf_children[0]["key"]
    else:
        attachment_key = manifest["planned_attachment_key"]
        attachment = client.item(attachment_key)
        if attachment is None:
            client.create([{"key": attachment_key, "itemType": "attachment",
                           "title": "Article PDF", "parentItem": item_key_value,
                           "linkMode": "imported_file", "contentType": "application/pdf",
                           "filename": pdf.name}])
        elif attachment["data"].get("parentItem") != item_key_value:
            raise ValueError("Planned attachment key belongs to another item")
    client.upload(attachment_key, pdf)
    item = client.item(item_key_value)
    attachment = client.item(attachment_key)
    if (not item or item["data"].get("itemType") != "journalArticle" or
            not _same_doi(item["data"].get("DOI", ""), manifest["record"]["DOI"]) or
            not attachment or attachment["data"].get("parentItem") != item_key_value or
            attachment["data"].get("md5") != expected_md5):
        raise RuntimeError("Zotero article/attachment readback failed")
    manifest["resolved_item_key"] = item_key_value
    manifest["resolved_attachment_key"] = attachment_key
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**summary, "item_key": item_key_value, "attachment_key": attachment_key,
            "verified": True}


def main():
    parser = argparse.ArgumentParser(description="Plan or apply one reviewed local PDF article")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("plan")
    prep.add_argument("--pdf", type=Path, required=True)
    prep.add_argument("--metadata", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    run = sub.add_parser("apply")
    run.add_argument("manifest", type=Path)
    run.add_argument("--commit", action="store_true")
    args = parser.parse_args()
    if args.command == "plan":
        if args.out.exists():
            parser.error("Manifest already exists")
        metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
        manifest = plan(args.pdf, metadata)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"existing_item": bool(manifest["existing_item_key"]),
                          "pdf_pages": manifest["source_pages"]}))
    else:
        print(json.dumps(apply(args.manifest, commit=args.commit)))


if __name__ == "__main__":
    main()
