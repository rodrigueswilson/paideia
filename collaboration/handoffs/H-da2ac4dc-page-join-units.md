# Handoff: H-da2ac4dc-page-join-units
- Agent/session: Claude Code, 2026-12-20 (worktree `optimistic-stonebraker-bc7cfb`, branch `claude/page-break-units`)
- Task: T-da2ac4dc-64d4-4f22-bfe8-08945703d37a
- Recipient: owner; the "Concept extraction and knowledge graphs" session that started this one
- Base: `main` at `de6731c` (PR #38 merged; `corpus/page_breaks.py` has `joins`, `across`, `span_quote`, `definition_end`)
- Status: **D-071 approved by the owner and applied to the real store, 2026-12-20**, with a backup and a recorded readback (see "Real-store run").

## Work completed
- **Proposal:** `docs/08_development/PAGE_JOIN_UNITS_PROPOSAL_2026-12-20.md`; a Proposed D-071 entry in the decision log.
- **`corpus/page_breaks.py`:** the join rule is now one function, `join_pairs(db, pieces)`, which `joins` uses unchanged. `page_boxes(node)` returns the per-page spans with their boxes.
- **`corpus/retrieval.py`:**
  - `page_joins(db, document, extraction_id)` reorders a fresh copy of the Docling document before chunking. For each D-070 join whose two parts are in the same column width and whose in-between pieces are all out of the text flow, it moves those pieces to after the continuing item. When the continuation is part of a node fused across the page, it splits that document item at the page boundary.
  - Units stage version 4, with `UNIT_PARAMS["page_joins"] = True`. The run summary gains `page_joins`, `page_joins_split`, `page_joins_one_unit` and `page_joins_kept` (with reasons).
  - `_offsets` takes the split items' node spans. It also records the part of an item a token-split chunk holds at its start or end (`_boundary_part`).
- **`corpus/unit_migration.py`:**
  - It rebuilds all units in one transaction with foreign keys deferred, records units runs as `build` would, and keeps embeddings by (extraction, search text).
  - It carries definitions (with `concept_definition_ends`), evidence and proposals to the new units and re-checks each span's text. Unchanged, renamed (same text) and node-mapped spans carry over; table text falls back to a unique verbatim match with context.
  - It reports lost rows and decisions that no longer match; it never writes decisions.
  - Options: `--commit` (else roll back), `--drop-lost`, `--verify-only`.
- **Tests:** `tests/test_corpus_page_join_units.py` (7), on synthetic two-page Docling documents:
  - the sentence kept together, with the notes, licence and keyword box after it;
  - the fused node split into two exact spans;
  - an unfused join;
  - order kept when body text lies between, or when the parts are in different columns;
  - the migration moving an owner join quote into one unit (its end row removed, stored text kept), moving evidence and reporting the decision, with no foreign key violations and a clean readback;
  - a no-change rebuild keeping every unit ID;
  - `_boundary_part`.

- **Decision carry-over (owner's choice A, 2026-12-20):** table `decision_carryovers` (decision, target, from and to revision, reason, writer, time) in `concept_review.ensure_schema`. `latest` and `_latest_one` attach the revisions each decision counts on, following chains; `state`, `repeats` and the concept page ("Decision carried over: …") use them. The migration writes carry-overs only with `--carry-decisions`, for definitions whose span passed the text check; decision rows are never changed. Tests: the migration test with carry-over, a chain/limits unit test, and a review-screen test.

## Dry run (store copy, not the real store)
- Copy: `C:\Users\rodri\AppData\Local\Temp\claude\s\980932893189\scratchpad\store\interference.d071-dryrun.sqlite`, made with the SQLite backup API from a read-only connection. It is a scratchpad file, which cleanup may remove.
- Command (Docling environment):

  ```
  G:\Paideia\.venv\Scripts\python.exe -m corpus.unit_migration --store <copy> --glyph-remap G:\Paideia\data\retrieval\glyph_remap.json --report G:\Paideia\data\retrieval\migrations --drop-lost --commit
  ```
- Report: `G:\Paideia\data\retrieval\migrations\d071-units-20261221-004613.md` and `.json` (Git-ignored).
- Results:
  - 27 joins applied in 14 sources (2 fused nodes split; 21 of the 27 now inside one unit); 53 kept.
  - Units 6,172 → 6,171: 5,209 IDs kept, 963 replaced (843 of them in `EWC8QXNL`, renumbered).
  - Definitions: 1,281 unchanged, 247 moved, 2 lost. Evidence: 6,605 / 2,217 / 2. Proposals: 15,938 / 5,101 / 2.
  - Embeddings: 12,264 of 12,344 kept; 39 units to embed again.
  - 0 foreign key violations; no new mismatches.
  - 5 owner decisions (1 reject, 4 accepts) would no longer match their moved definition.
- Extra readback on the copy:
  - All 247 moved definitions resolve to the same PDF pages.
  - `concept_review.concept_detail` loads for all 1,167 concepts.
  - The `false cognates` owner quote sits in one unit on p. 974, with nothing left out.

- Second dry run with `--carry-decisions` on a new copy (`interference.d071-dryrun2.sqlite`, report `d071-units-20261221-005514.md`): the same span counts; 5 of 5 decisions carried over (6 rows); every definition's and concept's review state equals the real store's, except the 2 dropped candidate quotes and the candidate concept "Dutch accent in English", which is left with no quote.

## Real-store run (owner-approved)
- Approval: "Carry-over records", then "Approve both" (the rule, and dropping the lost rows).
- Backup: `G:\Paideia\data\retrieval\interference.pre-d071-units-20261220.sqlite` (integrity ok, equal row counts, SHA-256 `30d539e76328a0cdee009cc76e45352f66225e3f8f830fc0c18d187890e3c859`).
- Run: `--drop-lost --carry-decisions --commit`, report `d071-units-20261221-010259.md` and `.json`. The results equal the second dry run.
- Readback:
  - `--verify-only`: the 2 / 2 / 898 baseline mismatches only, 0 foreign key violations.
  - `integrity_check` is ok.
  - Every concept and definition review status equals the backup's, except the 2 dropped candidate quotes.
  - 6 `decision_carryovers` rows; 44 units runs marked D-071.
- Re-embedded 39 units per model with `data/retrieval/embed_all.py`; 6,171 vectors per model, none missing.

## Checks actually performed and results
- `G:\Paideia-retrieval-venv`: `python -m unittest discover -s tests` → 357 tests, OK, 41 skipped (docling-core is not installed there); after the carry-over change, `test_corpus_concept_review` 21 OK.
- `G:\Paideia\.venv`: `discover -s tests -p "test_corpus_*.py"` → 217 tests OK, 2 skipped.
- `G:\Paideia\.venv` (discover, per file): `test_corpus_retrieval`, `test_corpus_page_breaks`, `test_corpus_page_join_units`, `test_corpus_quote_highlights` and `test_corpus_access` all OK.
- Read-only scans of the real store (`mode=ro`): the join candidates and the rule's choices, printed and reviewed while designing the rule.

## Findings outside this task
- **D-070 `span_quote` misreads two stored quotes.** It applies a same-unit join found inside a span even when the quote is the plain slice. The `inflection` quotes ("Aarts (2011: p. 20) observes that inflection: …", one agent and one search) read back as "inflection: ment they occur in." on the review screen and graph page. The stored text is right.
- **Proposals:** 898 rows' `term` is not the exact slice at `term_start:term_end`. This was already so; the migration treats it as the baseline.
- **Evidence:** 2 rows ("modality") have offsets that do not hold their quote. This was already so.
- **The real store is being written by another process:** the embedding count went from 12,298 to 12,344 between two copies this evening.

## Uncertainty
- The reorder rule was tuned on this corpus's 80 candidate continuations. A new layout can still produce a wrong join, though only if every piece between passes the out-of-flow tests.
- A section heading between the two parts is moved with the page material. The continuation then sits under the previous heading, which is right for a sidebar title. A real heading on page *p* followed by text Docling read early would be moved too; none was seen.

## Next steps
Done: steps 1 and 2 below, except where marked open.

1. The owner answers the open questions in the proposal (done: all approved).
2. The run:
   - stop other writers;
   - make a fresh dry run;
   - back up the store;
   - run with `--commit --carry-decisions` (and `--drop-lost` if approved);
   - run `--verify-only` and record the readback;
   - re-embed the units without vectors (retrieval environment);
   - rebuild the concept graph and highlight plan, and confirm no highlight key changed (done 2026-12-20, from `main` at `ad16718`):
     - **Concept graph:** rebuilt with `--zotero`: 1,167 concepts, 44 sources, 1,353 quotes, of which 1,123 link to their highlight and 230 to their page. The earlier page is kept as `data/retrieval/concepts/concept_graph.pre-d071-20261220.html`. The differences are D-071's: "Dutch accent in English" and one "interlingual homographs" quote are gone (the 2 dropped rows), and the owner's full-sentence quotes take the place of the short ones for four concepts. No quote shows skipped text, since D-071 took the page headers out of those units. All 1,528 stored definitions read back through `span_quote`; the 4 owner quotes differ from the unit text by whitespace only.
     - **Highlight plan:** `data/retrieval/highlights/highlights-20261220-202915.json`: 1,023 highlights (30 accepted, 993 candidate), 0 to remove, 234 quotes skipped. Compared with `highlights-20261220-155517.json`: the same 1,023 keys, with every field unchanged. Two fewer quotes are skipped (the 2 dropped rows), and the earlier plan's one superseded removal is no longer in Zotero. `verify` (read-only): 1,023 present, 0 missing, 0 different, 0 to remove. No sync is needed.
   - restart the review server on code with the carry-over (done 2026-12-20): the main checkout was fast-forwarded from `de6731c` to `main` at `0e74973`, the server started at 1:06 PM on the old code was stopped, and it was started again with the documented command (`--db data\retrieval\interference.sqlite`, default options). It answers on `http://127.0.0.1:8770/`, and the `inflection` concept page shows the full stored quote;
   - merge PR #39 before any `retrieval.build` from main (units stage 3 there would try to rebuild units under concept rows) (done: merged 2026-12-20 as `b473dfc`).
3. Fix the `span_quote` misreading as its own task.
