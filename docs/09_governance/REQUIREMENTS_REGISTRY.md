# Requirements registry
C = owner-confirmed direction; P = proposed design; R = research/decision pending. All acceptance evidence is pending.

| ID | Status | Requirement | Verification target |
|---|---|---|---|
| REQ-01 | C | Personal self-education, name Paideia | Charter review |
| REQ-02 | C | Windows host and Android phone/tablet | Actual device tests |
| REQ-03 | C | Zotero sources and Obsidian notes/Kindle imports | Connector fixtures |
| REQ-04 | C | Document extraction/storage and educational processing | Import-to-object test |
| REQ-05 | C | Anki cards/decks and review integration or reuse | Scheduling authority experiment |
| REQ-06 | C | Mixed learning feed and category/time-based sessions | Session test |
| REQ-07 | C | Language posts and Duolingo-like principles research | Language pilot review |
| REQ-08 | C | Learning event and card data collection | Event integrity test |
| REQ-09 | C | Diagrams and knowledge graph capability, Neo4j candidate | Graph proof of concept |
| REQ-10 | C | Reuse Research MCP and suitable open source | Inventory and license review |
| REQ-11 | C | Multi-agent documentation and feedback | Feedback round trip |
| REQ-12 | P | Offline-first study and synchronization | Host-off and reconnect tests |
| REQ-13 | P | Source provenance, quality gates and safe renderers | Citation/validation tests |
| REQ-14 | P | Local-first, API-first modular architecture | Architecture review |
| REQ-15 | P | Distinguish memory scheduling and pedagogical recommendation | Engine tests |
| REQ-16 | P | German and philosophy pilots | Pilot acceptance |
| REQ-17 | P | Learning effectiveness evaluation beyond engagement | Evaluation protocol |
| REQ-18 | R | Final framework, database, licensing and Anki authority | Decision records |

Traceability: REQ-01 charter; 02/12/14 architecture; 03/05 integrations; 04/06/07/09/15 learning environment and domain model; 08 domain model; 10 reuse policy; 11 collaboration protocol; 13/17 evaluation; 16 language framework and MVP; 18 open questions. Add test IDs after implementation.

## Owner-approved planning constraints, 2026-11-25

- D-011: A synthetic PDF loop is a technical pilot. It does not satisfy the confirmed requirements by itself. A first user-usable release requires a separately approved coverage matrix and acceptance gates. Relevant: REQ-02 through REQ-09, especially REQ-02/03/05/07/09.
- D-012: Anki is the sole grader of Anki-owned cards until disposable-profile tests and a new authority decision. This leaves the integration mechanism open. Relevant: REQ-05/08/15/18.
- D-013: The technical pilot uses synthetic data only. Real learner events or private source material require a later owner-approved data policy and scope. Relevant: REQ-03/04/08/12/13.

These constraints do not change C/P/R classifications or count as acceptance evidence. Proposed milestone coverage remains in `docs/08_development/PHASE0_PILOT_CONTRACTS_DRAFT.md` for later owner review.

## Bounded book-chapter tool authorization, 2026-11-26

D-016 permits a review-gated local chapter planner and Zotero reference/attachment tool for REQ-03/04, using existing pinned PDF code for REQ-10 and explicit provenance/review checks for proposed REQ-13. Synthetic tests and read-only book checks do not satisfy the broader acceptance evidence for these requirements. D-013's Paideia real-source ingestion boundary remains in force.

## Local-only real-source extraction approval, 2026-11-26

D-017 supplies a bounded real-source data policy and scope for a separate Docling ingestion pilot (REQ-03/04/10/13). It does not change the synthetic D-014 learning loop, authorize real learner events under REQ-08, or satisfy the broader acceptance evidence. Citation and layout validation remain pending.

## Concept-to-evidence graph proof, 2026-11-26

D-018 allows a local, candidate-only graph projection of the D-017 source group for REQ-04/09 and prepares review-gated feed-post design for REQ-06. It does not establish claim support, publish posts/cards, validate general NER, select Neo4j under REQ-18, or satisfy acceptance evidence for those requirements.

## Scholarly discovery proof, 2026-11-26

