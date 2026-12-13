# Anki claim and source evidence review plan

Status: design proposal for owner and lead review, 2026-11-27. This document does not change confirmed requirements or authorize edits to Anki. It builds on D-012 (Anki scheduling authority), D-017 (local-only extraction), D-018 (candidate concept map) and D-020 (reviewed source additions).

## Current position

- The private Frameworks deck review accounts for 23 of 23 cards in an authorized read-only Anki copy. It found supported ideas, wording to revise, a duplicate, author-name errors and statements needing a better source. Its PDF locators are leads, not publication-ready quotations.
- The local Docling database currently has 12 source/extraction records and 2,451 elements. All 2,451 elements remain `unreviewed`. A paper added after the card report supplies a new primary funds-of-identity lead, so that report must be revisited before final disposition.
- The separate concept graph links candidate term mentions to extraction elements and PDF pages. `MENTIONS` never implies `SUPPORTS`. The graph has no reviewed claim edges, card verdicts or generated posts.
- The earlier Zotero inventory lists some relevant PDF-bearing records not present in the 12-source extraction database, including cultural-capital, deficit-thinking and cultural-competence leads. Some books have duplicate bibliographic records or no local PDF. These are acquisition and ingestion candidates, not automatically missing evidence.

## What the app must decide

Treat each card as one or more **atomic claims**. A card's question and answer may combine a definition, attribution, date, scope and pedagogical inference; one supporting passage cannot validate all of them. Store the unchanged Anki note/card identifier and content fingerprint in an ignored local review store. Do not copy review history or alter scheduling.

For each atomic claim, record one of:

| State | Meaning | User-facing wording |
| --- | --- | --- |
| `supported` | Reviewer checked the original source and the passage supports this precise formulation. | “Supported by reviewed source” with source and page. |
| `qualified` | Main idea has support but the wording, scope, attribution or date needs correction. | Show the qualification and suggested edit. |
| `contradicted` | A reviewed source directly conflicts with the claim. | Show both formulations and the conflict; do not silently choose. |
| `insufficient` | Relevant sources were checked but do not establish the claim. | “Support not established in the reviewed sources.” |
| `unreviewed` | No original passage has been checked for this claim. | “Not yet verified.” |

An extraction text match, a missing term, an external entity ID, and an absent ingested source cannot produce a `supported` or `contradicted` verdict. “No match in this database” is a retrieval result, never proof that the claim is false. Multiple reviewed sources may disagree; retain each evidence relation and leave the claim contested until the reviewer resolves it.

## Local data contract

Use an ignored, local review database separate from the rebuildable concept graph and the source extraction database. The source database remains read-only during review. Minimum records:

1. `CardSnapshot`: Anki profile/deck scope, note ID, card ID if relevant, note type, content fingerprint, capture time. Keep raw card text only in local private storage if needed for the review UI.
2. `Claim`: atomic wording, card snapshot, claim type (definition, attribution, date, causal/generalization, quotation, application), reviewer, status and revision. A card can have several claims.
3. `EvidenceCandidate`: Zotero library/item/attachment identity, document hash, extraction ID, element ID, local PDF page, retrieval method/version and rank. A candidate is not a support edge.
4. `EvidenceReview`: claim ID, candidate ID, stance (`supports`, `qualifies`, `contradicts`, `irrelevant`), exact checked page/span or locator, source edition, whether original PDF was visually checked, reviewer, timestamp and rationale. Distinguish source quotation, Docling extraction, paraphrase and reviewer inference. Do not treat OCR text as verified quotation.
5. `ClaimDisposition`: reviewer-approved claim state, explanation, source set, proposed card edit and approval status. Keep a history of changes; never overwrite the original card or source relationship.

Keys must include source document and extraction versions. If a PDF hash, extraction settings, element locator or card fingerprint changes, mark dependent reviews **stale** for recheck. Keep source text in the existing local database or original PDF; store references and short reviewer notes in the review store, avoiding unnecessary duplication. A backup/export policy for this private store needs an owner decision before enabling it.

## Review workflow

