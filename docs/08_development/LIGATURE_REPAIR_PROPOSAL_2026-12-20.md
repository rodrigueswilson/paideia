# Proposal: repair a PDF text layer that drops ligature letters (D-072)

- Status: **Approved** by the owner, 2026-12-20: option A, keeping the document identity, with the restored letters treated as a correction of the existing quotes (see "Owner's decisions" at the end). **Built, dry-run on copies, and run on the real stores** on 2026-12-20 (see "Run on the real stores"). Zotero and the PDFs are unchanged; the highlight sync waits for the owner to run it in Zotero.
- Build task: T-c4e81f07-3b92-4a6d-8e15-a9d27f6b0c38. Handoff: H-c4e81f07-ligature-repair-build.
- Task: T-7e4c19b2-5a83-4d6f-9b21-c0f8e3a7d514. Handoff: H-7e4c19b2-ligature-repair-proposal.
- Related: D-061 (reviewed glyph remap for symbol fonts), D-066 (folio-labelled Zotero PDFs), D-071 (carrying stored spans to rebuilt units).

## Problem

The owner noticed that the `subset` and `superset` quotes start "he language that has a more restrictive grammar is the subset…". The page shows "The language…".

The letters are missing in the PDF itself, before Paideia reads it. The source is `L7KZL5K8`, *The negative evidence hypothesis: the acquisition of the double-object construction by Brazilian-Portuguese English bilinguals* (2019). It is set in Minion Pro, which draws "Th", "fi", "fl", "ff", "ffi" and "ft" as single ligature glyphs. Each font's encoding names these glyphs by the Adobe convention: `T_h`, `f_i`, `f_l`, `f_f`, `f_f_i` and `f_t`. But its `ToUnicode` map, which tells readers what text a glyph stands for, maps each of them to its **last letter only**:

| Font | Ligature glyph → mapped text |
|---|---|
| `MinionPro-Regular` | `T_h` → h, `f_i` → i, `f_l` → l, `f_f` → f, `f_f_i` → i, `f_t` → t |
| `MinionPro-It` | `T_h` → h, `f_i` → i, `f_l` → l |
| `MinionPro-Bold` | `T_h` → h |

pdfium reads the text layer the same way: on p. 332 the "h" of "he language" has a box 11.2 pt wide, against about 4 pt for an ordinary "h". Docling read the text layer faithfully, and every later step (units, quotes, quote checks, highlights) matched the text it was given. So the damaged quotes passed every check.

The damage is regular. "The" becomes "he", "This" becomes "his", "first" becomes "irst", "difficult" becomes "diicult", "affinity" becomes "ainity", "specific" becomes "speciic", "different" becomes "diferent", and "influence" becomes "inluence".

## How widespread (read-only)

- **Every source PDF in the store (44), read through the Zotero local API and checked font by font:**
  - 39 have no named ligature glyphs.
  - 2 have ligature glyphs whose maps are right.
  - 2 (`BYT5PT59`, `GS2NNVG4`) have ligature glyphs with no `ToUnicode` entry, so readers fall back to the glyph name and get the right letters. Their text has none of these damaged words.
  - Only `L7KZL5K8` has wrong maps.
- **Text of the store:**
  - In `L7KZL5K8`'s body text, about 130 sentences start with "he", "his", "hat" and the like, against 4 that start with a correct "Th…" word, and there are about 110 damaged *fi*/*ff* words.
  - The one hit elsewhere ("diferent" in `EWC8QXNL`) is a different matter: that source is scanned.
- **Rows that hang off this source:**
  - 282 nodes and 72 units.
  - 21 concept definitions (16 agent, 5 search, all candidates, no review decisions), 11 of them visibly damaged.
  - 109 evidence rows and 336 proposals; one proposal term reads "L2-speciic rule".
  - Its highlights in Zotero (the D-069 plan), whose stored text has the same gaps, but whose positions are right.
- **Damaged definitions:** `subset`, `superset`, `Subset Principle`, `Bottleneck Hypothesis`, `Interface Hypothesis`, `dative construction` (2), `dative alternation`, `linguistic determinism`, `covert transfer`, `Negative Evidence Hypothesis`. No concept label is damaged.