D-019 permits a bounded read-only public-metadata discovery route for REQ-03/04/09/10/13. It does not approve a new API dependency, bulk harvesting, automatic Zotero import, source-content transfer, or claim/post/card generation. The exact primary-source lead and provider limitations are recorded in `docs/08_development/SCHOLARLY_DISCOVERY_PILOT.md`.

## Reviewed Zotero paper additions, 2026-11-26

D-020 permits review-gated Zotero journal-article references and local PDF attachments for owner-selected papers (REQ-03/04/10/13). The first article's citation and attachment were verified by readback, then extracted under D-017 and projected as candidate mentions under D-018. This does not count as source-content validation, verified claim support, or acceptance evidence for the full requirements. See `docs/08_development/PAPER_IMPORT_PILOT.md`.

## Private editorial authority, 2026-11-27

D-023 defines the reviewed-claim path into the private study feed (REQ-04/06/13). D-024 assigns editorial responsibility to the agent and records the review and decision requirements (REQ-11/13). The agent may approve eligible private revisions after checking the exact wording and original pages. The feed handoff verifies the revision and citations after approval. See `docs/08_development/STUDY_POST_WORKFLOW.md`.

D-025 exposes approved, current posts and original page citations in the local reader and provides browser-local recall practice (REQ-04/06/13). See `docs/08_development/PRIVATE_FRAMEWORKS_READER.md`.

D-026 uses current reviewed claim IDs to connect concepts, supporting PDF pages, approved posts and Anki card records in a browsable private graph (REQ-04/05/06/09/13). See `docs/08_development/FRAMEWORKS_KNOWLEDGE_GRAPH.md`.

D-027 uses those reviewed concept profiles in private study posts and proposed Anki edits, with page citations and distinct labels for sourced examples, illustrative examples, and bilingual classroom suggestions (REQ-04/05/06/13).

D-028 to D-032 record the owner decisions on the extraction pipeline redesign (`docs/08_development/EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md`). D-029 approves phase 2, span-first extraction with independent checks, as implementation evidence for REQ-04/09/13/14; D-028 keeps extraction local (REQ-12). No requirement changes status.

D-036 and D-037 change how Zotero writes are authorized, not what may be written (REQ-03/10/13). D-037 sends owner-approved, metadata-only references through the Zotero Web API with duplicate checks and readback; PDFs stay local under D-020. This is implementation evidence for REQ-03 connectors and REQ-13 provenance gates. No requirement changes status. See `docs/08_development/PAPER_IMPORT_PILOT.md`.

D-038 lets a verified OCLC number identify a book or chapter that has no DOI or ISBN. It widens which references can be imported, not what may be written; duplicate checks, approval and readback still apply (REQ-03/13). No requirement changes status.

D-039 lets a reporter citation identify a court case, and an official government https URL identify a report with no other identifier. Like D-038 it widens which references can be imported, not what may be written (REQ-03/13). No requirement changes status.

## Ontology and graph reuse decisions, 2026-12-12

D-040 to D-045 follow the [ontology and graph research report](../06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md). The owner delegated them to the agent. D-040 sets a standards mapping rule for the future concept, claim and relation tables (REQ-09/13/14). D-041 approves a fictional-data experiment with test-only libraries (REQ-09/10/13). D-042 fixes relation types and their evidence rules (REQ-09/13). D-043 keeps OpenAlex within its free allowance (REQ-03/10). D-044 sets a provisional graph-engine threshold (REQ-09/14/18). D-045 leaves REQ-09 and D-005 unchanged. No requirement changes status.

D-046 (owner) adds `causes` (efficient cause) and `for_the_sake_of` (final cause) to the D-042 relation types, with an explicit-span and attribution rule (REQ-09/13/16). No requirement changes status.

D-047 (owner) adds eight learning relations, adapted from the owner's LP2 project, for Objective, LearningObject and review records (REQ-05/06/08/09). No requirement changes status.

D-057 adds a bounded local pilot for exact source claim revisions, concept reconciliation, and separate source, graph, reader, and Anki readiness (REQ-04/05/06/09/11/13). It preserves the D-022 approval gate and the D-023/D-024 editorial gates. See `docs/08_development/SOURCE_CLAIM_WORKFLOW.md`.

## Bounded real-data trial, 2026-11-28

