# Book chapter discovery pilot — 2026-11-26

Status: read-only, owner-authorized source experiment. This is evidence for a proposed ingestion design, not approval to connect production Zotero to the synthetic Paideia pilot or to create Zotero items in bulk. No source text, images, PDF bytes, credentials, or machine-local paths are stored in this record.

## Question and method

Can Paideia identify book chapters, extract selected chapters with usable layout provenance, and avoid duplicate ingestion when Zotero has both a whole-book PDF and separate chapter PDFs?

- Inspected two owner-identified books and their existing Zotero metadata/attachments through local read-only API requests. No Zotero write request was made.
- Used PDF bookmarks and page labels to identify chapter boundaries; checked chapter counts and selected boundaries with `pypdf`.
- Ran installed Docling 2.82.0 locally with `do_ocr=False`, table structure enabled, image generation disabled, and remote services disabled. Offline model flags were set. Conversions were held in memory; extracted source content was not saved.
- Used `pdfplumber` as a second programmatic table check. No visual review of source pages was performed. Reported tables and pictures are candidate detections until layout review.
- Checked current primary documentation for [Docling page-range conversion](https://docling-project.github.io/docling/reference/document_converter/), its [document structure](https://docling-project.github.io/docling/concepts/docling_document/), [heading levels](https://docling-project.github.io/docling/usage/heading_levels/), and [table](https://docling-project.github.io/docling/_generated/examples/export_tables/) and [figure](https://docling-project.github.io/docling/_generated/examples/export_figures/) export. Checked Zotero's [Book Section guidance](https://www.zotero.org/support/kb/edited_volumes_and_book_chapters) and [Related Items guidance](https://www.zotero.org/support/related).

## Observations

| Source and selection | Original pages | Printed labels | Docling result | Layout caveat |
| --- | ---: | --- | --- | --- |
| *Funds of Knowledge*, chapter 4 | 84–101 of 320 | 71–88 | Success; 18 pages, 153 text items, 1 table (40 cells), 1 picture | Table on original PDF page 86; Docling did not link a caption. `pdfplumber` found no ruled table on sampled pages. Picture on chapter-opening page 84 may be decorative. |
| *Funds of Knowledge*, chapter 10 | 180–195 of 320 | 167–182 | Success; 16 pages, 117 text items, 1 picture | Picture on original PDF page 190; no Docling caption link. Figure status and caption require visual verification. |
| *Language, Culture, and Education*, separate chapter 8 PDF | 20-page chapter PDF; corresponds to original book pages 163–182 of 334 | 139–158 in full book | Success; 20 pages, 230 text items, 4 candidate tables | No Docling caption links. `pdfplumber` found no ruled tables on sampled candidate pages; these detections need visual verification. |

The *Funds of Knowledge* PDF contains 16 chapter bookmarks. The Cambridge volume has 14 numbered chapters and front/back matter in its PDF outline. Its Zotero library already contains a whole-book item plus separate Book Section items and PDFs. The inspected chapter items use Zotero `dc:relation` links to the book, but their `pages` and chapter DOI fields were empty. One relation target in the book record did not resolve in the current local library. The publisher identifies chapter 8 as pages 139–158 with DOI [10.1017/9781139976725.009](https://doi.org/10.1017/9781139976725.009).

For that Cambridge chapter, normalized extracted text on all 20 separate-PDF pages exactly matched the corresponding 20 pages of the whole-book PDF in order. This establishes content overlap for this pair; it does not prove byte identity or generalize to every book. The chapter PDF starts its own page numbering at 1, while the full PDF has original page indices 163–182 and printed labels 139–158. Both locators must be retained.

The conversion times measured inside three separate local processes were 6.2, 3.6, and 5.4 seconds respectively. They are smoke measurements, not controlled performance results. No OCR, full-book Docling conversion, caption accuracy audit, image extraction, table-cell accuracy audit, or database import was performed.

## Proposed chapter model

1. Keep the Zotero Book item and original attachment as the bibliographic and byte-level source. Record the Zotero library/item key, attachment key, content hash, page count, and extraction version in Paideia's private metadata.
2. Create a reviewable chapter manifest from PDF bookmarks, table of contents, publisher metadata, and page labels. Include front matter, references, and index as separately typed sections. Do not assume every heading is a chapter or that PDF page index equals printed page number.
3. Treat a chapter as a logical source unit linked to the book. Store its original page range, printed page labels, chapter authors/editors, title, DOI if independently verified, and extraction status. Sections, passages, tables, and figures link to chapter and source-page provenance. Keep table cells and figure/caption records separate from search chunks.
4. Reuse an existing Zotero Book Section when metadata and source identity match. If none exists, prepare a Book Section preview for owner review, with chapter-specific creators, book title, editors, publisher, year, page range, DOI, and a Related Items link to the book. Creating the Zotero item or attaching a chapter PDF is a later explicit write action. The chapter reference does not require duplicating PDF bytes.
5. Detect overlap between a separate chapter PDF and a whole-book range before indexing. Preserve both citation identities and page coordinate systems, but do not duplicate the underlying passage in Paideia. Re-extraction must create a new version or mark downstream claims/cards stale rather than silently moving anchors.

## Next gates

- Review rendered source pages for the five candidate tables and two candidate pictures, verify caption and cell association, and document failures. This requires a source-safe visual workflow; no source page was uploaded during this pilot.
- Test chapter-manifest accuracy on books without bookmarks and on scanned chapters, using authorized local copies or synthetic fixtures.
- Draft and review the real-source data policy and a small Zotero writeback contract before any production chapter creation. The existing synthetic-only pilot decision D-013 remains unchanged.
- Implement an idempotent dry-run preview against fixtures first: same book processed twice should yield the same proposed Book Sections and no duplicate relation, PDF, or passage.

## Subsequent owner-authorized Zotero action (same date)

After the read-only pilot, the owner explicitly asked for missing *Funds of Knowledge* chapters to be created in Zotero, with each chapter PDF nested under its own reference. A fresh local API scan found no matching Book Section items among the 191 then visible; the book's `relations` field was empty. This changed the library-level work authorization for this bounded action. It did not change D-013 or authorize real-source import into Paideia's product database.

The 16 PDF bookmark chapters were split into local private files, excluding trailing blank leaves and separate Part introductions. All 262 resulting pages were independently text-compared with their corresponding whole-book pages. Each Book Section was created in the book's existing collection with chapter authors, book editors, book title, publisher, ISBN, the book item's 2009 date, and printed content-page range. Each item has its matching PDF child. Chapter-to-book and reciprocal book-to-chapter `dc:relation` links were added. The original book and whole-book PDF remain in place.

Readback through Zotero's local API verified 16 Book Sections, one matching title per chapter, 16 attachments with the expected parent keys and MD5 hashes, and 16 reciprocal relations from the book. No source bytes, source text, credentials, or machine-local source paths were added to this repository. The private split PDFs and manifest remain ignored by Git.

Metadata review points: the existing Zotero book says 2009, while the source PDF and publisher identify a 2005 copyright/edition. Chapter records use 2009 to match the existing book item; bibliographic reconciliation remains open. The publisher gives chapter 8's author as Marla Hensley, while the PDF's extracted heading reads Maria Hensley; the new record uses the publisher form. Chapter 9's title follows the PDF heading, which differs slightly from the publisher table of contents. These discrepancies should be resolved against a reviewed print title page before using automated citations at scale.
