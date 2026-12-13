# Source claim workflow

Review the exact wording, qualifiers, each evidence span, and each named attribution against the original pages. Retain a chapter's reported references as such. A primary work needs its own verified evidence before Paideia can cite it as direct support. Keep the packet, selection, source files, approval digest, and registry under the ignored local `data/` tree.

Select only reviewed packet entries. For each entry, supply a stable chapter-local key, review status, rationale, and reviewed concept IDs. Link an equivalent legacy claim only after checking its wording, scope, and concept. Keep separate claims when their qualifiers or coverage differ. A single claim may cite multiple exact page and extraction locators.

Run `python -m anki_evidence.source_claims --help` for the required plan inputs. Generate the plan digest, review the plan inputs and exact source pages, and rerun with `--approve DIGEST --reviewer REVIEWER` to admit the chosen claims. The admission verifies source and attachment identities, original and split PDF hashes, page coordinates, anchors, and the completed Docling extraction. If wording or evidence changes, review the new digest. Use `Registry.history(claim_id)` to inspect prior revisions and decisions.

Point the local private reader configuration's `source_claims` field to the registry. The graph can project source claims independently of Anki. Qualified and contradicted claims keep their reviewed-page links and show their status. An eligible post records the exact supported revision and still requires D-023/D-024 editorial approval. A stale replacement goes to review and suppresses its predecessor. Historical claim revisions stay available in the registry.

Run `python -m book_chapters.workflow check-projection --config CONFIG --stage source` and repeat for `graph` and `reader`. The reader check reports dependent posts needing review. Pass `--expect-post REVISION` in that check when verifying an editorial release. Use `python -m paideia_pilot.expansion_handoff --help` for the independent `--check-only` Anki scope check. A live handoff requires D-022 approval of the exact batch and a fresh rehearsal against the current collection. Only the matched proposals are rebound.

The Chapter 4 admission selected three source claims and preserved the other reviewed records for later admission. Cross-page evidence is supported at admission. Automatic continuation detection and attribution reassessment belong to a separate extraction evaluation.

For a book with reviewed chapter splits, generate an exact packet and admission digest per chapter in contents order. Record the original byline, the approved extraction identity, pages with admitted evidence, material outside the review, and every considered claim withheld with its reason. Use approved concept IDs when the chapter supports the same concept. Preserve source-specific definitions and the role of each reported citation in the editorial rationale. The presence of a citation on a source page verifies its location. Verifying its role requires comparing it with the claim and the surrounding sentences.

## Passage-constrained extraction and separate attribution

Use the offline passage review command on an ordered, approved local original-page group inventory. Each group has an ID, heading, and numbered segments with original PDF page, printed page, and excerpt. The command saves the input and protocol hashes and records each draft attempt under ignored data.

```text
python -m book_chapters.passage_review --groups <local group JSON> --out <local run directory> --model <local model snapshot>
python -m book_chapters.passage_review_view --groups <local group JSON> --run <local run directory> --out <local worksheet HTML>
```

The draft stage retries a malformed response once. The decoder only permits offered passage IDs and can report missing support. Resuming the same directory uses completed outcomes and keeps prior attempts. Once a passage is selected, the exact wording and selection are hashed. A separate pass proposes an attribution from original sentences, including nearby context and page transitions when present. The worksheet shows both decisions for review. Verify quotation provenance, claim scope and citation role before building an admission packet.

The tenth-edition evaluation used the same 95 groups as the previous retry, with 25 frozen editorial targets. The workflow improved parsing from 56 to 95 responses and recorded 92 passage-bound drafts. Full proposition and qualifier matches decreased from one to zero out of 25, and correct attribution across the nine common overlapping targets decreased from six to three. The source and qualifier checks remain editorial gates. See the experiment handoff H-b0381506-d2f6-4ff0-9643-2fea5a0f3c35.

The optional `--evidence-first` mode ranks original passages by topic before offering a bounded choice. It carries literal qualification cues into a short drafting prompt, uses the same parser and retry, and offers each potential reference with its own sentence and adjoining context. The revised method is available for local evaluation. A 10-target fresh reserve test improved complete locator coverage from four to seven and attribution on frozen wording from eight to nine. It did not improve strict qualifier preservation. The default remains the existing workflow.

For routine review, start with the local extraction database and active claim registry. Use extraction elements and stable locator IDs to find candidate evidence, prior wording, concepts and reported references. Use the original page for ambiguous citation attachment, extraction discrepancies, cross-page relationships and layout-dependent evidence. The held-out comparison resolved all 25 target records through the database. In two cases the exact editorial comparison needed citation-role or citation-set detail beyond the stored attribution field.

SQLite review windows repair line-wrapped words on each page before sentences are segmented. The raw text and reviewed folio remain in the database. The repair preserves explicit hard hyphens, numerical ranges, and recognized compounds. An ambiguous ASCII line-end hyphen can still require checking the original page. The 25-case benchmark recovered 21 normalized passage menus from the prior PDF form; the other four differ only where the repair retained compound hyphens. The same-method 10-case reserve kept its previous qualifier and attribution scores.

The optional `--qualifier-first` mode extracts short qualifier spans before drafting and checks each against the selected source. The local worksheet shows accepted spans and their literal reuse in the draft. The prior ranked mode remains the baseline. In the tenth-edition 25-case comparison, the extraction variant returned drafts in 13 cases and achieved no strict qualifier matches. The variant remains experimental. Exact copied phrases can still belong to neighboring propositions.
