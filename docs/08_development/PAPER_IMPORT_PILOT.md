# Reviewed Zotero paper import pilot

Status: bounded owner authorization under D-020. The owner permits agents to add reviewed, owner-selected papers to Zotero as their work expands. Each write must pass bibliographic identity, duplicate, PDF hash and attachment checks; this is not a bulk-import instruction.

## Reusable path

`source_ingest.paper_import` plans one journal article from a local PDF and reviewed citation metadata. The ignored JSON manifest records the source hash, Zotero instance and planned keys. The `apply` command first performs a read-only preflight; `--commit` requires `approved: true`, rechecks the source and duplicates, creates the item and imported-file child through Zotero's loopback API, uploads only to a local Zotero endpoint, then reads back the DOI and attachment MD5. Reapplying a completed manifest is idempotent. A changed PDF or conflicting record stops the write. The manifest and source paths remain in ignored `data/`.

Printed page labels (D-066): `plan` also writes `<manifest>.folios.json`, the PDF's folio plan with every margin-confirmed page accepted and the rest `pending`. Review the pending pages (`verified` with the printed folio, or `unprinted`). `apply --commit` refuses a plan with a pending page and uploads a copy whose page labels are the printed page numbers, made in `labelled/` beside the manifest under the original file name. A PDF that already carries exactly those labels is uploaded as it is. `plan --without-folios` skips the step on purpose.

After Zotero readback, `source_ingest prepare` and `source_ingest ingest --commit` use the separate D-017 local-only policy. The graph projection is rebuilt when its source fingerprint changes. Extracted elements and graph mentions remain unreviewed candidates; they are not verified quotations or claims.

## First reviewed article, 2026-11-26

The owner supplied Esteban-Guitart and Moll (2014), “Funds of Identity: A new concept based on the Funds of Knowledge approach,” *Culture & Psychology* 20(1), 31–48, DOI `10.1177/1354067X13515934`. The 18-page PDF identity matched the title, DOI and publisher metadata. Zotero duplicate searches found no matching journal-article item. After local authorization, item `9H8PV6QS` and child PDF `B8IA8VVW` were created; DOI and PDF MD5 readback passed. The PDF SHA-256 recorded privately begins `e98310e99b81`.

Docling 2.82.0 stored 171 text elements and 7 candidate figures, with no detected tables. The source database now has 12 sources, 12 document hashes, 12 extractions, 2,451 elements and 363 table cells. Its SQLite integrity check was OK and foreign-key check empty. Repeat ingestion returned `already_extracted` without count changes. A new candidate-only graph projection examined 2,391 text elements and produced 455 passage nodes and 500 mention edges; its repeat run returned the same counts. The graph's integrity and foreign-key checks passed. Existing external-entity candidates remain in the prior graph database and were not promoted or copied into the new projection.

The rendered PDF was spot-checked on pages 1, 9 and 10. The seven figure detections and all extracted passages still need page-level validation before quotation, claim support, a feed post or an Anki card. Synthetic importer coverage checks approval, readback, idempotency and changed-byte rejection. The full local test suite passed (19 tests); these checks do not measure extraction accuracy.

## Metadata-only references through the Web API (D-037)

For references without a PDF, use `source_ingest.reference_import`. It uses the Zotero Web API with `ZOTERO_WEB_API_KEY`, read at runtime from the ignored `.env`, so Zotero shows no local dialog.

```powershell
python -m source_ingest.reference_import --env-file <ignored-env> plan --records data/zotero_refs/records.json --out data/zotero_refs/manifest.json
# review the manifest, set "approved": true
python -m source_ingest.reference_import --env-file <ignored-env> apply data/zotero_refs/manifest.json --commit
```

Records are Zotero JSON (`journalArticle`, `book`, `bookSection`, `report` or `case`) with a verified DOI or ISBN. For a book or chapter, put the DOI in `extra` as `DOI: ...`. A book or chapter with neither may use a verified OCLC number in `extra` as `OCLC: <digits>` (D-038); a shared OCLC number marks a duplicate only between two books, since a chapter's number names its volume. A court case (`case`) is identified by its reporter citation and needs `caseName`, `dateDecided` and `court`; a `report` with no other identifier may use its official https URL on a government domain, with `institution` set (D-039). A record is a duplicate if it shares a DOI or ISBN, or if it has the same normalized title and item type, unless the two editions differ. Apply skips duplicates, writes once with the planned keys, reads each item back, and records `resolved_key` in the manifest. Reapplying is idempotent. PDFs still go through `paper_import` and the local API.

To add a PDF to an item that already exists (for example, one written by `reference_import`), use `python -m source_ingest.attach_pdf <item-key> <pdf> --title "<version or source>"`, then repeat with `--commit`. It uses only the local API, reports a dry run first, skips a PDF that is already attached, and reads back the MD5. It needs `--folio-plan <reviewed plan>` and then uploads the labelled copy (in `labelled/` beside the plan); `--without-folios` uploads the PDF unreviewed. To replace an unlabelled PDF already in Zotero, attach the labelled copy, check the old one has no annotations of the owner's, and move it to the Zotero trash. Trashed PDFs are not counted as attached.
