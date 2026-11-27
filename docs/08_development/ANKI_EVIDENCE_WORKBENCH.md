# Local Anki evidence workbench

The workbench uses an authorized Anki snapshot and a Docling SQLite database as read-only inputs. It stores claim wording, candidate locators, reviewer attestations, decisions and proposed edits in a separate private SQLite file. Use the Git-ignored `data/` directory for the review store, reports, and drafts.

## Run a review

Run `python -m anki_evidence --help` for the commands and append `--help` to any subcommand for its arguments. Use the same `--db data/review.sqlite` for each command.

1. Run `inventory` with the copied Anki database and its deck path. This prototype uses a modern Anki snapshot with one card per note.
2. Run `report` to find the local note IDs, then use `claim` to record each material assertion. Use `decomposed` when the assertions have been entered.
3. Use `search` to retrieve source candidates. The search score counts distinct matching phrases. An optional Zotero item key limits the search to a known work.
4. Open the original attachment at the indicated PDF page. After inspecting the page, use `review` to record the checked page, stance and rationale. The tool checks that the supplied PDF matches the document hash. The reviewer is responsible for checking the passage in context.
5. Use `decide` to record the claim disposition and any proposed wording. The report identifies stale and contested support. Refresh the snapshot with `inventory` to detect changed card content.
6. Use `draft` with supported claim IDs to assemble a private Markdown draft of reviewed paraphrases with source locators. The output remains pending editorial review.

## Frameworks first pass

The November 27 run inventoried 23 cards and recorded 38 material assertions for review. Twenty-five assertions received a disposition after checks against original PDF text or rendered pages. Seventeen were supported, four qualified, two contradicted, and two had insufficient support in the checked passage. Thirteen remain unreviewed. The primary funds-of-identity article supports the definition and grounds a correction to the attribution. The rendered book cover also grounds two author-name corrections.

A known-page retrieval check found 22 of 25 checked pages in the top ten results across the source database. Median search time was 33.5 ms. A second check restricted to a known Zotero item found 25 of 25 pages within the first 100 matches, with a median of 9.16 ms. This is a retrospective check on one database with reviewer-selected terms. Precision against comprehensively labeled results and reviewer time per card remain unmeasured.

## Source intake and follow-up

Run `python -m anki_evidence.source_check <source-db> <zotero-item-keys>` for a batch comparison. The command checks PDF hashes and attachment identities against completed extractions. It distinguishes an indexed attachment, changed bytes or mapping, an incomplete extraction, an identical PDF already indexed elsewhere, and a PDF awaiting extraction. Use `--manifest data/<private-name>.json` to stage a new manifest for review. The manifest retains the ingestion pipeline's unapproved state.

After Zotero was reopened, a live intake run recognized one already indexed attachment and four existing PDFs awaiting extraction. The next review pass recorded five more page checks in the workbench, leaving eight claims without database dispositions. Direct original-PDF review outside the extraction database also produced draft wording for cultural capital, deficit thinking and schoolwide cultural competence. Those checks are noted separately in the private edit packet while the source group remains outside the approved ingestion set.

## Review queue

Start the queue using `python -m anki_evidence.queue --db <review-db> --source-db <docling-db> --manifest <private-manifest>`. Repeat `--manifest` to include original attachment paths from more batches. Open `http://127.0.0.1:8767/` in a browser. Keep the process running during the review.

Choose a pending claim and a candidate, or enter one search phrase per line (and optionally a Zotero item key). The candidate screen shows the source title, local PDF page, and Docling excerpt. Open the original using the page link, then attest to the page check and record a stance and rationale. Back on the claim screen, review the recorded evidence and separately save the claim outcome and proposed wording. The original PDF link is available when attachment identity, extraction locator, and bytes match the manifest. A completed claim drops off the queue.

The local server uses a loopback address and validates the request host and form submissions. Keep the queue server and private manifests on the review machine. For the Frameworks deck, the two priority sources were indexed under D-021, and all eight pending claims have a checked original locator ready for the reviewer.

For applying approved card revisions and opening a queue scoped to those revisions, see the [reusable Anki edit workflow](ANKI_EDIT_WORKFLOW.md).

The private review database and the report carry the claim-level details. Source invalidation is checked against the current extraction database and card invalidation against the latest imported snapshot. Revalidate the original PDF before publishing if its bytes may have changed since the review.
