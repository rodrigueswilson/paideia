# Review-gated book chapter pipeline

Status: bounded owner-authorized tool development, 2026-11-26. This is a local Zotero citation/splitting workflow, not Paideia database ingestion or a general document parser.

## Use

Install the pinned pilot dependency with `python -m pip install -r requirements.txt`. Keep the manifest and split PDFs under ignored `data/`, never in the public repository.

```powershell
python -m book_chapters plan --pdf "<local-book.pdf>" --book-key "<Zotero book key>" --out data/book-chapters/<book>/manifest.json
```

The draft manifest records the source SHA-256, page count, bookmark candidates, proposed page bounds, printed page labels and a tentative `include` flag. It is **not** approved. Edit it to select the actual chapters and correct titles, inclusive PDF page bounds, printed page ranges, chapter authors, book editors and verified DOI values. Creators use objects such as `{"firstName":"Ada","lastName":"Scholar"}`. `authors` and top-level `editors` must be completed. Books without useful bookmarks produce few or no candidates; add chapter objects manually using the same fields. Review front matter, part introductions, references and blank leaves separately. Set `approved` to `true` only after that review.

```powershell
python -m book_chapters apply data/book-chapters/<book>/manifest.json
python -m book_chapters apply data/book-chapters/<book>/manifest.json --commit
```

The first command is read-only and reports proposed new/reused Book Sections. The second splits selected chapters locally, asks Zotero for local API write authorization, creates missing Book Section references with nested PDF attachments, links chapters and book reciprocally, and reads them back. Re-running the same manifest reuses matching Zotero sections and attachments. If an existing same-title section is ambiguous, linked to a different book, or contains a different PDF, the tool stops for manual review. It never silently replaces an attachment or deletes a Zotero item. Book title, year, publisher, place, ISBN, language and collection come from the existing Zotero book item. The manifest must be stored privately because it contains the local PDF path and, after application, Zotero item keys.

The tool does not infer chapter authors or edit the parent book's bibliographic fields. A reviewer must reconcile edition/year and author-name discrepancies. It uses `pypdf` bookmarks, not Docling, for planning and splitting. Docling chapter extraction follows the separate D-017 local-only intake gate. Tables and figures remain embedded in the corresponding PDF chapter pages; no standalone table or image records are created here.

## Chapter study checks

After a chapter's local-only intake is approved, `book_chapters.workflow bibliography-candidates` can propose missing author/year rows from the reviewed parent and chapter manifests. Its output is **pending** metadata; inspect it before explicitly merging entries into the private bibliography. It does not alter Zotero, the bibliography or an approved post revision.

```powershell
python -m book_chapters.workflow bibliography-candidates --book-manifest $bookManifest --chapter-manifest $chapterIntake --bibliography $privateBibliography --out $privateCandidateFile
```

After source-page review, claim linking, editorial approval and copy rehearsal, run the read-only readiness check before moving to the next chapter. It compares split pages with the parent, checks page mapping and extraction identity, current claim support and concept links, feed eligibility, and the intact chapter-scoped rehearsal. A verified no-new-content disposition instead needs an explicit rationale and currently supported prior claim IDs. The check verifies recorded artifacts; it does not replace human judgment about claim meaning or classroom use.

```powershell
python -m book_chapters.workflow check --book-manifest $bookManifest --ledger $privateLedger --chapter $chapterNumber --config $privateAppConfig
```

Reader and graph citations for a mapped Book Section show the chapter attachment PDF page, whole-book PDF page and printed page. Review consumers use the exact local page index when present. Older intakes use their reviewed manifest mapping until indexed. Approved post payloads keep their exact revision hashes.

## Review printed folios before intake