So this is not a common bug in Paideia. It is a defect in one publisher's PDF. The same defect could come with any new PDF, though, and nothing today would notice it.

## Tested repair, on copies in the session scratchpad

A script wrote a copy of the PDF with one change. In each font, for a glyph whose name is a ligature of single letters (`T_h`, `f_f_i` and so on) and whose map gives only the last of those letters, it added a map entry that gives all the letters. The fix uses only data in the font (the glyph names in its own encoding) and guesses nothing.

- All 28 pages render pixel-identical at 1.5× (pdfium). Page sizes are unchanged, and no glyph, width or position changed.
- The text layer (pdfium) changes only by inserted letters: 162 "T", 204 "f" and 20 "ff". There are no other changes. Page 332 now reads "vice-versa. The language that…".
- Docling (2.154.0, the extraction's stored settings) on the original and on the repaired copy. Both runs give the same 247 text items, with the same references, labels and order, and the same 4 tables (66 cells, unchanged). The only differences are the same inserted letters: 162 "T", 204 "f" and 20 "ff". Every text item of today's run on the original equals a stored node text, so the stored extraction is what this Docling gives today.
- So the repair changes text and nothing else: no node is added, removed, split or moved. The span migration in option A only has to absorb inserted letters inside nodes.

## Options

**A. Repair the text layer of the PDF at ingest (recommended).** Make the repair above a checked ingest step:
- It runs for any PDF whose fonts have this defect, and records what it changed (font, glyph, old and new text) and the hashes of both files.
- Docling then reads the repaired copy.
- For `L7KZL5K8`, that means a new extraction and a migration of its stored spans in the manner of D-071. That migration needs new code: D-071 maps spans through node text, which "never changes", but here the node text gains letters. Each span maps through an alignment in which the only differences allowed are the repair's own inserted letters. The new quote is the new text of the span, re-checked as D-071 does, and a span that fails is reported and left as it was.
- Quotes, evidence, proposals and search text gain the missing letters. Embeddings of the changed units are made again, and the highlight plan updates the highlights' text with the same keys and positions.

**B. As A, and also replace the Zotero attachment with the repaired copy.** The owner would run this in Zotero. Zotero's own full-text search and the PDF's copy and paste would then read correctly too. It changes the attachment's bytes and so its hash, which Paideia uses to match a Zotero PDF to its document (D-066), so the document identity has to move with it.

**C. OCR the source instead.** Rejected. It introduces OCR errors into a born-digital text and loses Docling's exact text positions.

**D. Only flag it.** Mark the source as having a damaged text layer, and show a warning beside its quotes on the review screen and the graph page. This is the smallest change, but the quotes stay wrong.

Whichever option is chosen, a **check at ingest** that reports wrong ligature maps (the scan above, about 60 lines) is worth adding on its own, so that a new PDF with this defect is caught before its quotes are made.

## Decisions for the owner

1. Which option: A (recommended), B, D, or the check alone for now.
2. For A or B: whether `L7KZL5K8` should keep its document identity (the original file's hash, with the repair recorded as a step of its extraction) or become a new document (the repaired file's hash). Keeping the identity is simpler, and the Zotero file stays as it is under A.
3. Whether the restored letters in the 11 damaged quotes count as a correction of an extraction error, so the quotes stay candidates with their history, rather than as new quotes. None of the 21 definitions has a review decision yet.

## Not changed, and known limits

- Only maps that give the last letter of a named single-letter ligature are repaired. A font with unnamed ligature glyphs (no glyph names), or a map that is wrong in some other way, is not covered. The check reports the first case as "unchecked".
- Scanned sources are out of scope; they have no text layer to repair.

## Owner's decisions, 2026-12-20

1. "option A": repair the text layer at ingest, with the check.
2. "Keep identity": `L7KZL5K8` keeps its document ID, the hash of the original Zotero file. The Zotero file is not changed.
3. "Correction": the restored letters correct the existing candidate quotes. The same rows move to the repaired text, and their history is kept.

## Built

- **`source_ingest/ligatures.py`**: `scan` (the status of every ligature glyph in every simple font, including fonts in form XObjects and the older names `fi`, `ffi`) and `repair` (a copy whose `ToUnicode` maps each `wrong` glyph to all its letters; the record gives both hashes and each fix).
  - CLI: `python -m source_ingest.ligatures check PDF…` (exit 1 when any map is wrong) and `repair PDF OUT`.
  - The repair writes the whole map again, so nothing depends on which of two entries a reader prefers. Two runs give byte-identical copies.
- **Ingest** (`source_ingest.pipeline.ingest`):
  - The preview lists the sources that need a repair (`ligature_repairs`).
  - At commit, such a source is converted from a repaired copy in a temporary folder.
  - Its settings gain `ligature_repair` (the method and the fixes), so the extraction ID names the repair. The document ID stays the hash of the original file.
  - Docling never sees that setting.
- **`corpus.convert.convert`** refuses a PDF with wrong maps when it would run Docling itself, and points to `source_ingest`.
- **`corpus.build.build_from_ingest`** takes the document's repaired export when there is exactly one, over its others.
- **`corpus.retrieval.build_source`**: one source's import, zones and units, taken out of `retrieval.build` unchanged, so the migration can call it.
- **`corpus/ligature_migration.py`** (`python -m corpus.ligature_migration --db … --source-db … --key … (--dry-run-copy PATH | --commit)`):
  - It adds the repaired extraction's units, then, in one transaction, moves every definition, evidence row and proposal of the old units.
  - Spans move through node coordinates. A node pairs with the new node of the same Docling reference and label, whose text may differ only by the repair's inserted letters. A table row, which has no node offsets, pairs with the one new unit of its kind whose text is its text with only those letters inserted.
  - Every span is re-checked, and the stored quote (or term, or definition) becomes the new text only when it was the old text exactly. A proposal whose term changes gets its `norm_key` again.
  - Embeddings of units with unchanged search text are kept, and the old extraction's units, zones and their rows are removed. Its nodes stay.
  - Decisions are reported, never written. Any span that does not carry over rolls back the whole move.
- **`corpus.quote_highlights.plan`**: for a document whose extraction carries a repair, it finds quotes in a repaired copy of the Zotero PDF, made again and checked against the recorded fixes. The pages and geometry are the same, so highlight positions are unchanged. If the Zotero PDF does not reproduce the recorded repair, the quote is skipped with that reason.
- **Tests:** `tests/test_corpus_ligatures.py`, 8 tests on a synthetic PDF and a synthetic store:
  - check, repair and ingest settings;
  - insertion offsets;
  - spans moved with quotes, terms and norm keys corrected;
  - a table row moved through its twin unit;
  - a decision reported and not rewritten;
  - a text that differs by more than the repair refused, with nothing moved.

## Dry run on copies, 2026-12-21 UTC

The dry run used copies of both stores, in the worktree's ignored `data/d072-dryrun/`.
- **Font scan:** all 44 source PDFs again. Only `L7KZL5K8` has wrong maps (10 glyphs in 3 fonts).
- **Ingest copy:** the preview listed `L7KZL5K8` for repair. The commit added extraction `4a379dcb…` for the same document, with 10 fixes, 247 texts, 4 tables and 66 cells.
- **Migration on the retrieval copy:**
  - The first run refused and rolled back. 11 rows in table-row units (5 evidence rows, 6 proposals) had no node offsets to move through. The twin-unit path above was added for them.
  - The second run committed: 282 of 282 nodes paired; 21 definitions moved (13 quotes corrected); 109 evidence rows (9 corrected); 336 proposals (5 terms, 9 definitions and 5 norm keys corrected; 6 stored terms that were not their exact slice before were left as they were); 0 lost.
  - 72 units were removed and 72 added; 22 embedding rows were kept, and 61 units need embedding.
  - Readback: no new mismatches, and 0 foreign key violations.
- **Checks against the real store:**
  - All 1,528 definitions read back. The only inexact ones are the 4 owner quotes that already differ by whitespace since D-071.
  - Only this source's 21 definitions, 109 evidence rows and 336 proposals changed, and no decision changed.
  - No damaged word is left in the source's units or quotes.
  - Search ranks the repaired unit first for "The language that has a more restrictive grammar is the subset".
  - The review screen shows `subset` as "The language that has a more restrictive grammar…" on p. 332, and every concept page loads.
- **Highlight plan on the copy:** all 19 of the source's highlights are placed, at the same positions as before.
  - 8 keep their keys.
  - 11 get new keys because their quote text was corrected. The sync removes the 11 old highlights as superseded and adds them back with the corrected text.
  - The other sources' skips are unchanged (234 in all).

## How to run it on the real store

1. Stop the review server and any other writer. Back up `data/source_store/real_sources.sqlite` and `data/retrieval/interference.sqlite`.
2. Re-ingest the source with the main checkout's `.venv`:
   ```powershell
   .\.venv\Scripts\python.exe -m source_ingest ingest <one-source manifest> --db data\source_store\real_sources.sqlite --folio-plan data\zotero_writes\2026-12-19-interference42\folios\L7KZL5K8.folios.json --commit
   ```
3. Migrate:
   ```powershell
   .\.venv\Scripts\python.exe -m corpus.ligature_migration --db data\retrieval\interference.sqlite --source-db data\source_store\real_sources.sqlite --key L7KZL5K8 --commit
   ```
   Then read it back with `python -m corpus.unit_migration --store … --verify-only --report …`.
4. Embed the new units with `data/retrieval/embed_all.py` (retrieval environment).
5. Make the highlight plan, run its sync script in Zotero, and read it back. Then rebuild the concept graph and start the review server again.

## Run on the real stores, 2026-12-20 (owner: "Run it on the real stores")

1. The review server was stopped. Backups, made with the SQLite backup API, pass the integrity check and match the stores' row counts: `real_sources.pre-d072-ligatures-20261220.sqlite` and `interference.pre-d072-ligatures-20261220.sqlite`, each beside its store.
2. **Re-ingest:** extraction `4a379dcb…` (the dry run's ID), with 10 fixes. Integrity ok. Only that extraction's rows were added (1 extraction, 260 elements, 66 cells, 1 export, 1 dependency); sources, documents and pages are unchanged.
3. **Migration:** committed, with the dry run's counts. 282 of 282 nodes paired; 21 definitions (13 quotes corrected), 109 evidence rows (9) and 336 proposals moved; 0 lost; readback clean; 0 foreign key violations. Report: `data/retrieval/migrations/d072-ligatures-L7KZL5K8-20261221-022814.md`.
   - Against the backup, only this source's definitions, evidence and proposals changed. Decisions, concepts and carry-overs are unchanged.
   - All 1,528 definitions read back; the 4 inexact ones are the owner quotes that differ by whitespace since D-071. `unit_migration --verify-only` reports 0 foreign key violations, and its counts of stored differences are the same as before the run.
4. **Embeddings:** 61 units embedded with each model; 6,171 of 6,171 units now have both.
5. **Highlight plan:** `data/retrieval/highlights/highlights-20261220-212907.json`, 1,023 highlights, 11 to remove (superseded), 234 skipped (none from this source).
   - Its 11 new keys and 11 removals are all this source's corrected quotes. 7 more of its highlights change only their `sortIndex`, which comes from character offsets in the repaired copy; their order on the page is unchanged.
   - The other differences from the 20:29 plan are 6 review-state changes made since then.
   - **Not yet done:** running `zotero-sync-highlights-20261220-212907.js` in Zotero, then the readback.
6. **Graph:** rebuilt with the same counts (1,167 concepts, 44 sources, 1,353 quotes) and the corrected text. The old page is kept as `concept_graph.pre-d072-20261220.html`. Until the sync runs, the 11 replaced quotes link to highlight keys Zotero does not have yet.
7. **Review server:** restarted on `main` (`0e74973`); its `subset` page shows "The language that has a more restrictive grammar…".
