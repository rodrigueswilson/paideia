"""Attach a reviewed local PDF to an existing Zotero item through the loopback API.

For references already in Zotero (for example, metadata written through the Web
API under D-037). The PDF goes only to the local Zotero endpoint (D-020); the
Web API never receives file bytes. Without --commit this is a dry run. An
identical PDF already attached is reported, not duplicated.
"""

import argparse
import json
from pathlib import Path

from book_chapters.pipeline import ZOTERO_APP_NAME, Zotero, check_pdf, digest, item_key

SKIP_TYPES = ("attachment", "note", "annotation")


def attach(parent_key, pdf, title, commit=False, zotero=None):
    pdf = Path(pdf).resolve()
    reader = check_pdf(pdf)
    if not title.strip():
        raise ValueError("An attachment title is required")
    client = zotero or Zotero()
    client.connect()
    parent = client.item(parent_key)
    if not parent:
        raise ValueError(f"Zotero item not found: {parent_key}")
    if parent["data"].get("itemType") in SKIP_TYPES:
        raise ValueError("Attach to a regular item, not an attachment, note or annotation")
    md5 = digest(pdf, "md5")
    pdfs = [c for c in client.children(parent_key) if c["data"].get("contentType") == "application/pdf"]
    summary = {"parent_key": parent_key, "parent_title": parent["data"].get("title"),
               "parent_type": parent["data"].get("itemType"), "existing_pdfs": len(pdfs),
               "pdf_pages": len(reader.pages), "pdf_bytes": pdf.stat().st_size,
               "pdf_sha256": digest(pdf)}
    same = [c["key"] for c in pdfs if c["data"].get("md5") == md5]
    if same:
        return {**summary, "status": "already_attached", "attachment_key": same[0]}
    if not commit:
        return {**summary, "status": "will_attach"}
    client.authorize(ZOTERO_APP_NAME)
    key = item_key(client)
    client.create([{"key": key, "itemType": "attachment", "title": title, "parentItem": parent_key,
                    "linkMode": "imported_file", "contentType": "application/pdf",
                    "filename": pdf.name}])
    client.upload(key, pdf)
    attachment = client.item(key)
    if (not attachment or attachment["data"].get("parentItem") != parent_key or
            attachment["data"].get("md5") != md5):
        raise RuntimeError("Zotero attachment readback failed")
    return {**summary, "status": "attached_verified", "attachment_key": key}


def main():
    parser = argparse.ArgumentParser(description="Attach a reviewed local PDF to an existing Zotero item")
    parser.add_argument("parent_key")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--title", required=True, help="Attachment title, e.g. the version or source")
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args()
    print(json.dumps(attach(args.parent_key, args.pdf, args.title, commit=args.commit), indent=1))


if __name__ == "__main__":
    main()
