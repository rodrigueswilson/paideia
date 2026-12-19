# Local Docling source ingestion pilot

Status: bounded owner-authorized local-only real-source pilot under D-017. This is separate from the D-014 synthetic study loop. The owner's source PDFs remain in Zotero; an ignored local SQLite database stores derived extraction records. No source content is sent to an external service, and no automatic backup occurs.

## Workflow

1. Select Zotero item keys from the private source candidate list. Run `python -m source_ingest prepare --keys <keys...> --out data/<private-manifest>.json --search-online`. This reads the Zotero local API and creates a private manifest with item/attachment keys, bibliographic fields, PDF byte hashes, local source paths and alternative-format leads. `--search-online` sends public DOI identifiers to Crossref for metadata-only full-text links; it never downloads or uploads source text. The tool also catalogs local non-PDF attachments. Non-PDF leads are candidates for later provenance/rights review, not automatically ingested.
2. Review the manifest, its PDF count and citation metadata. For a split book chapter, optional `original_book_item_key`, `original_pdf_start` and `printed_page_start` can preserve verified whole-book coordinates. Set `ocr_mode` to `tesseract_full_page` only for scanned sources after checking the local Tesseract installation. Set `approved_local_only` to `true` only within the owner's D-017 scope.
3. Give every PDF a reviewed printed folio plan (D-066): `python -m source_ingest plan-folios <pdf> --out data/.../folios.json` accepts margin-confirmed folios and leaves the rest `pending` with a `suggested_label`; review each pending page against the page (set `verified` with its printed folio, or `unprinted`). Ingest refuses a source without one. A PDF already relabelled by `label-pdf-copy`, `attach_pdf --folio-plan` or `paper_import` has its own plan beside it (`<name>.folios.json`). `--without-folios` skips this, and only on purpose.
4. Run `python -m source_ingest ingest data/<private-manifest>.json --db data/<private-db>.sqlite --folio-plan <plan>...` for a read-only preflight. Then add `--commit` to extract and store. Re-running the same manifest reuses the extraction ID, which is derived from document SHA-256, Docling version and settings. Changed source bytes fail preflight. Each source is committed transactionally; an interrupted batch can be resumed.

The database has separate `sources`, `documents`, `source_documents`, `extractions`, `elements` and `table_cells` tables. Zotero retains bibliographic authority and original PDF bytes. `elements` distinguishes text, table and figure records with local PDF page and bounding-box provenance. `source_documents` records the attachment key and any verified whole-book/printed-page start coordinates. Table cells retain row/column bounds and cell text. Figure records contain metadata and caption references, not image bytes. Extracted items remain unvalidated candidates; the pipeline creates no claims, study posts or Anki cards.

The local database, manifest, source paths and extracted text are ignored by Git. There is no automatic backup or external sync. Records remain until the owner explicitly requests deletion; deleting the ignored database removes this pilot's derived records, while originals remain in Zotero. A future export, backup or multi-device sync requires a new policy decision.

## Quality and format limits

- Docling's OCR-free path uses existing text layers; scanned PDFs need explicit local OCR and a stronger review gate. Source metadata discrepancies remain marked `needs_review`.
- A `table` or `figure` detection is a layout hypothesis. Review rendered source pages and compare cell structure/captions before quoting, graphing or generating learning objects.
- Whole-book coordinates are added only when verified. Otherwise the local PDF page and Zotero item/attachment are the reliable locator; printed-page fields may be empty.
- Local EPUB/HTML/XML attachments and Crossref non-PDF links are discovery results. This first run uses verified local PDFs only. An alternative format should be matched by DOI/title, edition and content overlap before replacing a PDF extraction.

## First bounded run, 2026-11-26

Eleven owner-selected Zotero records were ingested into an ignored local SQLite database. Five were already separate chapters of the *Funds of Knowledge* volume and carry verified whole-book starting-page mappings; the other six were separate chapter/article PDFs. One scanned chapter required local Tesseract OCR. A metadata-only Crossref lookup found one XML full-text lead; it was not downloaded or ingested. No local non-PDF attachments were found in this group.

Readback found 11 sources, 11 document hashes and 11 Docling extraction versions; 2,220 text elements, 11 candidate tables, 42 candidate figures and 363 table cells. All 2,273 elements are marked `unreviewed`. SQLite integrity was OK, foreign-key check found no issues, and a repeat run reported all 11 as already extracted with unchanged counts. One article's final PDF page had no extracted element; it appears to be a blank leaf, but this has not received visual confirmation. A private result table with source-by-source counts remains in ignored `data/`, alongside the database and manifest.

These figures establish storage and idempotency, not extraction accuracy. In particular, OCR text, table cell geometry and figure/caption associations need review against rendered pages before any passage is promoted to a verified quotation, claim, graph edge, study post or Anki card.
