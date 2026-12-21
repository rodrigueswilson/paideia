# Proposal: keep page-split sentences together when units are built (D-071)

- Status: **Approved** by the owner, 2026-12-20, and applied to the real store the same evening (see "Applied" at the end). It changes unit text and unit IDs in the retrieval store.
- Task: T-da2ac4dc-64d4-4f22-bfe8-08945703d37a. Handoff: H-da2ac4dc-page-join-units.
- Follows: D-070 and its amendment (page joins for quotes). The owner chose "Both, quote fix first". The quote fix is merged (PR #38); this is the ingest fix.

## Problem

Docling reads a page's footnotes, sidebars, figures and captions after all of the page's body text. `retrieval.run_units` chunks in that order. A sentence that runs onto the next page is therefore split by that material, often across units.

In `7W2J4IUL` (Otwinowska & Szewczyk 2017), "…are false cognates," (p. 974) and "otherwise called interlingual homographs…" (p. 975) are separated by the contact line, the authors' note, the copyright line, the licence, "ARTICLE HISTORY" and the keyword box. Docling also fused the keyword list's last line and the p. 975 text into one node.

D-070 lets a quote leave out what lies between, but search, embeddings and any new quote still see a broken sentence.

## What changes

Before chunking, `retrieval.page_joins` reorders a fresh copy of the Docling document. It never touches the stored nodes, which stay verbatim. Units stage version 3 becomes 4, with the parameter `page_joins: true`.

1. **The join is D-070's**, now one shared function, `page_breaks.join_pairs`. It looks for a body text piece on page *p* that ends mid-sentence, followed by the first body text piece on page *p + 1*, which opens in lower case. Every piece between them is on page *p* or is furniture. Pieces are split by Docling's per-page character spans.
2. **Which piece continues the sentence.** D-070 allows several candidates for one continuation; a quote decides between them. At ingest, the continuing piece is the last candidate whose width is within 10% of the continuation's width (the same text column). No such candidate: no change ("other column").
3. **What may be moved.** Every piece between the two parts must be out of the text flow. The allowed pieces are:
   - furniture, by D-070's test;
   - a Docling label other than text, list item, code or formula: a footnote, caption, picture, table, header, footer or section heading;
   - a short `text` line (at most 120 characters) narrower than 90% of the column that does not open in lower case: a contact line, keyword line or "Received …" line;
   - a longer `text` piece at the page foot, such as a licence. It must be wholly below the sentence, after a note line, with no other text of the page below it.

   Anything else means body text could be in between, and the order is kept. This covers list items, code, a line opening in lower case, and a paragraph in the column.
4. **The move.** The material between is moved to just after the item that continues the sentence. It must be whole siblings in the document tree; otherwise the order is kept ("nested").
5. **Fused nodes.** When the continuation is the second part of a node Docling fused across the page boundary, the document item is split at the boundary. A unit's `node_ids_json` then points at each part with exact node offsets. The node row stays one row.

Units keep their meaning: verbatim Docling text, in a better reading order.

There is one small, general fix as well. `_offsets` now also records the part of an item that a token-split chunk holds at its start or end beside other items; it used to record no offsets there.

Unit IDs include the chunk ordinal. When chunk boundaries shift, later units of the same extraction get new IDs, even where their text is unchanged.

## Evidence from the store (read-only)

Across 44 extractions the rule finds 80 continuations to consider (beyond those already adjacent):

- **27 joins applied, in 14 sources.** Examples:
  - `7W2J4IUL` p. 974: the case above, with the fused node split.
  - `M2GF6ES7` p. 1: the same Taylor & Francis first page, with its fused node split.
  - `CEJQAHGY` (9 joins) and `GT9VF9C6` (5 joins): a running "ISSN: 1980-0614" line, plus footnotes.
  - `9JNJ7LGP`, `ZE785XV8` and `BRB2Y23R`: footnotes.
  - `UCL3GI6D`: a table caption and its title.
  - `EWC8QXNL`: a running "Dutch speakers" header read as a heading.
- **53 kept in Docling's order:**
  - 32 because the parts are in different column widths;
  - 21 because body text lies between: 11 list items, 9 text pieces and 1 code block.

  These include every bad case found while designing the rule: front matter read before the abstract, example sentences in `EWC8QXNL`, hypotheses in `ZQR3NYRB`, and lines that open in lower case.
- **21 of the 27 applied joins now sit inside one unit.** In the other 6, the sentence ends one unit and goes on at the very start of the next. The chunker's size limit decides that, and D-070's join covers those quotes.

## Migration (`corpus/unit_migration.py`)

The units stage cannot simply be rerun: `store.connect` turns foreign keys on, and concept rows reference units. The migration runs in one transaction with foreign keys deferred, in these steps:

1. It records every stored span and the text it stands for. That covers `concept_definitions` with `concept_definition_ends` (as `page_breaks.span_quote` reads them), `concept_evidence` and `concept_proposals`. It also records each definition's current revision.
2. It rebuilds every extraction's units with the new code and records a units run per extraction, as `retrieval.build` would, so later builds reuse it.
3. It keeps the embeddings of every unit whose search text is unchanged within its extraction, so a unit that only got a new ID keeps its vector.
4. It carries each span to the new units, trying these in order, and accepts a span only if it stands for the same text up to whitespace:
   - the same unit, if it is unchanged;
   - the unit with the identical text, if only the ordinal shifted;
   - node coordinates: node ID and offset in the verbatim node text;
   - for table text, which has no node offsets, the one verbatim occurrence, with enough of its old context to be unique, in a unit holding the same nodes.

   A quote that used to need a page join but now sits in one unit loses its `concept_definition_ends` row. Spans that do not carry over are reported as **lost** and are not guessed.
5. It never writes decisions (see below).
6. After the rebuild it re-checks every span, inside the transaction. It commits only with no broken foreign key and no mismatch beyond those already there.

## Dry run on a copy of the store, 2026-12-21 UTC

The copy was made with the SQLite backup API. The report is `data/retrieval/migrations/d071-units-20261221-004613.md` (and `.json`). This run used `--drop-lost --commit` on the copy only.

| | Unchanged | Moved | Lost |
|---|---|---|---|
| Concept definitions (1,530) | 1,281 | 247 | 2 |
| Concept evidence (8,824) | 6,605 | 2,217 | 2 |
| Concept proposals (21,041) | 15,938 | 5,101 | 2 |

- **Units:** 6,172 before, 6,171 after. 5,209 kept their ID; 963 were replaced, in 14 extractions. Most replacements are only renumbered: `EWC8QXNL` alone accounts for 843, from two joins early in the book.
- **Embeddings:** 12,264 of 12,344 kept; 39 units would need embedding again.
- **Readback:**
  - 0 foreign key violations and no new mismatches.
  - Every moved definition still resolves to the same PDF pages (247 of 247). Stored quote text is kept, so Zotero highlight keys (D-069) do not change.
  - The concept view of the review screen loads for all 1,167 concepts on the migrated copy.
- **Quotes that read differently only in whitespace:** 4. These are the four owner quotes across a break or join: `comprehensibility` and `accentedness` in `CEJQAHGY`, and `false cognates` and `interlingual homographs` in `7W2J4IUL`.
  - Their stored text, with one space where the page broke, is kept.
  - The units now hold "…false cognates,\notherwise called…", with no text left out.
- **Lost (6 rows):**
  - Five are the keyword-list artefact in `7W2J4IUL`: the search quote "orthographic similarity otherwise called interlingual homographs…", with its evidence and proposals. It is not text of the paper (Docling's fused node); the D-070 handoff already asked the owner to reject it. After the split it no longer exists in any unit.
  - One is a `search` candidate in `EWC8QXNL`: "Universal features of Dutch giving rise to a Dutch accent in English are: …". Its paragraph and list now fall in two units with no page join between them.
  - None of the six has a decision. Dropping the second one leaves the machine candidate concept "Dutch accent in English" with no quote; its evidence row stays.
- **Decisions:** 69 rows, 44 targets (latest per target). 5 definition decisions would no longer match their definition and would show it as a candidate again. All are owner decisions of 2026-12-20, on agent quotes whose text is unchanged:
  - reject: `comprehensibility` (`1cdbf3f457ee`);
  - accept: `second language acquisition` (`359249327fd8`), `second language` (`802930810a1f`), `cognates` (`a542de6bb5e7`) and `intelligibility` (`ec1598d8a76c`).

  The 8 concept decisions keep matching, because concept revisions are stored strings the migration does not recompute.

Second dry run, with carry-overs (`--drop-lost --carry-decisions --commit` on a new copy, report `d071-units-20261221-005514.md`). The span counts are the same as above. All 5 decisions carried over, in 6 `decision_carryovers` rows (one target had an earlier matching decision as well). 0 decisions show a candidate again. The review state of every definition and concept equals the real store's, except the two dropped candidate quotes and the concept above.

## Decisions for the owner

1. **Approve the reorder rule** (D-071) for unit builds.
2. **Decisions on moved definitions.** A definition's revision includes its unit and offsets, so the 5 decisions above stop matching. Options:
   - **Owner's choice, 2026-12-20: A, carry-over records** (built: `decision_carryovers` in `concept_review`, `--carry-decisions` in the migration).
   - **A: carry-over records.** A new table `decision_carryovers` records `decision_id`, old revision, new revision, `reason = "D-071 unit migration: same text, same strength"` and the migration run. The review screen counts such a decision as made on the new revision and shows "carried over by the D-071 migration". The original decisions stay untouched. A carry-over is written only where the reader text is identical up to whitespace and the strength is unchanged. `concept_review.latest` gives each decision the set of revisions it counts on (its own plus carry-overs, following chains across later rebuilds); `state` and `repeats` use that set, and the concept page shows "Decision carried over: …" under the quote. The migration carries every decision on the target that matched before, not only the latest, and only for definitions whose span passed the text check (the migration never changes a strength).
   - **B: re-review.** Leave the decisions as they are; the 5 definitions show as candidates and the owner decides them again.
   - Not proposed: writing new decision rows in the owner's name.
3. **The six lost rows.** Delete them during the migration (`--drop-lost`, as in the dry run), or keep the old units of those rows. Keeping them is not possible with foreign keys on, so the alternative is to run without the join for the two affected sources.
4. **Then:** a backup, the real-store run with `--commit`, a recorded readback (`--verify-only` and a rebuilt review page), and re-embedding the units that lost their vectors, in the retrieval environment.

## Not changed, and known limits

- Stored node text, the quote-level D-070 rules, and stored quote text are not changed.
- A later agent re-import (D-067) recomputes concept revisions from unit IDs. Concept decisions would then stop matching, as they would after any unit rebuild. This proposal does not change that.
- The real store is in use: the embedding count changed between two copies taken this evening. The real-store run must happen when no other session writes to the store, and on a fresh dry run.
- Two-column pages where the sentence continues in a column of another width are left to D-070's quote joins.

## Applied, 2026-12-20

Owner: "Carry-over records", then "Approve both" (the rule, and dropping the 6 lost rows).

1. **Writers.** The store was last written at 15:55, and no build or import was running. The review server and two read-only corpus servers had it open; the migration's write lock kept the change atomic.
2. **Backup.** `data/retrieval/interference.pre-d071-units-20261220.sqlite`, via the SQLite backup API: integrity ok, the same row counts in every concept and unit table, SHA-256 `30d539e7…c859`.
3. **Run.** `--drop-lost --carry-decisions --commit`, report `d071-units-20261221-010259.md`. The counts equal the second dry run: 27 joins, 247 / 2,217 / 5,101 spans moved, 2 / 2 / 2 dropped, 5 decisions carried over in 6 rows, 44 units runs recorded.
4. **Readback.**
   - `--verify-only`: only the mismatches already there before (2 / 2 / 898), with 0 foreign key violations. It exits 1 because of those old mismatches.
   - `integrity_check` is ok.
   - The review status of every concept and definition is the same as in the backup, except the two dropped candidate quotes.
5. **Embeddings.** `data/retrieval/embed_all.py`, retrieval environment: 39 units for each model. Every unit has both vectors (6,171 each).
6. **Follow-ups.**
   - Restart the review server on code that has the carry-over: this branch, or main once it is merged. The running server's older code shows the 5 carried decisions' quotes as candidates.
   - Merge this branch before any `retrieval.build` from main: main's units stage 3 would try to rebuild units under the concept rows.
   - Rebuild the concept graph and the highlight plan. Stored quote text is unchanged, so no highlight key should change.