1. **Inventory.** Read an authorized Anki snapshot; enumerate 23 cards and split their answers into explicit, reviewable claims. Compare card fingerprints with the prior private report to identify edits since that review.
2. **Retrieve.** Search local Docling text and candidate graph by names, concepts, aliases and key phrases. Rank passages using exact terms, source identity and PDF proximity; expose why each was retrieved. Also show the sources in Zotero that are not yet ingested. Never interpret ranking as evidentiary confidence.
3. **Check the original.** Open the Zotero PDF at the local page. The reviewer verifies extraction, edition, attribution, quoted wording, context and whether the passage actually supports, narrows or conflicts with each atomic claim. OCR and table/figure passages require heightened visual checking.
4. **Decide.** Save the evidence relation and a review state with a rationale. Show the card's combined state as its weakest unresolved material claim; never label a whole card supported because one sentence matched.
5. **Act.** Produce a private proposed correction, duplicate consolidation or source request. Anki edits require a separate approved action and readback. Anki remains the scheduler. Feed posts may be drafted only from reviewed claims, clearly labeling quotation, paraphrase, inference and generated explanation; publication remains a separate review gate.

## When to add or ingest sources

First check whether the needed work is already in Zotero, whether a local PDF is attached, whether the same edition is already represented under another key, and whether the database has already ingested it. Prefer a better reading of an existing primary source over accumulating loosely related papers.

| Finding | Next action |
| --- | --- |
| Relevant PDF already in Zotero but absent from extraction DB | Review identity, rights, hash and D-017 scope; prepare a manifest and ingest locally only when within approved scope. |
| Bibliographic record exists but no usable local full text | Seek a lawful accessible copy or another primary source; record the gap. Do not infer support from abstract/metadata. |
| Claim needs an original attribution/date or crosses several professions | Search primary bibliographic metadata, verify the work and edition, check duplicates, then propose an owner-selected Zotero addition under D-020. Ingest only under an applicable local-source authorization. |
| Reviewed passage supports a narrower statement | Correct the card proposal; adding more sources is optional unless the broader wording is essential. |
| Sources genuinely disagree | Preserve both positions, scope and editions; expose the disagreement to the learner instead of presenting a false consensus. |

Immediate candidates are the already recorded Zotero PDFs for cultural capital and deficit thinking, plus a more suitable source for the cross-profession cultural-competence claim. The newly ingested primary funds-of-identity paper should be checked before seeking another source on that topic. The prior review's unsupported 1983 superlative and author attributions require original-source checks; a term hit in an adjacent chapter is insufficient.

## Efficient first slice and acceptance checks

Build a **private, read-only evidence workbench** before a feed-post generator. Reuse `source_ingest` identities and the concept graph's locator query; add claim-specific retrieval over Docling text without changing its schema. Start with a small representative set: a straightforward definition, an overbroad claim, a wrong attribution and a source gap. The workbench should show the card claim, candidate passage, original-PDF locator, extraction warning, source metadata and review actions side by side. Use no external AI service on source or card text under the current policy.

Acceptance checks for this first slice:

- Every one of the 23 cards is inventoried; every material assertion has a separate claim or an explicit “not yet decomposed” state.
- A synthetic phrase match cannot change a claim from `unreviewed` to `supported`; only a recorded original-source review can.
- A missing local extraction is shown separately from a missing Zotero record and from insufficient source support.
- Card/source version changes make dependent reviews stale; duplicate retrieval and repeated import do not duplicate evidence records.
- A reviewed contradiction or qualification displays the conflicting passage and precise source locator; no unsupported quote or printed-page number is invented.
- The tool can generate a private review summary and proposed edits without writing Anki, Zotero, the source DB or a public post.
- Synthetic tests cover these rules. A real-deck smoke check records counts and locators only in the shared handoff; private content stays in ignored local files.

After this slice, measure retrieval precision on a small reviewer-labeled claim/passage set and time spent per card. Those measurements determine whether better search (full-text index, aliases, reranking or model-assisted candidate selection) is warranted. No retrieval model may turn candidates into verdicts. A post generator should be considered only after the claim review store and human approval path work on the deck.

## Decisions still open

The owner/lead must settle the scope and retention of the private review store, whether and when proposed card edits may be applied to Anki, which additional sources qualify for D-017 ingestion, and the publication gate for source-grounded posts. The exact first user-usable release coverage, Android behavior, Anki integration mechanism and external processing remain open. This plan is evidence for those decisions, not their approval.