D-048 authorizes one isolated local PDF trial with minimal Paideia-native events. It provides implementation and verification evidence toward REQ-04/06/08 and a source-copy experiment toward REQ-03; it does not establish a Zotero connector, Anki integration, Android support or a first user-usable release. The source-specific consent, local-only processing, 30-day deletion default, backup/restore and no-external-processing boundary are the trial constraints for REQ-13. C/P/R classifications remain unchanged.

D-049 authorizes a separate read-only feed projection of existing approved Frameworks posts, reviewed claims and current concepts. It provides presentation evidence toward REQ-06 and a bounded relation view toward REQ-09. The source service keeps authority and provenance for REQ-03/13; no new learner events or Anki reviews are collected under this feed. It does not close any confirmed requirement or change its status.

The owner subsequently authorized Anki cards in that existing feed and embedded review through AnkiConnect. The exact `Culture and Immigration::Frameworks` deck was read live. D-051's reveal and rating path provides partial implementation evidence toward REQ-05/06/08/13 while retaining D-012's Anki grading authority. A synthetic rating in an isolated Anki profile was confirmed through Anki's review history. This does not close REQ-05 or establish full Anki card feature parity.

D-052 supersedes the selected-deck limit for the feed: every card in every deck of the active Anki profile is reachable through paged AnkiConnect reads, regardless of due state. A live snapshot contained 152 unique cards across 12 decks and the browser displayed all 152 after scrolling. This extends partial REQ-05/06 evidence, while REQ-08 ratings remain restricted to choices Anki currently offers. D-012 scheduling authority and REQ-13 local-data boundary are unchanged; this does not establish full Anki feature parity or close a requirement.

D-053 adds constrained rendering of common card structure and locally referenced media. This extends partial REQ-05/06 presentation evidence and gives REQ-13 a synthetic sanitization and media-access check. It does not establish arbitrary template or add-on parity, and no requirement status changes.

D-054 adds paged Anki-authoritative search across the active profile, with exact deck and card-state controls. A live query found four matches outside the first feed page. This adds partial REQ-05/06 navigation evidence and retains the REQ-13 local, read-only boundary. The mixed Frameworks search still filters loaded feed items; no requirement closes.

D-055 adds AnkiConnect-mediated suspend/resume, flags 0–7 and a constrained latest-action undo. This extends partial REQ-05/08 interaction evidence and retains D-012/REQ-18 Anki collection authority. Synthetic request tests and live read-only browser checks passed; a disposable-profile native transaction test remains pending because Anki reported `editorConflict` on profile switch. Bury and full reviewer parity remain open. No requirement closes.

D-056 adds Study now from AnkiConnect's native current queue while leaving every deck and card accessible in Browse. A disposable-profile browser run verified queue advance after a native rating and restoration after Anki Undo. This adds partial REQ-05/06/08 evidence without changing D-012 or closing a requirement. The live profile was inspected read-only.

## cmi5 courses and the local LRS, 2026-12-19

D-058 (owner) adds a reusable cmi5 module with a local xAPI LRS to the loopback app (REQ-06/08/10/14). Fraction Quest, copied from LP2 as internal reuse, is the first course. The module records real learner events for cmi5 courses only, on this computer. D-059 (owner) sets how guided multi-step problems are assessed (REQ-08/15/17). No requirement changes status.

## Games and game posts, 2026-12-19

D-060 (owner) adds a Games section and game posts to a feed page (REQ-06). Each game post is one cmi5 AU, one problem solved one way, assessed under D-059. Game posts are the owner's own material and carry no source claims, so the D-023/D-024 claim workflow does not apply to them. No status change: REQ-06's mixed feed is still open in PR #14, which can take the game posts from `GET /api/feed`.

D-066 (owner) makes reviewed printed page labels a standard step of every PDF import (REQ-03/13). `plan-folios` accepts margin-confirmed folios automatically and flags the rest; `paper_import` and `attach_pdf` upload a labelled copy, and `source_ingest ingest` refuses a source without a reviewed plan unless `--without-folios` is given. Synthetic tests cover the rule and the three gates. Its 2026-12-19 addenda put the same gate on `corpus build` and `corpus import-ingest` and make ingest and `corpus build` create and auto-review missing plans themselves, with synthetic tests. No status change.
