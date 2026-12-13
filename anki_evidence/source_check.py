"""Compare selected Zotero PDFs with completed local Docling extractions."""

import argparse
from contextlib import closing
import json
from pathlib import Path
from urllib.error import URLError

from source_ingest.pipeline import prepare

from .workbench import read_only


def attachment_status(db, source):
    identity = (source["zotero_library_id"], source["zotero_item_key"])
    digest = source["source_sha256"]
    rows = db.execute("""
        SELECT sd.document_id, sd.zotero_attachment_key,
               EXISTS(SELECT 1 FROM extractions x
                      WHERE x.document_id=sd.document_id AND x.status='complete')
        FROM source_documents sd JOIN sources s ON s.source_id=sd.source_id
        WHERE s.zotero_library_id=? AND s.zotero_item_key=?
    """, identity).fetchall()
    attachment = source["zotero_attachment_key"]
    if (digest, attachment, 1) in rows:
        return "indexed"
    if any(row[0] == digest and row[2] for row in rows):
        return "attachment_mapping_changed"
    if any(row[0] == digest for row in rows):
        return "extraction_incomplete"
    if rows:
        return "version_changed"
    if db.execute(
        "SELECT 1 FROM extractions WHERE document_id=? AND status='complete'", (digest,)
    ).fetchone():
        return "indexed_under_other_record"
    return "needs_extraction"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_db", type=Path)
    parser.add_argument("item_keys", nargs="+")
    parser.add_argument("--manifest", type=Path, help="Write a private, unapproved preflight manifest")
    args = parser.parse_args()
    try:
        manifest = prepare(args.item_keys)
    except URLError as exc:
        parser.exit(1, f"Zotero local API unavailable. Open Zotero and check its local API setting. {exc.reason}\n")
    with closing(read_only(args.source_db)) as db:
        result = [
            {"item_key": source["zotero_item_key"], "status": attachment_status(db, source)}
            for source in manifest["sources"]
        ]
    if args.manifest:
        with args.manifest.open("x", encoding="utf-8") as out:
            json.dump(manifest, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
