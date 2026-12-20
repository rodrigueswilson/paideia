# Concept review screen (D-068)

A local page for deciding on R3 concept candidates. Every decision is a `decisions` row bound to the exact revision you saw (D-042). The candidate rows are never changed.

## Start it

Run it from the main checkout. Worktrees have neither the retrieval environment nor the store. The environment is `Paideia-retrieval-venv`, the folder beside the main checkout (D-063), and the store is the main checkout's git-ignored `data/retrieval/interference.sqlite`. For details, see [where the environment and store live](RETRIEVAL_AGENT_INTERFACE.md#where-the-environment-and-store-live).

```powershell
cd <main checkout>
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.concept_review_server --db data\retrieval\interference.sqlite
```

Do not add `-P`: the server imports `corpus` from the current folder.

Open <http://127.0.0.1:8770/>. The server accepts only that address. Before the first write each day, it copies the store to `interference.pre-review-YYYYMMDD.sqlite` beside it (skip with `--no-backup`). Use `--reviewer NAME` to change the default reviewer name, and `--no-zotero` to skip the Zotero lookups. Stop it with Ctrl+C.

## What it shows

- **Concepts** (`/`): open concepts first, ordered by how many sources define them, then by how many full ("defines") definitions they have. You can filter by label and switch between open, decided and all.
- **A concept**: each quote, with its strength, who found it (local pipeline, agent, search), its reference and a link that opens the PDF in Zotero at the quote's highlight, or at its page when it has none (see [Zotero highlights](#zotero-highlights-d-069)).
  - The reference gives author(s), year, title and the printed page where the quote starts, for example "Jarvis & Pavlenko (2008). *Crosslinguistic Influence in Language and Cognition*, p. 4." Names come from the Zotero item through the read-only local API. Authors are listed, or editors marked "(Ed.)" or "(Eds.)" when no author is named. More than five names are shortened to the first three and "et al.". With `--no-zotero`, or when Zotero is not running, the reference says "Author not loaded from Zotero".
  - When the local pipeline and the agent found the same quote, it appears once.
  - If the link says "current Zotero copy, same page count", the Zotero PDF was relabelled after ingest (D-066). The pages are the same, but check the page if in doubt.
- **Merges** (`/merges`): the 177 "same" verdicts and alias proposals, side by side, with their quotes.

## Deciding

| Target | Choices | Rules |
|---|---|---|
| Quote | accept, reject, or leave | Check it against the page first |
| Concept | accept, reject, defer, or "quotes only" | Accepting needs at least one accepted quote. Rejecting needs a reason; "Other" also needs a rationale |
| Merge | merge (keeping one concept), different concepts, defer | The concept with more quotes, then the longer label, is preselected |

Saving a concept or merge decision opens the next open item. A "quotes only" save records the quote decisions and stays on the page with a note that the concept is still open. Until it gets a concept decision, it comes back as the next open concept. A save that repeats the latest decision on the same revision records nothing new. A different rationale, reject reason or kept concept counts as a new decision. Keys: <kbd>Alt+A</kbd> accept or merge, <kbd>Alt+R</kbd> reject, <kbd>Alt+D</kbd> defer, <kbd>Alt+S</kbd> save, <kbd>Alt+N</kbd> next open concept, <kbd>Alt+F</kbd> filter. Firefox uses <kbd>Alt+Shift</kbd>.

A decision counts only for the revision it was made on. If a later run changes a concept, its quotes or a merge pair, the item is open again. The old decision stays in the table.

## Zotero highlights (D-069)

Zotero's `open-pdf` link reaches an exact place in a PDF only through an existing annotation (`?annotation=KEY`), so each concept quote gets a highlight in the Zotero copy of its PDF. Accepted quotes are purple and tagged `paideia-accepted`; quotes not yet reviewed are grey and tagged `paideia-candidate`. All of them carry `paideia-quote`, and their comment names the concept. Rejected quotes get none. Paideia never writes to Zotero itself: you run a script in Zotero.

1. Plan, with the Docling environment, which has pypdfium2 (from the main checkout):

   ```powershell
   .\.venv\Scripts\python.exe -m corpus.quote_highlights plan --db data\retrieval\interference.sqlite --out data\retrieval\highlights
   ```

   It prints how many highlights are planned and why any quotes were skipped: a scanned page without a text layer, a quote not found exactly once on its page, or no matching Zotero PDF. It writes `highlights-<time>.json` and three scripts beside it.
2. In Zotero, open Tools > Developer > Run JavaScript, tick **Run as async function**, paste the whole of a script and click Run. The first time, run `zotero-trial-highlights-<time>.js`: it adds only three accepted highlights, so you can open their PDFs and check them. Then run `zotero-sync-highlights-<time>.js`. It reports what it added, updated, left unchanged and removed. It changes only items tagged `paideia-quote`, so your own annotations are never touched.
3. Read them back:

   ```powershell
   ..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.quote_highlights verify --plan data\retrieval\highlights\highlights-<time>.json
   ```

After a review session, repeat steps 1 to 3. A quote that changes state changes colour, and a newly rejected quote loses its highlight. To take every highlight away, run `zotero-remove-highlights-<time>.js` the same way. The review screen finds highlights within 30 seconds of the sync. The concept graph page finds them when it is built again with `--zotero`.

## Not done yet

- Accepted merges are recorded, not applied: the two concepts remain separate rows.
- The concept graph page still shows every concept as `candidate`.
- Quotes on scanned pages (most of Swan & Smith's *Learner English*) and quotes from tables get no highlight.
- No audit sampling or reviewer-agreement measure (proposal A2, item 6).
