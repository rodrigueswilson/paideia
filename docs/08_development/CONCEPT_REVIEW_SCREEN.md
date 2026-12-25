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
- **A concept**: each quote, with its strength, who found it (local pipeline, local search, agent, owner quote), its reference and a link that opens the PDF in Zotero at the quote's highlight, or at its page when it has none (see [Zotero highlights](#zotero-highlights-d-069-d-073)).
  - The reference gives author(s), year, title and the printed page where the quote starts, for example "Jarvis & Pavlenko (2008). *Crosslinguistic Influence in Language and Cognition*, p. 4." Names come from the Zotero item through the read-only local API. Authors are listed, or editors marked "(Ed.)" or "(Eds.)" when no author is named. More than five names are shortened to the first three and "et al.". With `--no-zotero`, or when Zotero is not running, the reference says "Author not loaded from Zotero".
  - When the local pipeline and the agent found the same quote, it appears once. So does a quote inside a longer one from the same source: the longer one is shown, and your decision covers both.
  - A quote that runs onto the next page says so, and shows the running header or footer it leaves out at the page break (see [Quotes across a page break](#quotes-across-a-page-break-d-070)).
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

## Merged concepts (D-075)

Recorded merges are applied by `corpus.concept_merging`, from the decisions, each time concepts are read; the
candidate rows are never rewritten. A merged concept shows "Merged into …" with a link to the concept it now counts
as, and the kept concept lists the concepts merged into it. Changing a merge decision on the screen changes the
groups at once. To list the groups, or to write the accepted concepts after merging to a file:

```powershell
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.concept_merging report --db data\retrieval\interference.sqlite
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.concept_merging export --db data\retrieval\interference.sqlite --out data\retrieval\reviewed\reviewed-concepts-<date>.json
```

## Concept graph page

The graph page shows the same decisions. Accepted concepts are filled dots, open or deferred ones are hollow, and
rejected concepts and quotes stay hidden until you tick "rejected". A merged concept is part of the concept it was
merged into: its label is listed there, and its quotes say which concept they came from. Links between concepts are the
verifier's and are not reviewed. The page is a snapshot, so build it again after a review session, with Zotero running,
from the main checkout:

```powershell
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.concept_graph --db data\retrieval\interference.sqlite --out data\retrieval\concepts\concept_graph.html --zotero
```

## Agent review (D-074)

An agent may decide concepts too, as reviewer `agent`, with a rationale for every concept. On the screen these show as decided, like the owner's, and a later owner decision overrides them. The rules: only page-checked quotes are accepted; nothing the owner decided is decided again; and merges and owner quotes are left out. Run it from the main checkout:

```powershell
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.agent_review export --db data\retrieval\interference.sqlite --plan data\retrieval\highlights\highlights-<time>.json --out data\retrieval\agent-review\<run> --size 25
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.agent_review record --db data\retrieval\interference.sqlite --plan data\retrieval\highlights\highlights-<time>.json --verdicts data\retrieval\agent-review\<run>\batch-001-verdicts.json
```

For merge proposals, `export-merges` and `record-merges` work the same way under the brief `data/retrieval/agent-review/MERGE_BRIEF.md`; a merge names the concept to keep.

`export` writes evidence packs for the open concepts, and reviewer agents write verdict files under the brief `data/retrieval/agent-review/BRIEF.md`. `record` is a dry run that checks every verdict; with `--apply` it backs up the store once a day, records the verdicts and reads them back.

## Quotes across a page break (D-070)

When a sentence runs onto the next page, the extracted text has that page's running header or footer in the middle ("…differ from ISSN: 1980-0614 the variety…"). A quote may leave it out, but only when code can tell it is page furniture: Docling marked it as a header or footer, or it is a short line that recurs on at least three pages, or a bare page number. It must also sit exactly where one page ends and the next begins. The quote is stored as you would read it, and the skipped text is shown under it.

A sentence can also be split by what Docling reads after a page's body text: footnotes, a sidebar, a figure or caption (on a first page: the contact line, licence and keyword box). An owner quote may run across such a **page join** when the sentence visibly goes on: the first part ends mid-sentence, the next page's first body text opens in lower case, and everything left out lies on the first page or is page furniture. The two parts may sit in different units. The left-out text is shown under the quote, often several pieces, so read it before you accept.

## Adding a quote yourself (D-070)

If a quote stops short, give the full one. It is checked like any other quote: it must be found once in that source (across a page break or page join if needed) and contain the concept's name or an alias. What is stored is the source's own text, so curly quotes and spacing need not match. Run it from the main checkout:

```powershell
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.owner_quotes --db data\retrieval\interference.sqlite --concept "comprehensibility" --source CEJQAHGY --quote "Comprehensibility is defined as ..."
```

The quote is added as a candidate marked "owner quote". On the concept's page it appears with the shorter quote it contains; accept or reject it there. Then plan and sync the highlights: the new quote gets a highlight, and the old, shorter highlight is removed as superseded.

When the store's concept is a different one with the same name, the quote can start a concept of its own. Give it a label that is not in use, and the name the source uses as an alias. It is open on the review screen like any other. Back up the store first:

```powershell
..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.owner_quotes --db data\retrieval\interference.sqlite --concept "Subset Principle (L2 acquisition)" --new-concept --alias "Subset Principle" --scope "What tells it apart" --source L7KZL5K8 --quote "The SP proposes that ..."
```

## Zotero highlights (D-069, D-073)

Zotero's `open-pdf` link reaches an exact place in a PDF only through an existing annotation (`?annotation=KEY`), so each concept quote gets a highlight in the Zotero copy of its PDF. Accepted quotes are purple and tagged `paideia-accepted`; quotes not yet reviewed are grey and tagged `paideia-candidate`. All of them carry `paideia-quote`, and their comment names the concept. Rejected quotes get none. Only items tagged `paideia-quote` are ever changed, so your own annotations are never touched.

1. Plan, with the Docling environment, which has pypdfium2 (from the main checkout):

   ```powershell
   .\.venv\Scripts\python.exe -m corpus.quote_highlights plan --db data\retrieval\interference.sqlite --out data\retrieval\highlights
   ```

   It prints how many highlights are planned and why any quotes were skipped: a scanned page without a text layer, a quote not found exactly once on its page, or no matching Zotero PDF. It writes `highlights-<time>.json` and three scripts beside it. It needs Zotero running, to see which highlights exist.
2. Sync through Zotero's local API (D-073). First a dry run, which writes nothing:

   ```powershell
   ..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.quote_highlights sync --plan data\retrieval\highlights\highlights-<time>.json
   ```

   It prints what it would add, update, leave and remove, and any problems. Then, **only when the owner asks**, the same command with `--apply` writes it. It uses Zotero's standing grant for Paideia (D-036). The grant does not always hold: if Zotero shows a dialog for "Paideia reviewed paper additions", choose Always Allow. If nobody answers it within 3 minutes, the command stops before writing and says so. It removes the highlights of rejected quotes, and those whose quote was replaced by a longer one ("superseded"). Every write goes into `sync-<time>.json` beside the plan, and the readback is printed at the end. `--trial` writes only the first three accepted highlights again; `--remove-all` takes every highlight named in the plan away.
3. Read them back at any time:

   ```powershell
   ..\Paideia-retrieval-venv\Scripts\python.exe -m corpus.quote_highlights verify --plan data\retrieval\highlights\highlights-<time>.json
   ```

Fallback (D-069): the plan's scripts do the same inside Zotero. Open Tools > Developer > Run JavaScript, tick **Run as async function**, paste the whole of `zotero-sync-highlights-<time>.js` and click Run (or the trial or remove script).

After a review session, repeat steps 1 to 3. A quote that changes state changes colour, and a newly rejected quote loses its highlight. The review screen finds highlights within 30 seconds of the sync. The concept graph page finds them when it is built again with `--zotero`.

## Not done yet

- Quotes on scanned pages (most of Swan & Smith's *Learner English*) and quotes from tables get no highlight.
- No audit sampling or reviewer-agreement measure (proposal A2, item 6).
