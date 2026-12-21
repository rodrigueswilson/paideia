# Handoff: H-7e4c19b2-ligature-repair-proposal
- Agent/session: Claude Code, 2026-12-20 (worktree `admiring-morse-0f0e7b`, branch `claude/ligature-repair-proposal`)
- Recipient: owner
- Task IDs: T-7e4c19b2-5a83-4d6f-9b21-c0f8e3a7d514
- Base and resulting revision: `0e74973` (main) → this branch
- Status: proposal written; **awaiting the owner's decision**. Not in the decision log.

## Work completed
- Found why "The language that has a more restrictive grammar…" is stored as "he language…" (`subset`, `superset`). In `L7KZL5K8`, Minion Pro's `ToUnicode` maps each ligature glyph (`T_h`, `f_i`, `f_l`, `f_f`, `f_f_i`, `f_t`) to its last letter. Docling and every later step read that text faithfully.
- Checked all 44 source PDFs, font by font. Only `L7KZL5K8` has wrong ligature maps.
- Tested a repair on a scratchpad copy: map entries added from the font's own glyph names. The pages render pixel-identical, and the text differs only by the restored letters, in pdfium and in Docling alike.
- Wrote `docs/08_development/LIGATURE_REPAIR_PROPOSAL_2026-12-20.md`, with options A to D and three decisions for the owner.

## Files changed
- `docs/08_development/LIGATURE_REPAIR_PROPOSAL_2026-12-20.md` (new)
- `collaboration/tasks/T-7e4c19b2-5a83-4d6f-9b21-c0f8e3a7d514.md`, this handoff

## Checks actually performed and results
- Read the store (`mode=ro`) for the quote, its unit and node text, and counts for the source: 282 nodes, 72 units, 21 definitions (11 visibly damaged, no decisions), 109 evidence rows and 336 proposals.
- Read the PDF's font dictionaries (`/Encoding /Differences`, `/ToUnicode`, `/CharSet`) with pypdf 7.1.1, and its character boxes with pdfium.
- Font scan of every source PDF found through the Zotero local API (read-only):
  - 39 have no ligature glyphs.
  - 2 have correct maps.
  - 2 have no map entries for their ligatures, so readers fall back to the glyph names, which are right.
  - 1 is wrong: `L7KZL5K8`.
- The repaired copy:
  - 28 of 28 pages render identically at 1.5×, with equal page sizes.
  - pdfium text: only insertions (162 T, 204 f, 20 ff).
  - Docling 2.154.0 with the stored settings: the same 247 text items and the same 4 tables, and only those insertions.
  - Docling's run on the original reproduces the stored node texts.
- No write to the store, Zotero or any PDF. The scripts and copies are in the session scratchpad only, so they will not last.

## Unresolved issues / feedback IDs
- The migration that option A needs is not written. D-071's `unit_migration` assumes node text never changes.
- Zotero's own full text and the stored highlight texts for this source keep the gaps unless the owner chooses B, or the highlight plan updates the texts.

## Next recommended actions
The owner chooses an option. If it is A or B: claim a task for the ingest check, the repair step and the span migration, record D-072 in the decision log, and dry-run the migration on a store copy, as for D-071.
