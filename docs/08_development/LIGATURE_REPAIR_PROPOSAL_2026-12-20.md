# Proposal: repair a PDF text layer that drops ligature letters (D-072)

- Status: **Approved** by the owner, 2026-12-20: option A, keeping the document identity, with the restored letters treated as a correction of the existing quotes (see "Owner's decisions" at the end). Not yet built; nothing in the store, Zotero or the PDFs has been changed.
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
