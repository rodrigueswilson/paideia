# Reviewed Zotero paper import pilot

Status: bounded owner authorization under D-020. The owner permits agents to add reviewed, owner-selected papers to Zotero as their work expands. Each write must pass bibliographic identity, duplicate, PDF hash and attachment checks; this is not a bulk-import instruction.

## Reusable path

`source_ingest.paper_import` plans one journal article from a local PDF and reviewed citation metadata. The ignored JSON manifest records the source hash, Zotero instance and planned keys. The `apply` command first performs a read-only preflight; `--commit` requires `approved: true`, rechecks the source and duplicates, creates the item and imported-file child through Zotero's loopback API, uploads only to a local Zotero endpoint, then reads back the DOI and attachment MD5. Reapplying a completed manifest is idempotent. A changed PDF or conflicting record stops the write. The manifest and source paths remain in ignored `data/`.

After Zotero readback, `source_ingest prepare` and `source_ingest ingest --commit` use the separate D-017 local-only policy. The graph projection is rebuilt when its source fingerprint changes. Extracted elements and graph mentions remain unreviewed candidates; they are not verified quotations or claims.

## First reviewed article, 2026-11-26

The owner supplied Esteban-Guitart and Moll (2014), “Funds of Identity: A new concept based on the Funds of Knowledge approach,” *Culture & Psychology* 20(1), 31–48, DOI `10.1177/1354067X13515934`. The 18-page PDF identity matched the title, DOI and publisher metadata. Zotero duplicate searches found no matching journal-article item. After local authorization, item `9H8PV6QS` and child PDF `B8IA8VVW` were created; DOI and PDF MD5 readback passed. The PDF SHA-256 recorded privately begins `e98310e99b81`.

Docling 2.82.0 stored 171 text elements and 7 candidate figures, with no detected tables. The source database now has 12 sources, 12 document hashes, 12 extractions, 2,451 elements and 363 table cells. Its SQLite integrity check was OK and foreign-key check empty. Repeat ingestion returned `already_extracted` without count changes. A new candidate-only graph projection examined 2,391 text elements and produced 455 passage nodes and 500 mention edges; its repeat run returned the same counts. The graph's integrity and foreign-key checks passed. Existing external-entity candidates remain in the prior graph database and were not promoted or copied into the new projection.

The rendered PDF was spot-checked on pages 1, 9 and 10. The seven figure detections and all extracted passages still need page-level validation before quotation, claim support, a feed post or an Anki card. Synthetic importer coverage checks approval, readback, idempotency and changed-byte rejection. The full local test suite passed (19 tests); these checks do not measure extraction accuracy.