PDF positions, PDF navigation labels, and the folios visible on a page are separate. Paideia keeps the physical page coordinates and checks folios independently. This supports Roman numerals, prefixes, restarts and deliberately unprinted pages. [PDF Association page-label overview](https://pdfa.org/pdf-ux-page-labels/) · [Acrobat page-label guidance](https://helpx.adobe.com/uk/acrobat/desktop/edit-documents/organize-pages/renumber-pages.html?screen=classic)

```powershell
python -m source_ingest plan-folios $sourcePdf --out $privateFolioPlan
python -m source_ingest ingest $chapterIntake --book-manifest $bookManifest --folio-plan $privateFolioPlan --db $sourceDb --commit
python -m source_ingest label-pdf-copy $sourcePdf --folio-plan $privateFolioPlan --out $privateReviewPdf
```

The first command reports possible margin folios and the embedded navigation label for each physical page. Review the visible folio and set each row to `verified` with its exact `printed_page_label`, or `unprinted` with a null label. Ambiguous candidates, image-only pages, and rotated pages may need visual review. The plan is bound to the source hash and every page position. Margin hints are proposed using the text layer. [pypdf position and extraction limitations](https://pypdf.readthedocs.io/en/latest/user/extract-text.html)

For standalone PDFs, omit `--book-manifest` and supply the attachment plan. For a split chapter, use a chapter plan, the reviewed parent plan with `--book-manifest`, or agreeing plans on both. `index-book-pages` also accepts `--folio-plan` for approved, previously ingested chapters. Reviewed folios take precedence in queries while the original metadata and source hash remain available. Use `label-pdf-copy` only when viewer navigation labels are useful. It creates a separately verified local copy from the same plan. [pypdf 6.7.0 writer documentation](https://pypdf.readthedocs.io/en/6.7.0/modules/PdfWriter.html)

## Index chapter page labels at intake

Pass the approved parent manifest to intake for a Book Section. The index records a row for every attachment page, even a blank page. It stores the chapter PDF position, whole-book PDF position, exact PDF page label, label provenance, and page-bounded PDF text. Text from this index is separate from the Docling elements and their extraction IDs. The index checks split content and text against the hash-checked parent before storing the mapping.

```powershell
python -m source_ingest ingest $chapterIntake --book-manifest $bookManifest --db $sourceDb --commit
python -m source_ingest index-book-pages --db $sourceDb --book-manifest $bookManifest --intake $chapterIntakes
python -m source_ingest index-book-pages --db $sourceDb --book-manifest $bookManifest --intake $chapterIntakes --commit
```

Omit `--commit` to preview the backfill. Backfill checks the existing chapter attachment linkage and completed extraction without rerunning Docling. For PDFs without explicit page labels, the index distinguishes a legacy reviewed offset from an unavailable label. PDF metadata can itself differ from the printed folio, so an ambiguous label still needs source review.

Query by whole-book PDF ordinal. A range can cross chapter splits. The command displays coordinates, and `--out` can write a private JSON file with each page's text. Add `--topic` to write short passage-review input without joining text across a page break.

```powershell
python -m source_ingest book-pages --db $sourceDb --library $libraryId --book $bookKey --parent-sha256 $parentHash --first 354 --last 356
python -m source_ingest book-pages --db $sourceDb --library $libraryId --book $bookKey --parent-sha256 $parentHash --first 354 --last 356 --topic "Oral narrative and literacy" --out $privateReviewInput
```

## Printed page labels

Label the whole book before planning: `python -m source_ingest plan-folios <book.pdf> --out data/.../folios.json`, review every page (`verified` with its printed folio, or `unprinted`), then `python -m source_ingest label-pdf-copy <book.pdf> --folio-plan data/.../folios.json --out data/.../<book>-labelled.pdf`, and plan chapters from the labelled copy. Its bookmarks survive, `printed_pages` comes from the labels, and each split chapter PDF keeps its pages' printed labels (verified after writing), so the Zotero reader shows print page numbers. A source without labels splits as before.

## Keep the whole book

Splitting does not replace the book. `apply --commit` also attaches the complete source PDF to the book item as "Full book PDF (printed page labels)", so the whole text can be opened, searched and quoted in one place, and verifies its MD5. The dry run reports `book_pdf` as `present` or `will_attach`; a rerun leaves an identical attachment alone, and the planned key (`book_attachment_key`) is stored in the manifest so an interrupted upload resumes. `--commit` refuses a source PDF without printed page labels, so both the whole book and its chapters always show print page numbers. An older unlabelled whole-book PDF on the item is not touched; trash it by hand after checking it has no annotations of its own. Never trash the labelled full book.

## Validation and limits

For an authored monograph with no editors, set `authored_book` to `true` and leave `editors` empty. The tool then requires every chapter's author names to match the parent book authors. Do not list the author as an editor merely to satisfy a manifest check.

Second real book, 2026-12-10: *The handbook of bilingualism* (Bhatia & Ritchie, 2006). 31 chapters were checked against the printed contents and Crossref; 28 were created (three already existed and were linked to the book instead). The first `--commit` timed out waiting for Zotero's authorization dialog and wrote nothing. On the second, a forked session ran the same manifest at the same time; the planned keys kept the items single, but one create got HTTP 400 (UNIQUE key) for an item the other run had just written. A repeat apply found all 28 and verified them. Run one apply at a time. The labelled book PDF then replaced the unlabelled whole-book attachment (original moved to the Zotero trash).

Synthetic tests cover nested bookmarks, chapter/page selection, overlap and source-change rejection, duplicate-free repeat application, and recovery from an interrupted attachment upload. Read-only checks on two earlier owner-identified book PDFs yielded 16 and 14 tentative chapters respectively. The owner-selected fifth edition of Lessow-Hurley's authored book was subsequently page-checked and split into 12 Book Sections. A repeat dry run found all 12 sections and attachments, with zero proposed duplicates; the parent PDF hash was unchanged. Scans without bookmarks, encrypted files, large files over 200 MB, and malformed PDFs need separate handling. Local Zotero API writes follow [authorization](https://www.zotero.org/support/dev/web_api/v3/local_api), [item write](https://www.zotero.org/support/dev/web_api/v3/write_requests), and [attachment upload](https://www.zotero.org/support/dev/web_api/v3/file_upload) protocols.
