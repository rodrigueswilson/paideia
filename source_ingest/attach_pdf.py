"""Attach a reviewed local PDF to an existing Zotero item through the loopback API.

For references already in Zotero (for example, metadata written through the Web
API under D-037). The PDF goes only to the local Zotero endpoint (D-020); the
Web API never receives file bytes. Without --commit this is a dry run. An
identical PDF already attached is reported, not duplicated.

Encrypted PDFs are refused unless the owner approves attaching that file as it
is (--owner-approved-encrypted). The file is then uploaded unchanged: it is not
decrypted, relabelled or rewritten, and the MD5 readback still applies.
"""

import argparse
import json
from pathlib import Path

from pypdf import PdfReader

from book_chapters.pipeline import ZOTERO_APP_NAME, Zotero, check_pdf, digest, item_key

SKIP_TYPES = ("attachment", "note", "annotation")


def encrypted_page_count(pdf):
    """Page count of an encrypted PDF with an empty user password, or None if it cannot be read."""
    try:
        reader = PdfReader(pdf, strict=True)
        return len(reader.pages) if reader.decrypt("") else None
    except Exception:  # pypdf needs an extra package for AES; the count is informational only
        return None


def attach(parent_key, pdf, title, commit=False, zotero=None, owner_approved_encrypted=False):
    pdf = Path(pdf).resolve()
    try:
        pages, encrypted = len(check_pdf(pdf).pages), False
    except ValueError as error:
        if not (owner_approved_encrypted and str(error).startswith("Encrypted PDFs")):
            raise
        pages, encrypted = encrypted_page_count(pdf), True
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
    summary = {"parent_key": parent_key, "parent_title": parent["data"].get("title") or parent["data"].get("caseName"),
               "parent_type": parent["data"].get("itemType"), "existing_pdfs": len(pdfs),
               "pdf_pages": pages, "encrypted": encrypted, "pdf_bytes": pdf.stat().st_size,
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
    parser.add_argument("--owner-approved-encrypted", action="store_true",
                        help="Upload an encrypted PDF unchanged; only with the owner's approval for this file")
    args = parser.parse_args()
    print(json.dumps(attach(args.parent_key, args.pdf, args.title, commit=args.commit,
                            owner_approved_encrypted=args.owner_approved_encrypted), indent=1))


if __name__ == "__main__":
    main()
