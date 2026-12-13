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

The tool does not infer chapter authors or edit the parent book's bibliographic fields. A reviewer must reconcile edition/year and author-name discrepancies. It uses `pypdf` bookmarks, not Docling, for planning and splitting; Docling chapter-by-chapter extraction into Paideia remains a separate proposed pipeline subject to D-013's real-source policy gate. Tables and figures remain embedded in the corresponding PDF chapter pages; no standalone table or image records are created here.

## Printed page labels

Label the whole book before planning: `python -m source_ingest plan-folios <book.pdf> --out data/.../folios.json`, review every page (`verified` with its printed folio, or `unprinted`), then `python -m source_ingest label-pdf-copy <book.pdf> --folio-plan data/.../folios.json --out data/.../<book>-labelled.pdf`, and plan chapters from the labelled copy. Its bookmarks survive, `printed_pages` comes from the labels, and each split chapter PDF keeps its pages' printed labels (verified after writing), so the Zotero reader shows print page numbers. A source without labels splits as before.

## Keep the whole book

Splitting does not replace the book. `apply --commit` also attaches the complete source PDF to the book item as "Full book PDF (printed page labels)", so the whole text can be opened, searched and quoted in one place, and verifies its MD5. The dry run reports `book_pdf` as `present` or `will_attach`; a rerun leaves an identical attachment alone, and the planned key (`book_attachment_key`) is stored in the manifest so an interrupted upload resumes. `--commit` refuses a source PDF without printed page labels, so both the whole book and its chapters always show print page numbers. An older unlabelled whole-book PDF on the item is not touched; trash it by hand after checking it has no annotations of its own. Never trash the labelled full book.

## Validation and limits

Second real book, 2026-12-10: *The handbook of bilingualism* (Bhatia & Ritchie, 2006). 31 chapters were checked against the printed contents and Crossref; 28 were created (three already existed and were linked to the book instead). The first `--commit` timed out waiting for Zotero's authorization dialog and wrote nothing. On the second, a forked session ran the same manifest at the same time; the planned keys kept the items single, but one create got HTTP 400 (UNIQUE key) for an item the other run had just written. A repeat apply found all 28 and verified them. Run one apply at a time. The labelled book PDF then replaced the unlabelled whole-book attachment (original moved to the Zotero trash).

Synthetic tests cover nested bookmarks, chapter/page selection, overlap and source-change rejection, duplicate-free repeat application, and recovery from an interrupted attachment upload. Read-only checks on the two owner-identified book PDFs yielded 16 and 14 tentative chapters respectively. Those counts do not validate titles, printed page ranges or citation metadata. The command has not been used to write a second real book. Scans without bookmarks, encrypted files, large files over 200 MB, and malformed PDFs need separate handling. Local Zotero API writes follow [authorization](https://www.zotero.org/support/dev/web_api/v3/local_api), [item write](https://www.zotero.org/support/dev/web_api/v3/write_requests), and [attachment upload](https://www.zotero.org/support/dev/web_api/v3/file_upload) protocols.
