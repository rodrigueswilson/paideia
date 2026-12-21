# Handoff: H-c4e81f07-ligature-repair-build
- Agent/session: Claude Code, 2026-12-20 (worktree `admiring-morse-0f0e7b`, branch `claude/ligature-repair-proposal`, PR #43)
- Recipient: owner
- Task IDs: T-c4e81f07-3b92-4a6d-8e15-a9d27f6b0c38 (follows T-7e4c19b2)
- Base and resulting revision: `0e74973` (main) → this branch
- Status: **built, dry-run, and applied to the real stores on 2026-12-20; the Zotero highlight sync waits for the owner.**

## Work completed
D-072 option A, as the owner decided (keep the document identity; the restored letters correct the existing rows). The parts are listed in "Built" in `docs/08_development/LIGATURE_REPAIR_PROPOSAL_2026-12-20.md`:
- the check and repair module;
- the repair at ingest;
- the convert refusal;
- the repaired-export choice;
- `retrieval.build_source`;
- the migration;
- highlight planning on the repaired text layer.

## Files changed
- New: `source_ingest/ligatures.py`, `corpus/ligature_migration.py`, `tests/test_corpus_ligatures.py`.
- Changed: `source_ingest/pipeline.py`, `corpus/convert.py`, `corpus/build.py`, `corpus/retrieval.py` (refactor only), `corpus/quote_highlights.py`.
- Docs: the D-072 proposal, `docs/09_governance/DECISION_LOG.md`, this handoff and its task.

## Checks actually performed and results
- `G:\Paideia-retrieval-venv`: `python -m unittest discover -s tests` → 367 tests, OK, 41 skipped.
- `G:\Paideia\.venv`: `discover -s tests -p "test_corpus_*.py"` → 226 OK, 2 skipped; `-p "test_source_*.py"` → 6 OK.
- `source_ingest.ligatures` on a copy of the real PDF:
  - 10 wrong maps found and repaired;
  - the repaired copy scans clean;
  - 28 of 28 pages render identically (pdfium, 1.5×);
  - the text differs only by 162 T, 204 f and 20 ff inserted;
  - the copy is byte-identical over two runs.
- Font scan of all 44 source PDFs, read through the Zotero local API: only `L7KZL5K8` has wrong maps.
- Dry run on copies in `data/d072-dryrun/` (Git-ignored):
  - **Re-ingest** into the ingest copy: one new extraction, `4a379dcb…`, for the same document.
  - **Migration** on the retrieval copy:
    - The first run refused, and rolled back, because of 11 table-row rows. After the twin-unit fix, the second run committed: 21 definitions, 109 evidence rows and 336 proposals moved, 0 lost, with a clean readback and 0 foreign key violations.
    - Compared with the real store, only this source's rows changed, and all 1,528 definitions read back (the 4 owner quotes still differ by whitespace, as before).
    - No damaged word is left, search finds the corrected text, and the review screen shows it.
  - **Highlight plan** on the copy: 19 of 19 placed at their old positions. 11 will be replaced with corrected text; 8 are unchanged.
- No write to the real stores, Zotero or any PDF.

## Unresolved issues / feedback IDs
- The migration refuses a quote that ends in another unit (`concept_definition_ends`). The store has none today.
- After the real run, 61 units need embedding, and the 11 replaced highlights get new Zotero keys. The graph page's links pick these up when it is rebuilt.
- `retrieval.build` with `--force` for this source rebuilds from the repaired export, and the concept rows then block it as they do for any source (D-071's note).
- The dry-run copies in `data/d072-dryrun/` (about 300 MB) can be deleted after the real run.

## Real-store run
Done on 2026-12-20 after the owner's "Run it on the real stores". Every step and its readback is in "Run on the real stores" in the proposal. Backups: `real_sources.pre-d072-ligatures-20261220.sqlite`, `interference.pre-d072-ligatures-20261220.sqlite`, `concept_graph.pre-d072-20261220.html`.

## Next recommended actions
1. Owner: run `data/retrieval/highlights/zotero-sync-highlights-20261220-212907.js` in Zotero (Tools > Developer > Run JavaScript, async). Then read it back with `python -m corpus.quote_highlights verify` against that plan: 1,023 present, 0 waiting for removal.
2. Merge PR #43.
3. Delete `data/d072-dryrun/` in the worktree (about 300 MB).
