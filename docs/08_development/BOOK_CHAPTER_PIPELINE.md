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

## Validation and limits

Synthetic tests cover nested bookmarks, chapter/page selection, overlap and source-change rejection, duplicate-free repeat application, and recovery from an interrupted attachment upload. Read-only checks on the two owner-identified book PDFs yielded 16 and 14 tentative chapters respectively. Those counts do not validate titles, printed page ranges or citation metadata. The command has not been used to write a second real book. Scans without bookmarks, encrypted files, large files over 200 MB, and malformed PDFs need separate handling. Local Zotero API writes follow [authorization](https://www.zotero.org/support/dev/web_api/v3/local_api), [item write](https://www.zotero.org/support/dev/web_api/v3/write_requests), and [attachment upload](https://www.zotero.org/support/dev/web_api/v3/file_upload) protocols.
