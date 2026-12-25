# Decision log
| ID | State | Decision / rationale |
|---|---|---|
| D-001 | Confirmed | Paideia — Personal Learning System; self-education |
| D-002 | Confirmed | Independent project on owner's G drive; Windows and Android phone/tablet |
| D-003 | Confirmed | Kindle via existing Obsidian import; Zotero and Anki existing; reuse Research MCP |
| D-004 | Confirmed | Investigate open-source reuse including Anki; independent agent feedback |
| D-005 | Proposed | Local-first API and SQLite initial store, Neo4j later |
| D-006 | Proposed | Anki authority preserved until integration/migration experiment |
| D-007 | Proposed | Responsive UI first; native framework after comparative test |
| D-008 | Proposed | German and philosophy pilots, bounded vertical slice |
| D-009 | Proposed | Read-only discovery, sanitized reviews, owner approval gates |
| D-010 | Proposed | File-based agent collaboration with Git branches and immutable findings |
| D-011 | Confirmed | Synthetic PDF loop is a technical pilot, not completion of confirmed requirements; first user-usable release is defined separately |
| D-012 | Confirmed | Anki-owned cards are graded only in Anki pending disposable-profile tests and a separate authority decision |
| D-013 | Confirmed | Technical pilot uses synthetic data only until a real learner-data policy is approved |
| D-014 | Confirmed | Approve bounded implementation of the synthetic PDF-to-question-to-answer technical pilot |
| D-015 | Confirmed | Use local Git and publish a sanitized public GitHub repository |
| D-016 | Confirmed | Build a bounded, review-gated local book chapter splitting and Zotero reference tool; synthetic validation before any new production book write |
| D-017 | Confirmed | Approve a local-only first-group real-source Docling ingestion pilot with explicit retention and no external processing or automatic backup |
| D-018 | Confirmed | Start a bounded local concept-to-evidence graph proof on the approved source group; external matches and posts remain review-gated |
| D-019 | Confirmed | Build a bounded read-only scholarly metadata discovery pilot using available API credentials without copying secrets or importing full text |
| D-020 | Confirmed | Allow reviewed Zotero paper references and local attachments for owner-selected sources; add the supplied funds-of-identity article and ingest it under the local-only policy |
| D-021 | Confirmed | Discover and ingest sources as needed for Paideia and build the evidence review queue |
| D-022 | Confirmed | Build a reusable Anki edit workflow with rehearsal, per-batch approval, schedule and history checks, and scoped claim queueing |
| D-023 | Confirmed | Build a private study post workflow from reviewed claims with page citations and editorial approval before feed eligibility |
| D-024 | Confirmed | Delegate editorial decisions for private study posts to the agent under the D-023 review workflow |
| D-025 | Confirmed | Connect the approved private feed to a local reading and recall view in Paideia |
| D-026 | Confirmed | Build a browsable private Frameworks graph around reviewed claim IDs |
| D-027 | Confirmed | Use reviewed Frameworks concept profiles in private posts and proposed Anki edits |
| D-028 | Confirmed | Extraction model: a larger local model chosen by held-out score; no external processing |
| D-029 | Confirmed | Approve phase 2 of the extraction redesign (span-first extraction and checks); later phases approved one at a time |
| D-030 | Confirmed | Authorize REUSE_POLICY review of the redesign components; build the review screen in the existing loopback app |
| D-031 | Confirmed | Migrate existing claims and posts by import with their hashes and history; do not rebuild them |
| D-032 | Confirmed | Claude Code leads the extraction redesign; main's decision numbering is canonical and other branches renumber before merging |
| D-033 | Confirmed | Accept phase 2 of the extraction redesign; `qwen3:14b` is the local drafter; the support shortfall (0.978 against 1.000) is accepted as no meaningful drop |
| D-034 | Confirmed | Agent sessions may read owner-selected source passages in-session for annotation, evaluation and editorial review; pipeline stages stay local; agent-written references need an owner spot-check before they decide a model choice |
| D-035 | Confirmed | Bounded hosted-model comparison (D-028 option b): a Claude Code agent drafts claims for the annotated paragraphs and one chapter of the trial textbook; the drafter changes only by a later decision |
| D-036 | Confirmed | Zotero trusts Paideia's local writers by default through one standing "Always Allow" grant; per-write D-020 checks still apply |
| D-037 | Confirmed | Metadata-only Zotero references are written through the Zotero Web API with the owner's key, so no prompt is needed; PDFs stay on the local route |
| D-038 | Confirmed | `reference_import` accepts a verified OCLC number for book and chapter records that have no DOI or ISBN |
| D-039 | Confirmed | `reference_import` accepts court cases identified by their reporter citation, and government reports identified by their official https URL |
| D-040 | Confirmed | Phase 3–4 concept, claim and relation tables keep Paideia IDs primary and map to SKOS, Web Annotation selectors, PROV-O and CiTO-style relation types for export; no dependency adopted |
| D-041 | Confirmed | Approve the synthetic ontology/graph experiment as a bounded task: fictional data only, LinkML, RDFLib, pySHACL and pyoxigraph in a test-only environment after REUSE_POLICY checks |
| D-042 | Confirmed | Relation types are supports, contradicts, qualifies, implies, prerequisite_of, historically_influenced and associated_with, each with a stated evidence rule; machine-proposed relations stay candidates until a decision row exists |
| D-043 | Confirmed | OpenAlex stays a D-019 resolver within its free daily allowance; confirm and record its per-call cost before the next live use; no paid plan without the owner |
| D-044 | Confirmed | Provisional graph-engine threshold: reopen engine evaluation only if a measured SQLite query or required algorithm fails the stated bar; evaluate embedded engines before any server |
| D-045 | Confirmed | REQ-09 stays as written (Neo4j remains a candidate) and D-005 stays proposed; D-044 governs when the candidate is evaluated |
| D-046 | Confirmed | Add `causes` (efficient cause) and `for_the_sake_of` (final cause) to the D-042 relation types, as attributed assertions that need an explicit source span |
| D-047 | Confirmed | Add eight learning relations adapted from LP2 (contributes_to, criterion_for, evidence_for, practises, rehearses, addresses, concerns, responds_to) for Objective, LearningObject and review records; `for_the_sake_of` stays a source-attributed relation |
| D-048 | Confirmed | Authorize one isolated local real-data PDF trial under the 2026-11-28 bounded data policy and implementation scope |
| D-049 | Confirmed | Show existing approved posts, reviewed claims and concepts together in a read-only local feed |
| D-050 | Confirmed | Add a bounded Anki card view to the existing local feed; Anki remains the grader |
| D-051 | Confirmed | Embed answer reveal and Anki-native ratings in the local feed through AnkiConnect |
| D-052 | Confirmed | Read all decks and all cards in the active Anki profile through the local feed |
| D-053 | Confirmed | Display supported Anki card structure and local media through a constrained feed renderer |
| D-054 | Confirmed | Search all Anki cards and filter by exact deck or card state in the local feed |
| D-055 | Confirmed | Let the local feed request Anki suspend/resume, flags and the latest collection undo through AnkiConnect; bury stays in Anki |
| D-056 | Confirmed | Add a Study now view that shows Anki's native current queue through AnkiConnect; Anki stays scheduler and grader |
| D-057 | Confirmed | Pilot source-first claim revisions in the private Frameworks graph and reader, with an independently scoped Anki handoff |
| D-058 | Confirmed | Paideia's app gets a reusable cmi5 module: a local xAPI LRS and cmi5 launch on the loopback server, stored in SQLite under ignored `data/`. Fraction Quest is its first course: LP2's game is copied in and only its reporting layer changes |
| D-059 | Confirmed | Assessing a guided multi-step problem: the game checks every answer. The record is unaided first-try success per question, with tries and hints seen. Stage and set results are counts of unaided first-try answers. Game points are kept beside them, not as the assessment. moveOn is Completed; no pass/fail or mastery claim. Records stay local until deleted |
| D-060 | Confirmed | cmi5 games get a Games section, and each stage of a game (one problem solved one way) is a game post in a new feed page, played inside the post; game posts are a post type of their own, outside the D-023 claim workflow |
| D-061 | Confirmed | Retrieval phases R0 and R1 |
| D-062 | Confirmed | Local embedding and reranking models |
| D-063 | Confirmed | Separate CUDA environment for retrieval models |
| D-064 | Confirmed | R5 read-only agent interface over the retrieval store |
| D-065 | Confirmed | R3 concept candidates (phase 3 of the extraction redesign, first part) |
| D-066 | Confirmed | Every PDF that goes into Zotero or the source store carries reviewed printed page labels: `plan-folios` accepts only margin-confirmed folios and flags the rest for review; `paper_import` and `attach_pdf` upload a labelled copy and `ingest` refuses an unreviewed source, unless `--without-folios` is given |
| D-067 | Confirmed | Bounded agent pilot for R3 concepts (D-028 option b): Claude Code agents list and define concepts in three named retrieval-store sources, extended on 2026-12-19 to ten more; code checks every quote; the method changes only by a later decision |
| D-068 | Confirmed | Concept review screen: a separate loopback server over the retrieval store (amends D-030's placement) that writes D-042 decisions on exact revisions; candidate rows are never changed |
| D-070 | Confirmed | A concept quote may run across a page break, leaving out the running header or footer between the pages, or (amended the same day) across a page join, leaving out the footnotes, sidebars or figures Docling read between a sentence's two parts; the owner may add a quote of their own as an `owner` candidate definition; highlight sync removes highlights whose quote was superseded |
| D-069 | Confirmed | Concept quotes get Zotero highlight annotations, purple when accepted and grey before review, written by a generated script the owner runs in Zotero's Run JavaScript window; the review screen and the concept graph link each quote to its highlight |
| D-073 | Confirmed | Paideia syncs the D-069 quote highlights itself, through Zotero's local API with the D-036 grant (`quote_highlights sync`: a dry run by default, `--apply` only at the owner's request); amends D-069's channel, not its scope |
| D-074 | Confirmed | An agent decides the open R3 concepts and their quotes on the review rules, recorded as reviewer `agent` with a rationale; only page-checked quotes are accepted; the owner's decisions are never overridden, and a later owner decision overrides the agent's; extended the same day to merge proposals |
| D-075 | Confirmed | Recorded concept merges are applied by resolving them from the decisions on every read, not by rewriting the candidate rows: each merge group has one kept concept (an accepted member, then the most-named keep, then more quotes), the others count as it; the review screen, the highlight labels and a reviewed-concepts export use it |

For future decisions record ID, status, date, approver, context, alternatives, evidence, consequence, affected requirements and superseded decision. Do not rewrite history.

## D-011 — technical pilot boundary
- Status/date/approver: Confirmed, 2026-11-25, owner.
- Context: The proposed PDF-to-question loop does not cover every confirmed integration, Android, language, or graph objective.
- Alternatives considered: Call the loop the first user-usable release; require all confirmed integration boundaries in the first loop; or name it a technical pilot with separate release coverage. The owner approved the third option.
- Evidence: Two review submissions, provisional synthesis, and the proposed coverage matrix; no product or device tests.
- Consequence: Pilot success cannot be reported as fulfillment of all confirmed requirements. A first user-usable release must receive its own scope and acceptance gates. This decision does not approve product implementation.
- Affected requirements: REQ-02 through REQ-09 and REQ-11, especially REQ-02/03/05/07/09.
- Superseded decision: None. This narrows interpretation of proposed D-008, which remains proposed.

## D-012 — interim Anki scheduling authority
- Status/date/approver: Confirmed, 2026-11-25, owner.
- Context: A mixed feed and card events risk duplicate grading while Anki integration and migration mechanisms remain unresolved.
- Alternatives considered: Paideia grades Anki-owned cards; immediate migration to a Paideia scheduler; or Anki alone grades Anki-owned cards pending tests. The owner approved the third option.
- Evidence: Review findings and existing integration specification; no Anki API, profile, or Android experiment yet.
- Consequence: Paideia must not grade an Anki-owned card in the technical pilot or any later workflow under this interim rule. Paideia-native questions may have their own events. Push/import mechanisms, mapping, migration, and any change of authority require separate evidence and decision.
- Affected requirements: REQ-05, REQ-08, REQ-15, REQ-18.
- Superseded decision: None. Refines proposed D-006 without approving a mechanism.

## D-013 — synthetic-only technical pilot
- Status/date/approver: Confirmed, 2026-11-25, owner.
- Context: Event collection is confirmed, while retention, deletion, backups, exports, and external-processing permissions are not yet approved for real learner data.
- Alternatives considered: Collect real data under an interim policy; or limit the technical pilot to synthetic data until a policy is approved. The owner approved the second option.
- Evidence: Review findings and the open privacy questions; no data audit or threat-model test.
- Consequence: Pilot fixtures and events must be synthetic. Real learner or private source data require a later owner-approved data policy and scope. This does not choose retention periods, backup destination, provider access, or deletion design.
- Affected requirements: REQ-03, REQ-04, REQ-08, REQ-12, REQ-13.
- Superseded decision: None. The broader privacy questions remain open.

## D-014 — bounded technical-pilot implementation scope
- Status/date/approver: Confirmed, 2026-11-25, owner.
- Context: Phase 0 prohibited product implementation without an approved scope change. The owner accepted the recommended synthetic technical pilot as the next implementation step.
- Alternatives considered: Continue documentation only; implement the full confirmed product scope immediately; or build one bounded synthetic PDF-to-question-to-answer loop. The owner approved the bounded loop.
- Evidence: D-011/012/013, review synthesis, draft pilot contracts and acceptance scenarios. No product test evidence yet.
- Consequence: Product code may be created for synthetic PDF import/extraction, passage and question approval, responsive session display, answer events and transparent next selection. Code should be small and measurable. No production collection connection, real learner data, Anki grading, general offline sync, graph database, or claim of a user-usable release is authorized. Candidate framework and dependency choices still require their own evidence.
- Affected requirements: REQ-04/06/08, with preparatory interfaces for REQ-02/03/05/13.
- Superseded decision: None; this is the explicit scope change required by the Phase 0 rule.

## D-015 — local Git and public GitHub repository
- Status/date/approver: Confirmed, 2026-11-25, owner.
- Context: The local repository had no commits; the owner requested local Git and a public GitHub repository.
- Alternatives considered: Remain local only; use a private remote; or publish a sanitized public remote. The owner approved the public remote.
- Evidence: Owner instruction and pre-publication file review. No repository publication is claimed by this decision record alone.
- Consequence: Commit and publish only reviewed nonprivate files. Keep local setup notes, credentials, databases and private source/learner material ignored. A public repository does not resolve the open source license decision.
- Affected requirements: REQ-10/11/18 and governance of all public project files.
- Superseded decision: None.

## D-075 — apply the recorded concept merges by resolving them from the decisions

- Status: Confirmed
- Date: 2026-12-24
- Decision owner: Owner ("Apply the recorded merges to the concepts"); the method was chosen by the agent and is
  stated here for the owner's check.
- Context: D-068 and D-074 recorded merge decisions only (128 merges after the D-074 run) and left applying them
  open. The candidate rows (`concepts`, `concept_definitions`, `concept_aliases`) are rebuilt whenever extraction runs
  again, and every decision is bound to their exact revisions (D-042). A merge written into those rows would be lost
  on the next rebuild and would change the revisions the decisions are bound to.
- Decision: `corpus.concept_merging` resolves the merges from the latest `concept_merge` decisions that still count,
  on every read, and writes nothing to the store.
  - Pairs decided `merge` join into groups; a chain is one group.
  - Each group keeps one concept: an accepted member first, then the member the most merge decisions named to keep,
    then the one with more quotes, then the label alphabetically. The others are merged into it: their labels become
    its other labels, and their quotes count for it, each with its own quote decision.
  - A merge decided on an older revision no longer counts, so its concepts fall apart again until it is decided
    anew. A rejected pair that other merges join is reported as a problem.
  - The review screen shows "merged into" on a merged concept and "merged into this concept" on the kept one. The
    D-069 highlight comments name the kept concept. `export` writes the accepted concepts after merging, with their
    other labels and accepted quotes, to a Git-ignored JSON file.
- Run, 2026-12-24: 99 groups (16 chains of 3 to 5), 120 concepts merged into another, 0 problems. The export holds 720
  accepted concepts with 884 accepted quotes. The highlight plan with merged labels changes 36 Zotero comments (dry
  run, not applied).
- Not decided here: the concept graph (`corpus.concept_graph`) still shows candidates without review state (D-068).
  Done on 2026-12-25 at the owner's request ("Add reviews and merges"): the graph page now shows the latest decisions
  and folds merged concepts into the kept one. It still writes no decisions.
- Affected requirements: REQ-04, REQ-12, REQ-13.
- Superseded decision: None. It applies D-068's and D-074's merge decisions.
- Numbering: follows D-074.

## D-074 — agent review of the open R3 concepts

- Status/date/approver: Confirmed, 2026-12-24, owner. Told that only the owner had decided concepts so far and that no decision let an agent do it, the owner chose "I decide, as 'agent'" and, for scope, "All open concepts".
- Context: after D-068 to D-073, 1,155 concepts remain open on the review screen, against 12 the owner has accepted. D-024 is the precedent for an agent acting as responsible editor under recorded rules.
- Consequence:
  - **Who and how.** Claude Code agents in an owner session (the D-067 channel; the sources are those of D-067) judge each open concept with its quotes, in the screen's order. Code records the result through `corpus.concept_review.review_concept`, the only writer, as reviewer `agent`, with a rationale for every concept decision.
  - **Quotes.** A quote may be accepted only when it is checked against its page: the D-069 highlight plan found it exactly once on its PDF page in the Zotero copy, or an agent read it on the page image. It is accepted when it says what the concept is (a definition or a defining characterisation), and rejected when it only uses or mentions the term, defines a different or longer term, or gives only examples. A quote that cannot be checked is left undecided.
  - **Concepts.** Accept: a technical concept of the field, with at least one accepted quote. Reject: with one of the screen's reason codes (not a technical concept, too generic, study-specific, no real definition, other with a rationale). Defer: when unsure, or when no quote could be checked.
  - **The owner's decisions stand.** A concept or quote that already has an owner decision on its current revision is not decided again. The latest decision counts, so the owner can overrule any agent decision on the screen.
  - **Not covered:** merges, owner quotes (D-070), and changes to any candidate row.
  - **Safety.** Before the first write, the store is copied to `interference.pre-agent-review-<date>.sqlite`. Each batch has a dry run that checks every revision, and a readback. Verdicts and the write record are kept in Git-ignored `data/retrieval/agent-review/`.
  - **Audit.** Each batch report lists a random sample for the owner to spot-check, as in D-034.
- Run, 2026-12-24: a pilot of 10 concepts, checked by the lead agent, then 46 batches of up to 25. Each batch went through a dry run with 0 problems and a readback that matched every concept. Result: all 1,155 open concepts decided. As `agent`: 739 accepted, 288 rejected (no_definition 164, not_a_concept 46, study_specific 32, too_generic 30, other 16) and 124 deferred, mostly because their only quotes are on scanned pages; and 997 quotes accepted, 213 rejected. The owner's 17 concept and 94 quote decisions were left as they were. Backup: `interference.pre-agent-review-20261224.sqlite`. The reviewers' own uncertain calls are in `data/retrieval/agent-review/FLAGS.md`, and a random sample of 20 in `AUDIT-SAMPLE.md`, for the owner's D-034 spot-check.
- Extension to merges, 2026-12-24 (owner: "now review the concept merge proposals. I authorize you to do it"), after the concept run. The agent also decides the merge proposals queued on the screen ("same" verdicts and alias proposals): **merge**, naming the concept to keep, when both labels name the same concept (a spelling, plural or hyphen variant, an abbreviation and its expansion, or a true synonym); **reject** ("different concepts") when one is broader, narrower, opposite or only related; and **defer** when unsure. The kept concept is the accepted one if only one is, then the field's standard full label (the expansion, not the abbreviation), then the one with more quotes. Every decision has a rationale, goes through the same dry run, backup (`interference.pre-agent-merges-<date>.sqlite`) and readback, and the owner can overrule it on the screen. As before, a merge decision is recorded only: the candidate rows stay separate until applying merges is decided.
- Merge run, 2026-12-24: a pilot batch of 30, then 5 batches; the lead agent read every verdict before recording and changed 10 (5 broader/narrower pairs from merge to reject, 4 near-synonyms from merge to defer, 1 study-specific model to defer) and added 1 pair a reviewer skipped. All 177 proposals decided: 128 merge, 40 reject, 9 defer; every batch had a clean dry run and a matching readback. Backup: `interference.pre-agent-merges-20261224.sqlite`. Records: `data/retrieval/agent-review/merges/`. Recurrent uncertain kind: transfer vs crosslinguistic influence (CLI), deferred, since some sources treat CLI as the broader cover term.
- Affected requirements: REQ-04, REQ-12, REQ-13.
- Superseded decision: None. It adds a reviewer to D-068; the screen, its rules and the owner's own review stay as they are.

## D-073 — sync the quote highlights through Zotero's local API

- Status/date/approver: **Approved** by the owner, 2026-12-24: "Approve option B"; then "Only when I ask" (who may apply) and "Yes, run the trial". The trial ran the same day (below).
- Context: after each review session the owner pasted D-069's sync script into Zotero's Run JavaScript window and asked for a way to work with Zotero "through the API" instead. D-069 had chosen the script because the local API was taken to be read-only, but Zotero 10's local API accepts writes with the key from `/local/authorize` (D-036, D-037). On 2026-12-24 three authorization requests returned `remember: true` in 1.1–2.8 s with no dialog.
- Proposal: `docs/08_development/HIGHLIGHT_LOCAL_WRITE_PROPOSAL_2026-12-24.md`.
- Decision:
  - **Option B.** `corpus.quote_highlights sync --plan …` compares Zotero with a plan and reports what it would add, update, leave and remove; it writes nothing without `--apply`. With `--apply` it writes through the local API with the D-036 grant, under the same limits as the script: only planned keys that carry `paideia-quote`, creation only where the key is free and on the planned PDF attachment, every write conditional on the version it was read at, batches of at most 50, a stop at the first failure. Each write goes into `sync-<time>.json` beside the plan, and `verify` runs at the end. `--trial` writes the three trial highlights again; `--remove-all` takes every planned highlight away.
  - **Who applies:** an agent runs `--apply` only at the owner's request, after a review session.
  - The Run JavaScript scripts stay as a fallback.
- Trial, 2026-12-24, on plan `highlights-20261220-212907.json`: a dry run reported 1,023 unchanged and no problems. `--trial --apply` deleted and re-created `Y7S28IK2`, `8RYC5L9N` and `IG8AQS94` (accepted: intelligibility, explicit information, interlanguage). Zotero kept the client keys, and the readback matched position, sort index, page label, comment, colour, tags and text; 1,023 of 1,023 present. Create and delete are tested on the real API; update (PATCH) is tested only on the synthetic API.
- Later evidence (2026-12-24): the first sync after a review session waited 180 s at `/local/authorize` and stopped without writing. Zotero was showing its dialog again, and the owner allowed it. The retry updated 21 highlights through PATCH, with an exact readback (1,023 of 1,023). As D-036 noted, the remembered grant does not always hold, so a sync can need the owner to answer Zotero's dialog.
- Alternatives: A (keep only the pasted script), C (sync after every save on the review screen; not chosen).
- Risk: as D-036, any local program that sends the same app name gets a write key without a prompt; no new grant is added.
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None. It amends D-069's channel (the owner's pasted script) and leaves its scope unchanged.

## D-072 — repair a PDF text layer that drops ligature letters

- Status/date/approver: **Approved** by the owner, 2026-12-20: "option A"; then "Keep identity" and "Correction". Built, dry-run on copies, and applied to the real stores on 2026-12-20 (owner: "Run it on the real stores"); the Zotero highlight sync waits for the owner.
- Context: in `L7KZL5K8` the fonts' `ToUnicode` maps give each ligature glyph (`T_h`, `f_i`, `f_l`, `f_f`, `f_f_i`, `f_t`) only its last letter, so the text layer, and every quote from it, reads "he" for "The" and "diicult" for "difficult". A font scan of the 44 source PDFs finds this in that source only. 11 of its 21 concept definitions are visibly damaged, and none has a review decision.
- Proposal: `docs/08_development/LIGATURE_REPAIR_PROPOSAL_2026-12-20.md`.
- Decision:
  - **Option A.** An ingest check reports wrong ligature maps. A repair step writes a copy of the PDF whose map gives each named single-letter ligature all its letters, using only the glyph names in the font's own encoding, and records each change and both file hashes. Docling reads the repaired copy.
  - **Keep identity.** The source keeps its document ID (the original Zotero file's hash), and the Zotero file is not changed. The repair is recorded as a step of the new extraction.
  - **Correction.** Stored quotes, evidence and proposals move to the repaired text as the same rows, as D-071 moved spans. A span carries over only when its new text equals its old text with nothing but the repair's letters inserted; any other is reported and left as it was.
- Built: `source_ingest.ligatures` (check and repair), the repair at ingest, `corpus.ligature_migration`, and the repaired text layer for highlight planning. Dry run on copies: 21 definitions moved (13 quotes corrected), 109 evidence rows, 336 proposals, 0 lost, a clean readback; the 19 highlights keep their positions, and the 11 with corrected text are replaced.
- Alternatives: B (also replace the Zotero attachment), C (OCR; rejected), D (flag only).
- Evidence: on a copy, all 28 pages render pixel-identical, and pdfium and Docling 2.154.0 (same 247 text items, same 4 tables) differ only by 162 "T", 204 "f" and 20 "ff" inserted.
- Affected requirements: REQ-13, REQ-14.
- Superseded decision: None. It adds a step before D-061's extraction for PDFs with this defect.

## D-071 — keep page-split sentences together when units are built

- Status/date/approver: **Approved** by the owner, 2026-12-20 ("Approve both": the reorder rule and dropping the 6 lost rows; "Carry-over records" for decisions). The owner chose "Both, quote fix first" for D-070's page joins; this is the ingest fix that choice left for later.
- Context: Docling reads a page's notes, sidebars, figures and captions after its body text, so units split a sentence that runs onto the next page (D-070 amendment). The units stage cannot be rerun under stored concept rows without a migration, because foreign keys are on.
- Proposal: `docs/08_development/PAGE_JOIN_UNITS_PROPOSAL_2026-12-20.md`.
  - Before chunking, apply D-070's join (`page_breaks.join_pairs`) to a copy of the Docling document. A join is applied only when the continuing piece is in the same column width and everything between is out of the text flow by code's tests. The material between moves to after the continuation; a node fused across the page is split there in the units, never in `nodes`.
  - Units stage version 4.
  - A migration (`corpus.unit_migration`) carries quotes, evidence and proposals to the new units, re-checking each one, and reports any that do not carry over.
- Dry run on a store copy, 2026-12-21 UTC: 27 joins applied in 14 sources and 53 kept. 247 definitions moved and 2 lost (neither real text the owner relies on). 5 owner decisions would no longer match their moved definition.
- Owner, 2026-12-20: decisions on moved definitions carry over by recorded `decision_carryovers` rows (option A); the decision rows are never rewritten.
- Applied to the real store, 2026-12-20 (report `d071-units-20261221-010259`), after a backup (`interference.pre-d071-units-20261220.sqlite`, integrity ok, equal row counts):
  - the same counts as the dry run; 6 lost rows dropped; 5 decisions carried over, in 6 `decision_carryovers` rows;
  - readback: integrity ok, 0 foreign key violations, no new span mismatches, every review status as before except the two dropped candidate quotes;
  - the 39 units without vectors re-embedded for both models (6,171 each).
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None. It would amend D-061's units stage.

## D-070 — quotes across page breaks, and owner quotes

- Status/date/approver: Confirmed, 2026-12-20, owner. On the review page for "comprehensibility", the owner saw the same quote twice, cut at "utterance", and wrote that the full quote should be the whole sentence, which in one paper runs from p. 1296 to p. 1297. The owner asked: "Do we have a problem with definitions and highlights that extend from one page to the other?" Told that highlights already cross pages but stored quotes cannot cross the running header or footer in the extracted text, and asked "Should quotes be allowed to skip a page-break header or footer?", the owner answered: "Yes, build it".
- Context:
  - A retrieval unit keeps the page furniture Docling read in order, so a paragraph that runs onto the next page holds that page's header in the middle: "…perceived to differ from\nISSN: 1980-0614\nthe variety…". Docling often reads a running header as body text.
  - A quote had to equal a slice of the unit text, so it could not cross that text. The agent's `accentedness` quote in `CEJQAHGY` stopped at "differ from".
  - Cutting the `comprehensibility` quote at "utterance" was the agent's choice: the same cut appears in `BYT5PT59`, where the sentence has no page break.
- Alternatives considered: leave quotes within one page; repair extractions by removing furniture from unit text (changes the store's verbatim text and every offset); let a quote skip furniture that code can identify, at a page change only (chosen).
- Consequence:
  - `corpus.page_breaks` finds a unit's page breaks. A break is one or more whole nodes between the last body node of one page and the first body node of a later page. Each node must be furniture by code's test: Docling marked it as a header, footer or furniture; or it is at most 120 characters and is either a bare page number or text (digits ignored) that recurs on at least 3 pages of the extraction. Furniture in the middle of a page is never skipped.
  - A quote that aligns only with the break left out is stored as the reader sees it, with the break replaced by one space (or nothing, when a word broken by a hyphen is joined). Its offsets still span the unit text, break included. The skipped text is shown on the review screen and the concept graph page.
  - The agent import (D-067) accepts such quotes. Quotes that align as before are unchanged.
  - `corpus.owner_quotes` adds a quote the owner gives as a candidate definition with the new origin `owner`. Code checks it as for any quote: it must align once in the named source, as plain text or across a page break, and contain the concept's label or an alias. The stored text comes from the source, not from the owner's copy. Nothing earlier is changed; the owner accepts or rejects the new quote on the review screen (D-042, D-068). The review screen shows it with the shorter quote it contains as one entry.
  - A rerun of the agent import keeps owner quotes and the agent concepts that hold them.
  - `concept_definitions.origin` gains `owner`, by the same table rebuild used for `agent`.
  - The highlight plan (D-069) also lists for removal a Paideia highlight on a planned PDF whose key the plan no longer has, because its quote changed ("superseded"). The sync script removes it, still only items tagged `paideia-quote`.
- First use, 2026-12-20: owner quotes of the full Munro and Derwing sentence were added for `comprehensibility` and `accentedness` in `CEJQAHGY` (pp. 1296–1297, leaving out "ISSN: 1980-0614"), and for `comprehensibility` in `BYT5PT59` (p. 110, no page break). They are candidates until reviewed.
- Not decided here: a quote that runs across more than one page break; an owner quote form on the review screen.
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None. It amends the R3 rule that a quote equals a slice of its unit text.

### Amendment, 2026-12-20: page joins

- Approver: owner. On the review page, the owner showed the `false cognates` quote from `7W2J4IUL` (Otwinowska & Szewczyk 2017), which starts at "otherwise called interlingual homographs", and wrote: "It seems the definition should start in the previous page: Another group of words that are similar to their L1 equivalents are false cognates,". Told that the page's footnotes and keyword box lie between the two parts, often in other units, the owner answered "Build it" to "Should I extend quotes to join across first-page notes, figures and sidebars?". Asked whether ingest avoids this, and told it does not, the owner chose "Both, quote fix first": this quote-level fix now, and a fix at ingest later.
- Context: Docling reads a page's footnotes, sidebars, figures and captions after all of its body text, and the units follow that order. On `7W2J4IUL`'s first page the contact line, the authors' note, the copyright and licence, "ARTICLE HISTORY" and the keyword box sit between "…are false cognates," (p. 974) and "otherwise called…" (p. 975), across three units. Docling also fused the keyword list's last line with the p. 975 text into one node. A scan of the store found about 33 such split sentences in 18 papers (a rough count).
- Consequence:
  - `corpus.page_breaks` finds **page joins**. A join links a body text piece on page *p* that ends mid-sentence (no `.`, `!`, `?` or `…` at its end) to the first body text piece on page *p + 1*, which must open in lower case. Every piece between them in reading order must be on page *p*, by Docling's per-page character spans, or be page furniture, so nothing of page *p + 1*'s body is skipped. Fused nodes are split by those spans.
  - What lies between may be any text of page *p*, including body text Docling read out of order, so joins are used only for quotes someone gives (owner quotes), and the left-out text is always shown with the quote.
  - A quote across a join may end in another unit. Its row keeps the first part (`unit_id`, `char_start`, `char_end`), and the new table `concept_definition_ends` holds where it ends. The definition's revision includes that end.
  - The review screen, the concept graph and the highlight plan show the joined quote and what it leaves out. Its highlight runs across both pages, as for a page break.
- First use, 2026-12-20: the full sentence was added as an owner quote for `false cognates` and for `interlingual homographs` in `7W2J4IUL` (p. 974, continuing on p. 975). It leaves out six pieces of first-page matter.
- Not decided here: the ingest fix, which would keep a split sentence together when units are built and would need a migration of stored quotes and decisions to the new unit IDs; using joins for agent or pipeline quotes.

### Amendment, 2026-12-25: a concept the owner asks for

- Approver: owner, who chose "Separate concept" when told that two principles share the name "Subset Principle".
- Context: concepts are grouped by label, so two different concepts with one name become one. The accepted "Subset Principle" is the Distributed Morphology principle (`D66NXERV`); `L7KZL5K8` means the learnability principle of L2 acquisition, and its quote was rejected there for that reason (D-074). An owner quote could only be added to an existing concept.
- Consequence: `corpus.owner_quotes --new-concept` creates a candidate concept with the quote, under a label not yet in use, with aliases and a scope note. `concepts.origin` gains `owner`, by the same table rebuild used for `agent`; rebuilds of the pipeline and agent rows leave such concepts alone. The owner still accepts or rejects it on the review screen.
- First use, 2026-12-25: "Subset Principle (L2 acquisition)", with two quotes from `L7KZL5K8` (pp. 332 and 334). The agent wrote its label and scope note. The older concept and its decisions are unchanged.
- Not decided here: finding other concepts that mix two meanings under one label.

## D-069 — Zotero highlights for concept quotes

- Status/date/approver: Confirmed, 2026-12-20, owner. The owner asked for Zotero links that open "in the exact quotation", as an Obsidian plugin does. Told that Zotero's `open-pdf` link reaches an exact place in a PDF only through an existing annotation, and that this means writing to Zotero, the owner chose: "Use highlights for accepted quotes, via Run JavaScript". After the plan was described (tag, colour, script, sync), the owner confirmed: "Yes, I authorize all this. I don't mind to 'cluter' the PDFs with the accepted quotations because they will enhance my reading and review of the papers latter."
- Widening, 2026-12-20, before any highlight was written. The owner added: "Also, you can add those highlights and links to all the quotes already stored in the KGs. That would be a plus to our tools." The consequence below covers every concept quote, with the review state shown by colour and tag.
- Purpose: pre-reading support. The highlights mark concept definitions in the owner's own PDFs for later reading and review.
- Context:
  - Zotero's protocol handler accepts only `page` and `annotation` for PDFs; `cfi` and `sel` serve EPUB and snapshots. There is no text-search parameter.
  - The local API is read-only. The web API can write, but needs a write-enabled key.
  - AGENTS.md allows Zotero writes only for paper references and local attachments, so annotations needed this decision.
- Alternatives considered:
  - keep page-level links;
  - highlights written through the web API with an owner-created key;
  - highlights written by a script the owner runs in Zotero (chosen);
  - highlights for every quote, not only accepted ones. At first this was set aside because about 1,300 quotes would clutter the PDFs; the owner then chose it in the widening.
- Consequence:
  - Every concept quote that is not rejected gets a highlight. The colour and a second tag follow the review state: accepted quotes (latest decision accept, on the current revision) are purple (`#a28ae5`) and tagged `paideia-accepted`; the others are grey (`#aaaaaa`) and tagged `paideia-candidate`. Highlights of quotes since rejected are removed. A quote shared by several concepts gets one highlight, accepted if any of them accepted it.
  - `corpus.quote_highlights` plans them. It finds each quote on its PDF page in the Zotero copy with pypdfium2, which is already pinned for Docling. It writes a plan and two short scripts under Git-ignored `data/`, and the scripts read the plan. A quote that cannot be found exactly once on its page gets no highlight and is reported, as are pages of scanned PDFs without a text layer.
  - Each highlight has a key derived from the attachment, page and quote, the tag `paideia-quote` and a comment naming its concepts and state.
  - The sync script adds missing highlights, updates the colour, tags and comment when the review state changes, and removes the highlights of rejected quotes. It never changes an item without `paideia-quote`, and creates one only where its key is free. The remove script deletes only planned keys that carry the tag.
  - The owner runs the scripts, after review sessions, to bring the highlights up to date. A read-only `verify` command reads them back through the local API; each run and readback is recorded in a handoff.
  - The review screen and the concept graph page (built with `--zotero`) link a quote to `?page=…&annotation=…` once its highlight is read back, and to the page otherwise.
  - If Zotero sync is on, highlights and their quote text sync to zotero.org with the rest of the library.
- Not decided here: placing quotes on scanned pages, for example with Docling's OCR boxes; other annotation types; highlights for claim evidence in the Frameworks graph.
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None. It widens the AGENTS.md Zotero write scope for these highlights only.

## D-068 — concept review screen (amends D-030's placement)

- Status/date/approver: Confirmed, 2026-12-20, owner. The owner asked to "build the concept review screen". Asked where it should live, given that D-030 places review screens in the existing loopback app, the owner chose "Own small server (Recommended)".
- Context: 1,168 R3 concepts with a definition and 177 merge proposals ("same" verdicts and alias proposals) are `candidate`, and no `decisions` rows exist (D-042). The pilot app's server (`paideia_pilot/server.py`) serves the learner app from the pilot store. Proposal L4 says its POST checks need tightening before it gets write routes. The concepts live in the retrieval store.
- Alternatives considered: Follow D-030 and harden the pilot server first; or build a small separate loopback server on the `anki_evidence/queue.py` model (chosen).
- Consequence:
  - `corpus/concept_review_server.py` serves review pages on 127.0.0.1 only, with no scripts. It requires an exact Host, an exact Origin on every POST and a per-process CSRF token, and sets a strict CSP, a body limit and quiet logs.
  - `corpus/concept_review.py` is the only writer of concept decisions:
    - `concept`: accept, reject with a reason code, or defer;
    - `concept_definition`: accept or reject;
    - `concept_merge`: merge, naming the concept to keep, or reject or defer.
  - Each decision is bound to the exact revision shown, and a stale revision is refused. Accepting a concept needs an accepted definition.
  - `decisions` gains a nullable `detail_json` column for the reason code, the kept concept and the seconds taken.
  - The candidate rows are never changed. Review state is derived from the latest decision on the current revision.
  - The server backs up the store once a day before writing.
  - "Open in Zotero" links use read-only local API calls. Where the store's PDF bytes differ from the current Zotero copy, which was relabelled under D-066, the link uses the item's only PDF attachment with the same page count, and the page says so.
- Not decided here: applying accepted merges to the candidate rows, showing review state in the concept graph, audit sampling (proposal A2 item 6), and R4 relations (D-029).
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None. It amends D-030 for concept review only; claim review stays under D-030.

## D-067 — bounded agent pilot for R3 concepts

- Status/date/approver: Confirmed, 2026-12-19, owner. Asked whether an agent with access to the sources should list and define concepts instead of the local drafter, and told that this sends source text to Anthropic and needs consent: "Yes, pilot it" (task T-ccc94b23).
- Context: The R3 verifying pass (D-065 as amended) left judgment errors that the local drafter does not catch. These include a quote that defines a longer term, examples given instead of a definition, study-specific variables, and duplicates. It also missed concepts that the drafter never proposed. An external review of the queue (NotebookLM, run by the owner) listed many of them. D-035 is the precedent for a bounded hosted comparison.
- Alternatives considered: keep the local pipeline only; hosted processing of all sources (needs a later decision); a bounded pilot on named sources (chosen).
- Consequence:
  - Named sources: three sources of the retrieval trial store. They are chapter 1 of the trial book `UCL3GI6D`, the phonology paper `6XNQNI52` and the syntax paper `ZQR3NYRB`.
  - Hosted processor: Claude Code agents run in an owner session, as for D-034 and D-035. No other external service receives source text, and no batch API job is submitted.
  - Agents read source text only. They write proposals (concept, unit, verbatim quote) to Git-ignored files, and never write to the store.
  - Code aligns every quote with its unit text under the R3 rules. Quotes that do not align are dropped.
  - The local pipeline's output for the same sources is the comparison. Both are judged blind by a model of another family or size, and the owner spot-checks a sample under D-034.
  - Results stay under Git-ignored `data/`. Nothing is accepted without a `decisions` row (D-042).
  - Using agents beyond these three sources, or replacing the local drafter, needs a later owner decision on the results.
- Extension, 2026-12-19 (owner: "Run agents on the next 10 sources, track the costs."). This was given after the pilot results and the recommendation, and before the owner's D-034 spot-check of the pilot.
  - Ten more sources get the same method: `PQRPZT2I`, `M2GF6ES7`, `9JNJ7LGP`, `5KMLPXH8`, `2I357WCC`, `7JVYLY2H`, `DGSJ6MU6`, `6HHVBY9D`, `LKID9QJF` and `D66NXERV`. They were chosen to cover concepts the external review found missing.
  - The same brief, code check and Git-ignored outputs apply. A blind sample is judged.
  - Agent and judge token use is logged per source.
  - Replacing the local drafter, or going beyond these thirteen sources, still needs a later owner decision.
- Second extension, 2026-12-19 (owner: "Run agents on the remaining sources"). This was given after the ten-source results (0.84 against 0.63 precision with a span; 1.37M tokens) and still before the owner's D-034 spot-check.
  - The same method now covers the other 31 retrieval-store sources and the rest of `UCL3GI6D` after chapter 1. The two books are split into parts at unit boundaries.
  - Every quote is code-checked, a random sample is judged blind, and costs go in the same ledger.
  - Outputs stay in Git-ignored data/ and are not imported into the store.
  - Replacing the local drafter, and importing the entries as `candidate` rows, each still need an owner decision.
- Import, 2026-12-19 (owner: "import the agent entries into the store"). This was given after the all-sources results and after a same-family Claude review of the 20 pilot spot-check entries (17 of 20 usable), and before the owner's own D-034 spot-check.
  - The 929 code-checked agent entries are imported as `candidate` rows with origin `agent`. Each quote is checked again at import.
  - An entry whose normalised label matches an existing seed or extracted concept adds a definition to that concept. Otherwise it creates a new candidate concept.
  - The local pipeline's reruns leave agent rows alone, and agent rows stay out of the local review queue and its evaluation.
  - No `decisions` rows are written. Replacing the local drafter still needs an owner decision.
- Affected requirements: REQ-04, REQ-12, REQ-13.
- Superseded decision: None. D-017, D-028 and D-033 stay in force outside this pilot.

## D-066 — printed page labels for every imported PDF

- Status/date/approver: Confirmed, 2026-12-19, owner: "Maybe we should use the same pipeline, that cares care of
  the pages, for all papers", then "Build it, then ingest".
- Numbering: follows D-060 on main; D-061 to D-065 are taken by the open retrieval branches. Renumber under D-032
  if main differs at merge.
- Context: the owner asked on 2026-12-10 that page labels match printed pages in every PDF put in Zotero. Only
  `book_chapters` enforced it. Handoff H-13f0bfc0 left "make the folio step a standard part of the PDF import
  tools" open, so the 42 interference papers of 2026-12-13 went in with whatever labels their PDFs had.
- Decision:
  - `plan-folios` reviews automatically (`folio_plan.auto_review`, rule version 1). It accepts the arabic folio
    offset most pages confirm in their margins, and lower-case Roman front matter, only when the confirming pages
    cover at least half of their span. Pages inside a span without a margin number get their number by sequence.
    Every other page is flagged `pending`, unless the PDF's own label is the expected number, or the page is front
    matter the arabic count does not reach. A plan with a pending page cannot be used.
  - `paper_import plan` writes the plan beside its manifest; `apply --commit` and `attach_pdf --folio-plan` upload a
    copy whose PDF page labels are the reviewed folios (kept under the same file name, in a `labelled/` folder),
    unless the PDF already carries them. `label-pdf-copy` writes the copy's own plan, so the copy can be ingested.
  - `source_ingest ingest` refuses a source with no reviewed plan, directly or through its parent book.
  - `--without-folios` skips the step explicitly, and the output says so.
- Alternatives considered: keep labelling a manual first step (H-13f0bfc0); accept the PDF's embedded labels (wrong
  for NUX9GPD4, whose labels read 1–19 for printed 113–131); label every page by a single offset with no review
  (wrong for pages the text layer lost, as in a 1998 scan).
- Evidence: synthetic tests (`tests/test_folio_auto_review.py`, ingest and import gates). On the twelve
  interference sources, about 1,590 of 1,660 pages were settled by the rule; the other 70 were reviewed against the
  page text, with each decision logged in the private folio plans.
- Consequence: every new PDF needs a reviewed folio plan before Zotero or the store. The 42 papers imported on
  2026-12-13 have not been relabelled; that is a separate task.
- Affected requirements: REQ-03 (Zotero sources) and REQ-13 (source provenance); no status change.
- Superseded decision: None.
- Addendum, 2026-12-19 (owner: "Add the folio check to corpus build"): the corpus store has the same gate.
  `corpus build` refuses a PDF without a reviewed folio plan (given with `--folio-plan`, now also without a
  source manifest, or through the parent book), and `corpus import-ingest` refuses a source whose ingest-store
  pages lack a reviewed folio. Both take `--without-folios`. The upgrade trial passes `--without-folios` for
  sources with no plan, since its stores only compare Docling extractions.
- Addendum, 2026-12-19 (owner: "The labeling should occur automatically before the ingestion"): `source_ingest
  ingest` and `corpus build` make and auto-review a missing folio plan themselves, with the `plan-folios` rule,
  and keep it in the private data directory. A plan that settles every page is used; pending pages stop the
  commit or build, listed for review, and the hand-edited plan is reused on the next run. Labelling the Zotero
  PDF itself stays with `paper_import` and `attach_pdf`, which already auto-review.

## D-065 — R3 concept candidates (phase 3 of the extraction redesign, first part)

- Status/date/approver: Confirmed, 2026-12-13, owner ("start R3, concept extraction"). This is the D-029 approval for this bounded part of phase 3; R4 (relations) still needs its own.
- Numbering: Recorded on its branch as D-062. Renumbered to D-065 under D-032 before merging, because main took D-058 to D-060.
- Scope: retrieval design section 7.2, in the Git-ignored retrieval trial store only.
  - The local drafter (`qwen3:14b`, D-033, through the project's loopback Ollama) proposes terms and defining quotes per chunk.
  - Code aligns every term and quote to the stored text and rejects any that does not align.
  - A concept candidate is created only where at least one aligned defining span exists.
  - Merge candidates come from string variants, abbreviations and embedding similarity (R2 model). Nothing merges automatically.
  - Seeds: the code can import reviewed concept profiles as accepted seeds. The owner decided (2026-12-13) to leave the READ 520 Frameworks seeds out of the interference store for now, because they are a different subject; whether to seed later is to be decided from data.
- Review gate: D-042 is unchanged. Every machine-proposed concept, alias and merge stays `candidate` until a `decisions` row records a reviewer's decision on its exact revision. Agent relevance judgments made for the precision measurement are evaluation labels, not decisions.
- Not in scope: relations (R4), external vocabulary matching (ERIC, Wikidata), query expansion from accepted aliases (needs accepted aliases first), and the interference-pattern record (design D6).
- Amendment, 2026-12-19 (owner: "Start R3 verifying pass", then "Approve, build it" for the corpus-wide option; task T-ccc94b23):
  - A defining span may come from any unit in the retrieval store, not only the chunk where the term was proposed. Candidate units are found with the R2 hybrid search, the local drafter picks and quotes the defining passage, and code aligns the quote with the unit text and requires the term or an alias in it. The rule "no concept without an aligned defining span" is unchanged.
  - The local drafter also gives a verdict per concept candidate (domain concept or not, with a category) and labels embedding merge pairs as same, broader/narrower, related or unrelated. Broader/narrower pairs are kept as hierarchy candidates, not merges.
  - These are derived, cached rows in new tables. D-042 is unchanged: nothing is accepted, rejected or merged without a `decisions` row.
- Superseded decision: None.

## D-064 — R5 read-only agent interface over the retrieval store

- Status/date/approver: Confirmed, 2026-12-13, owner ("start R5, the read-only agent interface").
- Numbering: Recorded on its branch as D-061. Renumbered to D-064 under D-032 before merging, because main took D-058 to D-060.
- Context: Agents read SQLite directly, which couples them to table layouts, risks writes, and returns rows without locators or review states (retrieval design, section 8).
- Decision:
  - `corpus.access` is one read-only service layer. It has a CLI, and `corpus.mcp_server` is a local stdio MCP server over the same functions.
  - Tools: `search`, `passage`, `quote_check`, `source` and `sources`.
  - Every result carries `review_status` and `derived_by`. The store opens with `mode=ro` and `query_only`.
  - No write tools are exposed. No paths, extraction settings blobs or Docling JSON are returned.
  - The design's concept tools (`concept`, `neighbors`, `candidates`) wait for R3–R4.
- Dependency: the official MCP Python SDK, `mcp==2.3.0` (MIT), in the Git-ignored retrieval environment of D-063 only; the shared environment is unchanged. Its REUSE_POLICY record is in the component registry.
- Affected requirements: REQ-14 (implementation evidence only).
- Superseded decision: None.

## D-063 — separate CUDA environment for retrieval models

- Status/date/approver: Confirmed, 2026-12-13, owner ("Install CUDA torch so it uses the 4090").
- Numbering: Recorded on its branch as D-060. Renumbered to D-063 under D-032 before merging, because main took D-058 to D-060.
- Context: The shared Docling environment has a CPU-only `torch` 2.15.0 build. D-062 models ran at about 2 units per second on the CPU.
- Alternatives considered:
  - Replace torch in the shared environment. Rejected: another session's Docling ingest uses it, and its constraints pin torch.
  - Stay on the CPU.
  - A separate environment used only for retrieval models (chosen).
- Consequence:
  - A Git-ignored `.venv` in the retrieval worktree holds `torch==2.15.0+cu132` from the official PyTorch index (https://download.pytorch.org/whl/cu132). The torch version matches the Docling pin; cu132 runs on the installed driver, which supports CUDA 13.3.
  - It also holds `transformers`, `tokenizers`, `safetensors`, `huggingface-hub`, `numpy` and `pypdf`, at the versions pinned in `constraints-docling.txt` and `requirements-docling.txt`.
  - The environment has no Docling. Docling and chunking keep running in the shared environment.
  - The shared environment and its pins are unchanged.
  - Measured on 6,126 units: Qwen3-Embedding-0.6B embeds them in 39 s and bge-m3 in 15 s, against more than 30 minutes per model on the CPU.
- Location update, 2026-12-19 (owner-directed move; the decision is unchanged): the environment was moved, unchanged, from the retrieval worktree to `Paideia-retrieval-venv`, beside the main checkout and outside every Git checkout. This was done before that worktree was removed. See [the R5 interface](../08_development/RETRIEVAL_AGENT_INTERFACE.md#where-the-environment-and-store-live).
- Affected requirements: REQ-14 (implementation evidence only).
- Superseded decision: None. Operates within D-062.

## D-062 — local embedding and reranking models

- Status/date/approver: Confirmed, 2026-12-13, owner ("Ok proceed with the local models"), after asking whether local models are good enough.
- Numbering: Recorded on its branch as D-059. Renumbered to D-062 under D-032 before merging, because main took D-058 to D-060.
- Context: Design decision D2 in `RETRIEVAL_KG_DESIGN_2026-12-13.md`. Embedding every chunk is an automated pipeline stage, so D-017 and D-028 keep it local unless the owner decides otherwise.
- Alternatives considered: hosted embeddings for all sources (needs a change to D-017/D-028); a bounded hosted comparison like D-035; local models (chosen).
- Consequence:
  - R2 uses local open-weight models only. The candidates are Qwen3-Embedding-0.6B, BAAI/bge-m3 and BAAI/bge-reranker-v2-m3; Qwen3-Embedding-4B and Qwen3-Reranker are optional.
  - Their weights may be downloaded from Hugging Face. Each passes a REUSE_POLICY check (exact revision, licence, size, source) recorded in the component registry before use.
  - Models are loaded offline after download and are recorded by repository and revision hash.
  - They run through the already installed `transformers` and `torch`. Adding sentence-transformers (design decision D1) is not needed and not decided here.
  - No source text leaves the machine. The choice between candidates is made on the R1 query set's tuning split and confirmed once on held-out.
  - R2 is approved together with this decision.
- Affected requirements: REQ-10, REQ-13, REQ-14 (implementation evidence only).
- Superseded decision: None. Operates within D-017 and D-028.

## D-061 — retrieval phases R0 and R1

- Status/date/approver: Confirmed, 2026-12-13, owner ("Approve R0–R1").
- Numbering: Recorded on its branch as D-058. Renumbered to D-061 under D-032 before merging, because main took D-058 to D-060.
- Context: `docs/08_development/RETRIEVAL_KG_DESIGN_2026-12-13.md` proposes phases R0 to R5. The 42 interference papers are not in a corpus store, reference lists and table fragments pollute keyword search, and three phonology papers carry IPA as Private Use glyphs.
- Alternatives considered: approve R0–R5 together; approve R0–R1 only (chosen); defer until after the interference synthesis.
- Consequence: Bounded implementation of R0 and R1 is approved:
  - zones, language tags, source metadata and table rows;
  - a reviewed remap for symbol-font IPA, applied only to search text, with `nodes.text` kept verbatim;
  - structure-aware chunks from Docling's installed `HybridChunker`, with exact locators;
  - FTS5 over chunks and table rows;
  - a frozen retrieval query set with private judgments.
  Work goes into a new corpus store under Git-ignored `data/`, built from the ingest store's saved exports, which are opened read-only. Existing stores are not changed, and opening an existing store with `corpus.store.connect` behaves as before. No new dependency, model download or external processing is authorized. R2 needs owner decisions D1 and D2 of the design. R3 and R4 remain phase 3 work under D-029. Any change to `corpus/` or `source_ingest/` behaviour is announced to the LP2 interference study session before merging.
- Affected requirements: REQ-04, REQ-13, REQ-14 (implementation evidence only).
- Superseded decision: None.
## D-060 — Games section and game posts in the feed

- Status/date/approver: Confirmed, 2026-12-19, owner: "This game can be available in a game section and can also
  appear in the feed one problem/one way at a time, as a Paideia 'Post'."
- Numbering: follows D-059. Renumber under D-032 if main differs at merge.
- Context: D-058 made Fraction Quest a cmi5 course with a plain course list. Paideia's posts so far are the
  Frameworks study posts. Each is built from reviewed source claims with page citations (D-023) and approved by the
  agent as editor (D-024). The general mixed feed (REQ-06) is still a draft in open PR #14 (`paideia_feed/`).
- Decision:
  - **Course kinds.** A cmi5 course is imported as a `course`, a `game` or a `feed` course. `/games` lists the
    games. `/cmi5` still lists every course.
  - **Two packages.** The build makes two packages from the same LP2 engine and content. The whole game (36
    stages, one AU) is a game. The stages package (36 AUs, one per problem solved one way, each rendered by LP2's
    own single-stage mode) is a feed course.
  - **Game posts.** Each AU of a feed course is one game post. `/feed` shows the next unplayed post: its title and
    word problem in English and Portuguese, and a **Play this problem** button that opens the stage inside the post.
    When the stage is completed, the post offers **Next post**. Played posts are listed with their D-059 result.
    When the private Frameworks feed is configured, its approved posts are listed under **Reading posts** with a
    link to the reader.
  - **Progress.** The Games section and the feed keep separate cmi5 registrations and progress. Playing a stage in
    the feed does not advance the whole game, and the reverse. Both are recorded under D-059.
- Why game posts are their own type: they carry no source claims or citations. Their content is the owner's own
  worksheet material from LP2, so the D-023 claim gate and D-024 editorial review do not apply to them. Frameworks
  posts are unchanged.
- Coordination: `GET /api/feed` returns the game posts (`type: "game_stage"`), so PR #14's mixed feed can include
  them later instead of using this page.
- Affected requirements: REQ-06 (mixed feed and sessions), REQ-08 (no status change).
- Superseded decision: None. D-058's course list stays.

## D-058 — cmi5 module with a local xAPI LRS; Fraction Quest as its first course

- Status/date/approver: Confirmed, 2026-12-19, owner. The owner's words: "We would use this xAPI and LRS for cmi5 as
  a module available for the app", and "For now, we will invest in giving a cmi5 format to this game with its xAPI,
  LRS and SQlite database". The owner also said "you can bring the game from LP2 into this directory" and confirmed
  that the game has no class, school or student names, so it is safe for the public repository.
- Numbering: D-048 to D-057 are used by open PRs #14 and #15. Renumber under D-032 if main differs at merge.
- Context: The owner built Fraction Quest in LP2 as a SCORM 2004 package for a Grade 6 class. The owner wants an
  improved version to study with in Paideia, as cmi5 and under Paideia's own assessment. Paideia had no cmi5 or xAPI
  support.
- Alternatives considered:
  - a local LRS module inside Paideia's loopback app (chosen by the owner);
  - an existing open-source LRS run as a separate service (for example Yet Analytics SQL LRS, Apache-2.0, on the
    JVM; Learning Locker is archived);
  - browser-only progress with no LRS, which would not be cmi5.
- Scope:
  - `paideia_pilot/xapi_lrs.py` stores xAPI 1.0.3 statements, activity state and agent profiles in SQLite.
  - `paideia_pilot/cmi5.py` imports cmi5 packages and handles registrations, sessions, the launch, the one-time
    auth-token fetch and LaunchData. It applies the session rules: initialized first, nothing after terminated,
    completed once, and moveOn evaluation with "satisfied".
  - The server gets `/cmi5`, `/api/cmi5/*`, `/cmi5/content/*`, `/cmi5/fetch/*` and `/xapi/*`, on 127.0.0.1 only.
  - Fraction Quest's LP2 code is copied unchanged into `fraction_quest/lp2/` (see `fraction_quest/PROVENANCE.md`).
    `fraction_quest/build_cmi5.py` swaps the SCORM runtime for a cmi5 runtime. The owner also asked for a layout
    change so that the learner does not scroll up to reread the problem.
- Data: The owner's play produces real learner records. This decision approves them for cmi5 courses in this
  module only. They are stored on this computer in the ignored `data/learning_records.sqlite`, with no backup, sync,
  upload or external processing. D-013 still governs the synthetic pilot and every other real-data use. Retention
  and deletion are set by D-059.
- Not an LRS for general use: the module implements the xAPI subset cmi5 needs. There are no voiding queries,
  attachments, activity profiles or paging, and the module has not been run against the cmi5 or xAPI conformance
  suites.
- Evidence: `tests/test_cmi5_lrs.py` and a full learner play-through in the in-app browser. Both are recorded in the
  handoff. Neither validates learning.
- Affected requirements: REQ-06 (sessions), REQ-08 (learning events), REQ-10 (internal reuse), REQ-14 (local-first),
  REQ-17. No status changes.
- Superseded decision: None. D-012 is unchanged: the module grades no Anki card. The owner deferred combining Anki
  and cmi5 assessment.

## D-059 — assessment of guided multi-step problems

- Status/date/approver: Confirmed, 2026-12-19, owner ("Approve D-059"). The agent proposed it the same day, after
  the play-through.
- Context: Paideia's assessment rules so far:
  - Self-ratings follow a reveal in the pilot (matched, partial, not yet, skip).
  - Anki is the sole grader of Anki cards (D-012).
  - Assistance or a skip is not counted as demonstrated mastery (pilot acceptance sheet).
  - Attempts are stored apart from inferred mastery (domain model).
  - Practice items stay separate from assessment items, and delayed and transfer tests are planned in advance
    (evaluation protocol).

  Fraction Quest checks every answer itself and never shows one. A hint appears only after a wrong try, so "right on
  the first try" means "right without help".
- Decision:
  - Per question: one xAPI "answered" statement. `success` is right on the first try. Extensions record the tries,
    the hints seen (tries − 1) and the points.
  - Per stage (one problem solved one way): one "scored" statement. Its score is the questions right on the first
    try out of the stage's questions. For the whole set, one "scored" statement out of 262.
  - The game points stay on screen and on the arcade win screen. They are recorded as an extension, not as the
    score, because later tries still earn points: "persistence pays".
  - The course's moveOn is Completed: finishing every stage satisfies the course. There is no "passed" or "failed"
    and no mastery claim. Replaying the same items is practice, not evidence of transfer or retention.
  - Records are kept until the owner deletes them with `python -m paideia_pilot.cmi5 delete-records --course <key>`.
    They are not deleted automatically.
- Left open: whether to add a confidence rating before feedback (calibration, as in the pedagogical
  framework). Whether a delayed test on new problems should be the real assessment. How cmi5 results and Anki
  should combine (deferred by the owner on 2026-12-19).
- Affected requirements: REQ-08, REQ-15, REQ-17.

Renumbering note, 2026-12-13: D-057 was first recorded on 2026-11-29 as D-028 in an uncommitted worktree. Main had meanwhile assigned D-028 to another decision and D-048 to D-056 are taken by the existing-content feed branch, so this entry and every reference to it were renumbered. Content and approval status are unchanged.

## D-057 — source-first Frameworks claim pilot

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Context: Chapter 4 review identified verified claims without a corresponding card, an equivalent fast-mapping claim, and a definition that crosses a page boundary. Two separate Anki proposals also need independent handoffs.
- Decision: Keep exact reviewed claim revisions in a local registry. Require explicit concept and claim reconciliation, retain revision history, and check source, graph, reader, and Anki readiness independently. Use Chapter 4 as the first admission group.
- Alternatives considered: Card-first claim admission and a new graph database. The existing local registry and graph projection cover the pilot needs.
- Consequence: Source-supported claims can appear in the private graph and become eligible for D-023/D-024 editorial review without an Anki note. D-022 continues to govern each exact live batch. See [source claim workflow](../08_development/SOURCE_CLAIM_WORKFLOW.md).
- Affected requirements: REQ-04, REQ-05, REQ-06, REQ-09, REQ-11, REQ-13. Superseded decisions: none.

Renumbering note, 2026-12-13: D-048 to D-056 were first recorded on 2026-11-28/29 as D-016 to D-024 in an uncommitted checkout. Main had meanwhile assigned D-016 to D-047 to other decisions, so these entries and every reference to them in this branch were renumbered by adding 32. Content and approval status are unchanged.

## D-048 — bounded first real-data trial
- Status/date/approver: Confirmed, 2026-11-28, owner.
- Context: D-013 and D-014 restricted the technical pilot to synthetic data. The owner requested a move to real available learner data, then explicitly authorized starting and completing implementation with real data and authorized selecting one PDF from the local database.
- Alternatives considered: Continue synthetic-only; scan or connect entire production libraries; or use one owner-authorized, read-only PDF copy in an isolated local trial. The bounded single-source path in `docs/08_development/REAL_DATA_SESSION_PROPOSAL_2026-11-28.md` is the implementation basis.
- Evidence: Owner instructions in this session and the read-only availability inventory. No prior real-data, connector, backup/restore or device test is implied.
- Consequence: Paideia may read one suitable PDF from the local Zotero database without changing Zotero; store its bytes, extracted text, manually authored approved questions and minimal Paideia-native self-rating events in a separate Git-ignored local trial. The trial is loopback-only, uses no external processing, stores no typed answers, and is deleted within 30 days unless the owner chooses retention. Local backup, restore and deletion must be tested. This does not authorize library-wide ingestion, a production connector, Anki data access or grading, cloud processing, Android deployment or a first user-usable release.
- Affected requirements: REQ-03/04/06/08/13 and the D-011 release boundary.
- Superseded decision: D-013 and D-014 are narrowed only for this isolated trial. The existing synthetic pilot and D-012 Anki authority remain in force.

## D-049 — existing-content local feed
- Status/date/approver: Confirmed, 2026-11-28, owner.
- Context: After inspecting the single-PDF trial, the owner clarified that the intended real-data version is a feed using posts, claims and concepts already available in the local Frameworks collection.
- Alternatives considered: Continue the single-PDF question trial; copy the Frameworks records into another store; or read the current approved/reviewed projections on demand from the existing local service. The read-only projection is the bounded path for this correction.
- Evidence: Owner clarification and read-only discovery of 38 approved posts, 396 reviewed claims and 210 concepts from the local Frameworks endpoints at the time of inspection. These counts can change when upstream evidence or approvals change.
- Consequence: Build a loopback-only feed that displays those three existing content types, keeps review status and source provenance visible, and writes no source or learner data. The Frameworks service remains authoritative. The single-PDF trial is retained under D-048's separate retention policy but is not the active feed. This does not authorize Anki grading, new content generation, production collection writes or public sharing.
- Affected requirements: REQ-03/06/08/09/13. This is a read-only feed experiment, not a full connector or first user-usable release acceptance claim.
- Superseded decision: None. It narrows the active task after D-048; D-012 Anki authority remains unchanged.

## D-050 — Anki cards in the existing feed
- Status/date/approver: Confirmed, 2026-11-28, owner.
- Context: The owner explicitly requested integration of actual Anki cards into the existing Frameworks feed, with clear Anki provenance and no grading outside Anki.
- Alternatives considered: Copy-only proposal cards, direct collection access, or a deck-scoped read-through of a supported local Anki API. Only the read-through presents live Anki-owned cards without copying the collection.
- Evidence: Owner instruction in the implementation session. Local inspection found no running AnkiConnect endpoint or installed AnkiConnect add-on, so actual deck and card display still require live verification.
- Consequence: Add an optional, loopback-only AnkiConnect v6 adapter for an explicitly selected deck. Show current due/new card fronts and an Anki browser action; keep answer reveal and grading in Anki. Do not write Anki collection/config data, store card bodies, include copy-only proposals as cards, or infer a Paideia schedule. Live acceptance is pending an available supported API and exact deck selection.
- Affected requirements: REQ-05/06/08/13/18. This does not close any requirement.
- Superseded decision: D-049's three-type feed is extended for Anki cards; D-012's grading authority remains unchanged.

## D-051 — embedded Anki review

- Context: After viewing live cards, the owner requested Anki-like card interactions in the feed and review feedback stored by Anki. The owner explicitly allowed AnkiConnect or direct database writes.
- Alternatives considered: Direct collection writes, copying Anki's reviewer code into Paideia, or using AnkiConnect's supported render and native scheduling APIs. The API path preserves Anki's ownership and avoids a duplicate scheduler.
- Evidence: Anki 25.09.4 with AnkiConnect API v1 reports `cards.render`, `scheduling.predict` and `scheduling.answer` available. A synthetic card in an isolated Anki profile was revealed and rated through the feed; `reviews.list` then showed one Anki-owned `good` learning review with the submitted elapsed time. Live card answer reveal and offered ratings were checked without grading a production card.
- Consequence: The local feed may show Anki-rendered question and answer text and submit offered ratings through `scheduling.answer`, using its session-bound state token. Anki remains the sole scheduler, review historian and grader under D-012. The feed does not write Anki SQLite. Rich media, card template scripts, typed-answer comparison, reviewer hooks, bury/flag/suspend, and full visual parity are not yet established; use Anki's own UI for those behaviors until separately verified.
- Superseded decision: D-050's answer-reveal boundary is expanded by the owner's instruction. D-012's Anki authority remains unchanged.

## D-052 — collection-wide Anki feed

- Context: After seeing only 12 Anki cards, the owner explicitly removed the deck and card-count limits: Paideia should access all decks and all cards.
- Alternatives considered: Keep the selected-deck limit, fetch the entire collection in one response, or page a collection-wide AnkiConnect search. The paged search keeps each response bounded while allowing every card to load.
- Evidence: Owner instruction on 2026-11-28; live AnkiConnect search returned 152 unique cards across 12 decks, and the browser's Anki filter reached 152 of 152 after scrolling. No production review was submitted for this check.
- Consequence: The local feed reads cards in every deck of the active Anki profile regardless of due state, with no product card-count cap. A 100-card transport batch and cursor support scrolling. Nonreviewable cards can reveal their answer but cannot be rated from the feed. All Anki data access and review submissions still go through AnkiConnect; Anki remains the sole grader under D-012.
- Affected requirements: REQ-05/06/08/13.
- Superseded decision: D-050's exact-deck and due/new-only restrictions are replaced. D-012 and D-051 remain in force.

## D-053 — constrained Anki card media display

- Context: After reviewing proposed feed improvements, the owner instructed Codex to continue with the first priority: richer Anki card display.
- Alternatives considered: Copy Anki's reviewer webview, insert arbitrary card HTML/CSS/scripts into the feed, or retain common structural markup and serve referenced media locally. The constrained renderer fits the existing loopback feed and avoids executing card scripts.
- Evidence: The installed AnkiConnect v1 advertises read-only `cards.render` and `media.get`. The live collection had four image cards; a PNG and SVG on one front loaded in the browser. Synthetic tests exercise HTML sanitization, media authorization and image-occlusion answer handling. No production review was submitted.
- Consequence: The feed may show common Anki card structure and referenced image, audio and video files through a same-origin, read-only endpoint. SVG responses use a sandboxed content policy. This is partial visual/media support, not full template, add-on, typed-answer, or reviewer parity. Anki remains the sole grader under D-012.
- Affected requirements: REQ-05/06/13.
- Superseded decision: D-051's text-only presentation limit is narrowed for supported markup and media; its grading path and D-012 remain unchanged.

## D-054 — Anki collection navigation

- Context: After viewing the proposed next improvement, the owner instructed Codex to proceed with a deck picker, card-state filters and a search that reaches cards before their feed page is loaded.
- Alternatives considered: Load the entire collection into the browser for filtering, filter only loaded pages, or query Anki's search API with pagination. The Anki query keeps the result scoped to its authoritative collection and bounded per response.
- Evidence: The installed AnkiConnect v1 `cards.search` supports a query and cursor. In the active profile, `1929` returned four cards, all outside the feed's first page; the exact Laws deck returned 21 cards and `is:new` returned 15. Browser controls showed those counts and restored the mixed feed when Everything was selected. No review was submitted.
- Consequence: The Anki cards view offers an exact deck picker, card-state filter and text/Anki-syntax search over the active profile, with cursor pagination. These are read-only operations. The general mixed-feed text search remains a local search of loaded items. D-012 and all Anki review ownership remain unchanged.
- Affected requirements: REQ-05/06/13.
- Superseded decision: None; extends D-052's collection-wide access.

## D-055 — Anki-owned secondary card actions

- Status/date/approver: Confirmed, 2026-11-28, owner.
- Context: The owner instructed Codex to proceed with the next Anki improvement after collection navigation and had authorized AnkiConnect-mediated card actions. D-012 keeps Anki as the grader and collection writer.
- Alternatives considered: Write collection SQLite directly, mimic Anki actions locally, or call the installed native API. The native API exposes collection undo, suspension and flags; it does not expose bury in this installation.
- Evidence: Installed AnkiConnect API v1 descriptions and synthetic endpoint tests; 20 focused feed tests pass. The live browser displays the action controls without production mutation. A disposable-profile switch failed with `editorConflict`; no native secondary-action transaction or undo sequence was verified in that profile.
- Consequence: The feed may request suspend/resume, flags 0–7 and the latest collection undo through AnkiConnect. A short-lived, one-use feed token gates undo after a feed action, but cannot prevent an intervening action in Anki from becoming the undo target. Bury stays in Anki's UI through Find card in Anki. No direct database writes, copied scheduler or assertion of full reviewer parity is authorized.
- Affected requirements: REQ-05/08/13/18.
- Superseded decision: Narrows D-051's list of secondary actions left to Anki's UI; D-012 remains in force.

## D-056 — native Anki queue for Study now

- Status/date/approver: Confirmed, 2026-11-29, owner.
- Context: The owner directed implementation after the recommendation to give focused study Anki's queue order and counts while retaining collection-wide browsing.
- Alternatives considered: Reorder search results locally, filter `is:due`, or use AnkiConnect's `scheduling.getQueue`. The native queue preserves Anki's current study selection and scheduling choices.
- Evidence: The installed AnkiConnect API returns ordered card IDs and new, learning and review counts. A disposable-profile browser run showed the first queued learning card, moved to the next native card after Good, and restored the original queue after Undo. The live profile's queue was inspected read-only; no production rating was submitted.
- Consequence: Study now shows one card from Anki's current queue and refreshes it after each confirmed rating or Undo. Collection-wide Browse and focused search results remain separate. Anki remains the scheduler, grader and collection writer; the feed does not reconstruct its queue or change deck settings.
- Affected requirements: REQ-05/06/08/13/18.
- Superseded decision: None; extends D-051/D-052 and retains D-012.

## D-047 — learning relations adapted from LP2

- Status/date/approver: Confirmed, 2026-12-12, owner ("Yes, record D-047").
- Numbering: Follows D-046 in the same series. Renumber under D-032 if main differs at merge.
- Context: D-042 and D-046 type relations between knowledge items. Paideia's Objective, Pathway and LearningObject entities had no typed links to each other or to evidence of learning. The owner's lesson-planning project (LP2) has an approved but unimplemented relation vocabulary for instructional design. It replaced a single Heidegger-grounded in-order-to relation that proved too broad to validate. See section 7 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Alternatives considered: overload `for_the_sake_of` for learning links; design a new vocabulary; adapt LP2's (chosen, as internal reuse under REUSE_POLICY).
- Consequence: Eight relation types are added.
  - `contributes_to`: Objective → Pathway or broader Objective.
  - `criterion_for`: success criterion → exactly one Objective.
  - `evidence_for`: learning event or attempt type → criterion.
  - `practises`: LearningObject (post, card, exercise) → Objective.
  - `rehearses`: review item → earlier taught Objective.
  - `addresses`: support or explanation → a named difficulty or misconception.
  - `concerns`: finding → element, relation or revision.
  - `responds_to`: revision → finding or input change.
  - Evidence and review rules:
    - These are design relations that Paideia authors. They are not claims about what sources say, so they need no source span.
    - Each records its author (owner, agent or pipeline), its revision and a review state.
    - Machine-proposed links stay `candidate` until a `decisions` row exists, as in D-042.
    - A link resolving to a valid ID does not prove pedagogical fit. Fit is judged in review, as LP2's refinement requires.
  - Cardinality differs from LP2 for a single self-directed learner: a self-study Objective may have no formal criterion. `criterion_for` still targets exactly one Objective.
  - `for_the_sake_of` (D-046) stays a source-attributed relation and is not used for these links.
  - The D-041 fixture gains one `practises`, one `criterion_for` and one `evidence_for` edge. A pass/fail check traces a card to its Objective, the Objective's criterion, and the claim the card teaches.
  - These types are Paideia-local on export (D-040). Whether LP2 and Paideia should share one vocabulary file is left open. No LP2 code or data is used, and LP2 is not changed.
- Affected requirements: REQ-05, REQ-06, REQ-08, REQ-09 (no status change).
- Superseded decision: Amends D-042 (adds eight types; its rules for knowledge relations are unchanged).

## D-046 — causal and final-cause relations

- Status/date/approver: Confirmed, 2026-12-12, owner ("Can we include cause and final cause?").
- Numbering: Follows D-045 in the same series. Renumber under D-032 if main differs at merge.
- Context: D-042 has no causal type. `implies` is a logical relation between claims; it cannot say that one thing brings about another, or that something exists or is done for the sake of an end. Both are needed for philosophy sources (REQ-16), including Aristotle's account of causes, and for history and science.
- Alternatives considered: express causes through `implies` or `associated_with` (loses the meaning); add all four Aristotelian causes now; add efficient and final cause now and leave material and formal cause until a source needs them (chosen).
- Consequence: Two types are added to D-042.
  - `causes` (efficient cause). X brings about Y. It is directed from cause to effect, and holds between concepts, events, states or processes.
  - `for_the_sake_of` (final cause). X exists or is done for the sake of Y, its end or purpose. It is directed from the means or thing to its end. It is displayed as "final cause: Y".
  - Evidence rule (both types): an aligned source span that states the causal or teleological relation explicitly. Temporal order, correlation or co-mention is not enough; neither is a model's inference.
  - Every such relation records whose assertion it is (the source and author), so "Aristotle holds that X is for the sake of Y" is never shown as Paideia's own claim. A reviewer rationale is required, as for `contradicts`.
  - Machine-proposed causal relations stay `candidate` until a `decisions` row exists, as D-042 requires.
  - Neither type has a CiTO equivalent; both export as Paideia-local types (D-040).
  - The D-041 fixture gains one `causes` edge, one `for_the_sake_of` edge, and one machine-proposed `causes` edge based only on temporal order, which must be rejected. A pass/fail check asserts that the rejected edge is absent from current-graph queries.
  - Material and formal cause can be added by a later decision when a source needs them.
- Affected requirements: REQ-09, REQ-13, REQ-16.
- Superseded decision: Amends D-042 (adds two types; its other rules are unchanged).

## D-045 — REQ-09 wording and D-005 status

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 6. REQ-09 (confirmed) names Neo4j as a candidate; D-005 (proposed) says SQLite first, Neo4j later.
- Alternatives considered: reword REQ-09 to drop Neo4j; mark D-005 confirmed; leave both unchanged.
- Consequence: Both unchanged. Changing a confirmed requirement is not needed, because "candidate" already permits not choosing Neo4j, and the agent should not rewrite a confirmed requirement on a delegated decision. D-044 now states when the candidate is evaluated. D-005 stays proposed until the D-041 experiment and any D-044 measurement report.
- Affected requirements: REQ-09, REQ-18 (no status change).
- Superseded decision: None.

## D-044 — provisional graph-engine threshold

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 5 and recommendation R5. `CONCEPT_EVIDENCE_GRAPH_PILOT.md` named the measures (query complexity, three-hop traversal time, update behaviour, operational cost) but no bar.
- Alternatives considered: no threshold (decide case by case); adopt a graph engine now; a measurable provisional bar (chosen).
- Consequence: Graph queries are written as SQLite recursive queries. Engine evaluation reopens only if, on the Windows host with a synthetic corpus of at least 50,000 passages, 5,000 concepts and 20,000 relations, an interactive three-hop query or a prerequisite closure takes more than 300 ms (median, warm cache), or a required graph algorithm cannot reasonably be written in SQL. Embedded engines (for example Oxigraph, DuckDB property-graph queries, maintained Kùzu successors) are evaluated before any server. The numbers are provisional: the D-041 experiment measures the real baseline, and the lead may propose new numbers from that measurement for owner approval.
- Affected requirements: REQ-09, REQ-14, REQ-18 (no status change).
- Superseded decision: None. Refines how D-005 is tested.

## D-043 — OpenAlex usage under metered pricing

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 4. As checked on 2026-12-12, OpenAlex issues an API key per account and meters usage, with $1 of free usage per day; paid plans start at $5,000 a year. The per-call cost was not checked. D-019 uses OpenAlex for read-only metadata lookups.
- Alternatives considered: stop using OpenAlex; continue without checking; continue within the free allowance after confirming cost (chosen).
- Consequence: Before the next live D-019 OpenAlex request, the agent reads OpenAlex's current per-call costs and records them in `SCHOLARLY_DISCOVERY_PILOT.md`. Usage stays within the free daily allowance. Any paid plan or prepaid credit needs the owner. If the free allowance cannot cover typical lookups, Crossref and Wikidata are the fallbacks. OpenAlex topics never become Paideia concepts.
- Affected requirements: REQ-03, REQ-10.
- Superseded decision: None. Operates within D-019.

## D-042 — relation types and evidence rules

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 3. The domain model lists support, contradiction, implication, historical influence, association and prerequisite. The report's proposed list omitted implication and added qualification.
- Alternatives considered: the report's six types; the domain model's six; the union of both (chosen), so the domain model is not narrowed.
- Consequence: Relation types and their minimum evidence:
  - `supports`, `contradicts`, `qualifies`, `implies` (between claims): aligned source spans for both ends. `contradicts` and `qualifies` also need a reviewer rationale naming the point of disagreement or limit.
  - `historically_influenced` (between concepts, works or people): an aligned source span that states the influence; inference from dates alone is not enough.
  - `prerequisite_of` (between concepts or objectives): either an aligned source span or a recorded pedagogical rationale labelled as inference, never presented as a source statement.
  - `associated_with`: may come from an Obsidian link, a co-mention or a topic assignment without spans; it is never shown as support.
  Every relation has a review state. A machine-proposed relation stays `candidate` until a `decisions` row records a reviewer's acceptance of its exact revision. Types map to CiTO terms on export where they fit (D-040); the list can grow only by a later decision.
- Affected requirements: REQ-09, REQ-13.
- Superseded decision: None.

## D-041 — synthetic ontology/graph experiment

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 2 and section 4.
- Alternatives considered: no experiment, deciding from documentation only; the experiment on real sources; the experiment on fictional data (chosen).
- Consequence: A bounded task may build the section 4 experiment:
  - Data: fictional fixture only. No Zotero, Anki, Obsidian or real PDFs, and no external network calls.
  - Dependencies: LinkML, RDFLib, pySHACL and pyoxigraph may be installed in a test-only environment, not in `requirements.txt`, after each passes a REUSE_POLICY check (exact version, licence, dependencies, security, maintenance) recorded in the component registry.
  - Acceptance: the nine pass/fail checks in report section 4, plus the D-044 measurement.
  - Not approved by this decision: adoption of any of the four libraries in product code; extraction phases 3 and 4 (D-029); any change to existing stores.
- Affected requirements: REQ-09, REQ-10, REQ-13 (implementation evidence only).
- Superseded decision: None.

## D-040 — standards mapping rule for concept, claim and relation tables

- Status/date/approver: Confirmed, 2026-12-12, owner. The owner delegated the choice to the agent ("Make these decisions for me.") after reading the six open decisions in section 5 of `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md`.
- Numbering: D-038 and D-039 are used by open PR #12, so these start at D-040. Renumber under D-032 if main differs at merge.
- Context: Report decision 1 and recommendation R1. Phases 3–4 of the extraction redesign propose `concepts`, `concept_aliases`, `claims`, `claim_revisions` and `decisions`; no relation table is designed yet.
- Alternatives considered: no rule (design ad hoc); an RDF store as the primary store; SQLite with a standards mapping (chosen).
- Consequence: When those tables are designed, Paideia's own IDs stay primary and each table documents its export mapping: concepts and aliases to SKOS (at most one preferred label per language; `exactMatch` only for verified external IDs, with rejected matches kept), passage evidence to Web Annotation selectors (document hash, page, exact quote and offsets, extraction version), runs, revisions and review decisions to PROV-O, and relation types to CiTO where they fit. Any RDF or graph store is a disposable projection, never edited directly. No dependency is adopted, and phases 3 and 4 still need their own approval under D-029.
- Affected requirements: REQ-09, REQ-13, REQ-14.
- Superseded decision: None.

## D-037 — Zotero Web API for metadata-only references

- Status/date/approver: Confirmed, 2026-12-05, owner ("Yes, switch").
- Numbering: Recorded on its branch as D-034. Renumbered to D-037 under D-032 before merging, because open PRs #7, #8 and #9 already use D-033 to D-035.
- Context: D-036's local grant did not persist. A later authorization call reopened Zotero's dialog (the owner confirmed it appeared) and timed out. The owner's ignored `.env` already holds `ZOTERO_WEB_API_KEY`. A permission check that did not print the key showed personal-library read, write, notes and files access.
- Alternatives considered: Accept a local prompt for every session; or write bibliographic metadata through the Web API, which needs no prompt, while keeping PDFs local.
- Scope: `source_ingest.reference_import` plans references, checks for duplicates (by DOI, ISBN, and normalized title plus item type, so a different edition is not a duplicate), requires `approved: true`, rechecks before writing, creates items with planned keys, and reads each back. The key is read at runtime and never written to manifests. Records contain only bibliographic fields; no file, abstract or private text is sent. PDF attachments still use `paper_import` through the local API, with its prompt, because D-020 forbids uploading private PDFs to the Web API.
- Risk: The `.env` key is a standing write credential for the whole library. The owner can revoke it at zotero.org. New items reach the desktop library on the next sync.
- Evidence: 5 synthetic tests (identifier requirement, edition-aware duplicates, approval gate, readback, idempotency, changed-record block). A live read-only plan found the existing items `7CHXFHGN` and `T66VCZWP` and wrote nothing. No live Web API write had been made when this was recorded. First live use, the same day: the first apply was rejected with HTTP 428, because key-based creates must carry `version: 0`; nothing was written. After the fix, seven owner-approved framework references were created and read back (9489KYBM, YDN5M24Z, U2PMKI6C, Z4Y5UQDW, 8C3RXVVV, THDZUXL6, GVRZAMRG). A repeat apply reported `already_written` for all seven, and all seven were visible in the desktop library through the local API.
- Affected requirements: REQ-03/10/13.
- Superseded decision: Replaces D-036's mechanism for metadata writes. D-036 still applies to local PDF writes, which prompt.

## D-039 — court cases and government reports without catalog numbers

- Status/date/approver: Confirmed, 2026-12-10, owner ("Add the US boarding school report and Lau too", after being told both needed a rule change).
- Context: For the READ 520 table on punishing and supporting home languages, the owner chose the US Department of the Interior's *Federal Indian Boarding School Initiative Investigative Report* (May 2022) and *Lau v. Nichols*, 414 U.S. 563 (1974). The report has no DOI, ISBN or OCLC number that could be verified, and a court case has none of these; D-037/D-038 refused both.
- Alternatives considered: Accept an official identifier in the tool; write the two records outside the tool as logged exceptions; or leave them out.
- Scope: A `case` record is identified by its reporter citation (`reporterVolume` `reporter` `firstPage`) and must also carry `caseName`, `dateDecided` and `court`; creators are optional. A `report` record may be identified by its official https URL when the host is a government domain (`.gov`, `.gov.au`, `.gc.ca`, `.govt.nz`, `.gov.uk`) and `institution` is set. Duplicates are found by the same citation or URL, or by title and type as before. Approval, recheck and readback are unchanged. Citations and URLs must still be verified against the official publication before planning.
- Evidence: One new synthetic test (case and report validation, duplicate matching across formatting differences, approved write and readback); full suite run before commit.
- Affected requirements: REQ-03/13.
- Superseded decision: None; extends D-037 and D-038.

## D-038 — OCLC number as a reference identifier

- Status/date/approver: Confirmed, 2026-12-10, owner (chose "Allow OCLC" when asked how to import Lambert, 1974).
- Context: The owner asked for Lambert (1974), "Culture and language as factors in learning and education", a chapter in Aboud & Meade (Eds.), *Cultural factors in learning and education* (pp. 91–122). The volume is a 1974 symposium proceedings with no DOI or ISBN; its catalog record is OCLC 2966647. D-037's tool refused any record without a DOI or ISBN.
- Alternatives considered: Accept a verified OCLC number in the tool; write this one record outside the tool as a logged exception; or have the owner add it by hand.
- Scope: A `book` or `bookSection` record may carry `OCLC: <digits>` in `extra` as its identifier. The OCLC number is searched during duplicate checks. Because a chapter's OCLC number names the whole volume, a shared OCLC number marks a duplicate only between two `book` records; chapters still need a title and type match. Other D-037 checks (approval, recheck, readback) are unchanged. The number must still be verified against a catalog record and the citing sources before planning.
- Evidence: One new synthetic test (OCLC validation, chapter versus volume duplicates, approved write and readback); full suite 145 tests passed, 5 skipped. Live use: plan found no duplicate; approved apply created `3W6HNY88` and read it back; a repeat apply reported `already_written`; the item was visible in the desktop library through the local API. Identity was checked against two reference lists in the library (García & Wei 2015; García & Kleifgen) and the Open Library catalog record (OCLC 2966647); ERIC ED096820 is the 1973 symposium-paper version.
- Affected requirements: REQ-03/13.
- Superseded decision: None; extends D-037.

## D-036 — standing Zotero trust for Paideia

- Status/date/approver: Confirmed, 2026-12-05, owner ("The two apps should trust each other by default").
- Numbering: Recorded on its branch as D-033. Renumbered to D-036 under D-032 before merging, because open PRs #7, #8 and #9 already use D-033 to D-035.
- Context: Zotero 10's loopback API asks the owner to approve each new app name at `/local/authorize`. On 2026-12-05 the owner chose Always Allow for `Paideia reviewed paper additions`. Three follow-up authorization calls then returned `remember: true` in 1.3–2.1 s with no dialog. The book-chapter importer used a different name and could still trigger a prompt.
- Alternatives considered: Keep the per-session prompt; store a long-lived write key in Paideia's ignored `.env`; or rely on Zotero's remembered grant under one shared app name. The third option keeps the grant in Zotero, where the owner can revoke it, and stores no new secret in Paideia.
- Scope: All Paideia Zotero writers use `book_chapters.pipeline.ZOTERO_APP_NAME`. Reads already need no authorization. The grant removes only the dialog. D-020 limits stay the same: owner-selected sources only, duplicate check, no bulk import, write log and readback.
- Risk: Any local program that sends the same app name receives a write key without a prompt. The loopback endpoint is not reachable from other machines. The owner can revoke the grant in Zotero, which brings the prompt back.
- Later evidence (2026-12-05): A fourth authorization call, about an hour later, did not return within 180 s and timed out; no item was written. The grant may not persist reliably, or Zotero may have shown a dialog that nobody answered. Until this is resolved, writers should expect a possible prompt and fail safely without writing. Do not treat silent authorization as guaranteed.
- Affected requirements: REQ-03/10/13.
- Superseded decision: None. Operates within D-020.

## D-035 — bounded hosted-model comparison for the drafter

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Make the recommended decisions and update the documents") and asked for the comparison to run in a new session ("run you online model/agent and compare with the locals").
- Context: D-028 option (b), owner-consented external processing for named sources, needs its own decision. The owner expects a hosted agent to be more reliable than the phase 2 local drafter (D-033) and wants the difference measured on one chapter before choosing.
- Alternatives considered: keep local-only processing; send whole books to a hosted API; a bounded comparison on named passages (recommended).
- Consequence:
  - Named sources: the trial textbook already in the private corpus store, limited to (1) the 32 annotated paragraphs of the D-033 reference set and (2) one chapter chosen by the comparison session.
  - Hosted processor: a Claude Code agent session, the same channel as D-034. No other external service receives source text, and no batch API job is submitted.
  - The agent drafts independently from the same paragraph inputs as the local stage. It does not see the local candidates or the reference claims while drafting.
  - Its output is grounded, checked and scored by the same `corpus` code, and stored only under the Git-ignored `data/`.
  - Tuning-split adjustments only; held-out is scored once.
  - A change of drafter, or any wider external processing, needs a later owner decision on the results. The owner's spot-check under D-034 must come first.
- Affected requirements: REQ-04, REQ-12, REQ-13.
- Superseded decision: None. D-017 and D-028 stay in force outside this bounded comparison.

## D-034 — agent reading of source passages for evaluation work

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Make the recommended decisions and update the documents").
- Context: D-017 forbids sending source content to external services. Agent sessions have nonetheless read source pages and passages in-session for editorial review (D-023, D-024), for the frozen evaluation targets, and in phase 2 for the full-paragraph reference annotations (`EXTRACTION_PHASE2_CANDIDATES.md`). The practice was never recorded as a decision.
- Alternatives considered: forbid it, so annotations and reviews would be owner-only; allow it for evaluation, annotation and editorial work in sessions the owner runs (recommended); allow general hosted processing of sources.
- Consequence:
  - Agent sessions the owner runs in this repository may read owner-selected source passages in-session to annotate, evaluate, review and edit. This confirms the phase 2 annotation and the earlier practice.
  - Automated pipeline stages stay local under D-017 and D-028.
  - No source text, titles, personal names or machine paths go into commits, shared packets or review files.
  - References written by an agent are marked as such. Before such a reference set decides a model choice involving a model of the annotator's own family, the owner spot-checks a random sample of at least 20 of its claims against the pages, and the result is recorded.
- Affected requirements: REQ-10, REQ-13.
- Superseded decision: None. Clarifies D-017 for in-session agent work.

## D-033 — phase 2 acceptance and drafter

- Status/date/approver: Confirmed, 2026-11-29, owner ("Accept phase 2").
- Context: D-029 acceptance test on the held-out full-paragraph annotations (`EXTRACTION_PHASE2_CANDIDATES.md`). With `qwen3:14b`, coverage was 0.841 against a baseline of 0.047, and strict qualifier preservation was 0.867 against 0.333; both criteria were met. Support by span containment was 0.978 (88 of 90) against the baseline's 1.000 (5 of 5), so the literal "at least baseline" was missed by two matches. In both, the model split a two-sentence reference claim into two correct claims. The 95% intervals overlap (0.92–0.99 against 0.57–1.00).
- Alternatives considered: accept phase 2 with the support result read as no statistically meaningful drop (the proposal's adoption rule); hold phase 2 until support reaches 1.000 on held-out.
- Consequence: Phase 2 is accepted. `qwen3:14b` (Ollama digest `bdbd181c33f2`, chosen on the tuning split under D-028 and recorded as a `model_selection` run) is the local drafter, and MiniCheck-Flan-T5-Large is the support checker. Candidates remain unapproved review items; nothing is published or written to Anki, Zotero or editorial stores. Phases 3 and 4 still need their own approval (D-029).
- Not decided here: whether the agent's in-session reading of source paragraphs to write reference annotations is acceptable under D-017, and the planned comparison with a hosted model, which needs a change to D-017/D-028.
- Affected requirements: REQ-04, REQ-13 (implementation evidence only).
- Superseded decision: None.

## D-032 — extraction redesign lead and decision numbering

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Answer the questions for me with the best recommended option") and approved the agent's recommendation by that instruction.
- Context: Proposal question O5 and the governance prerequisite in `EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md`. Codex's pipeline changes on `codex/anki-evidence-plan` are already merged into main (PR #6), together with phase 1 (PRs #4 and #5). Decision IDs D-016 to D-024 on `codex/synthetic-feed-prototype` collide with the IDs on main.
- Alternatives considered: Codex leads; Claude Code leads; no single lead. For numbering: renumber main, or keep main and renumber the unmerged branch.
- Consequence: Claude Code is the lead for the extraction redesign (`corpus/` and the phase 2–4 stages) and integrates accepted changes there. Codex keeps ownership of its existing modules and of the feed and trial work; changes by either agent to the other's area go through a task record. Main's numbering is canonical. Any unmerged branch, including `codex/synthetic-feed-prototype`, renumbers its decisions after the highest ID on main before merging, and records the old-to-new mapping.
- Affected requirements: REQ-11 (governance).
- Superseded decision: None.

## D-031 — migration of existing claims and posts

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Answer the questions for me with the best recommended option") and approved the agent's recommendation by that instruction.
- Context: Proposal question O4.
- Alternatives considered: Import existing records (recommended); rebuild claims and posts from sources.
- Consequence: Existing claim and post revisions are imported into the corpus store unchanged, with their revision hashes, history and a `migrated_from` link. Old stores stay read-only until phase 4 passes, then are archived under the retention decision. Rebuilding is not used, because it would break approved revision hashes and lose the editorial record. Migration itself is phase 4 work and is not approved by this decision.
- Affected requirements: REQ-13.
- Superseded decision: None.

## D-030 — redesign dependencies and review screen

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Answer the questions for me with the best recommended option") and approved the agent's recommendation by that instruction.
- Context: Proposal question O3 and the component table in section 5 of the proposal.
- Alternatives considered: Authorize review of all listed components or none; build the review screen or adopt Argilla.
- Consequence: Agents may run the REUSE_POLICY check (exact version, license, dependencies, security, maintenance) on each section 5 component when its phase needs it, and record the result before adoption. Adoption of a dependency that fails or has an unresolved license is not authorized. The review screen is built in the existing loopback app, which avoids a separate server and keeps data local; Argilla is not adopted. Built-in SQLite features are preferred, and optional tools (DSPy, Apache Hamilton) are not adopted unless a phase shows a measured need.
- Affected requirements: REQ-10, REQ-14.
- Superseded decision: None.

## D-029 — phase 2 of the extraction redesign

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Answer the questions for me with the best recommended option") and approved the agent's recommendation by that instruction.
The owner also stated "Phase 2 is approved".
- Context: Proposal question O2. Phase 1 (corpus store, structure, sentences, search, scorer and baseline) is merged into main; the phase 0 methods are scored on the held-out split as the baseline (see `DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md`).
- Alternatives considered: Approve all phases at once; approve phases one at a time on their acceptance results (recommended).
- Consequence: Bounded implementation of phase 2 is approved: a candidates stage with span-first extraction per paragraph, schema-enforced output, span alignment, the deterministic qualifier and attribution rules, and an independent support check, all scored with the corpus scorer. Real sources are processed locally only under D-017 and D-028, in Git-ignored stores. Candidates never approve, publish or write to Anki, Zotero or editorial stores. Extending the reference set with full-paragraph annotations, which coverage needs, is part of this phase. Acceptance (proposal section 7): on held-out data, coverage at least 5× baseline, support at least baseline, qualifier preservation above baseline. Phases 3 and 4 need their own approval.
- Affected requirements: REQ-04, REQ-09, REQ-13, REQ-14 (implementation evidence only).
- Superseded decision: None.

## D-028 — extraction model and processing location

- Status/date/approver: Confirmed, 2026-11-29, owner. The owner delegated the choice to the agent ("Answer the questions for me with the best recommended option") and approved the agent's recommendation by that instruction.
- Context: Proposal question O1. The recorded phase 0 results show the current Qwen3-1.7B drafter preserves neither target claims nor qualifiers. The owner's machine has a 24 GB GPU.
- Alternatives considered: (a) a larger local model; (b) owner-consented external processing for named sources; (c) keep the current model. Option (a) is chosen: it keeps the local-only boundary of D-017 and needs no new data policy, and (c) would leave phase 2's targets out of reach.
- Consequence: The phase 2 drafter is a local open-weight model that fits in 24 GB (for example a quantized model in the 14–32 billion parameter range), served by a local runtime with schema-enforced output. Candidate models are compared with the corpus scorer on the tuning split, and the choice is confirmed on the held-out split and recorded in `runs`. Model license and source are checked under D-030. No source text is sent to external services. If no local model meets phase 2's targets, option (b) needs a separate owner decision.
- Affected requirements: REQ-04, REQ-12, REQ-13.
- Superseded decision: None.

## D-027 — Frameworks concept study material

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Use the concept profiles to add definitions, examples, and bilingual classroom suggestions to the private Frameworks posts and propose corresponding Anki edits.
- Consequence: The editorial workflow retains original PDF citations for definitions and sourced examples, and explicitly labels illustrative examples and classroom suggestions. Exact post revisions follow D-023 and D-024. The Anki deliverable is a proposal under the D-022 workflow.
- Affected requirements: REQ-04/05/06/13.

## D-026 — unified Frameworks knowledge graph

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Link current reviewed Frameworks claims to explicitly assigned concepts, supporting PDF pages, approved posts and current Anki card records. Browse the result in the private Paideia app.
- Consequence: The graph is a read-only projection of the evidence and editorial stores. Claim support comes from reviewed evidence and original page checks. D-018's candidate mentions retain their discovery role.
- Affected requirements: REQ-04/05/06/09/13.

## D-025 — local private study reader

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Read the approved private feed through the local Paideia app, display source citations, and practice recall against the reviewed key points.
- Consequence: The configured reader uses the D-023 editorial handoff and browser memory for notes and recall. It reads the editorial and claim databases through read-only connections on loopback. D-013 continues to govern the synthetic event store.
- Affected requirements: REQ-04/06/13.

## D-024 — agent editorial authority for private study posts

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: The agent is the responsible editor for private Paideia study posts assembled from current supported paraphrases with verified original PDF page citations.
- Evidence: The owner explicitly granted standing authority after the Frameworks editorial trial and the discussion of who may approve posts.
- Consequence: The agent examines each exact revision against the original pages, checks the recall question for misleading implications, and records its identity, decision, and rationale. It may approve a revision that satisfies these checks without separate owner signoff, or request changes when the checks fail. It refers decisions beyond this private workflow to the owner. The approval command verifies the exact revision and citations in the private feed afterward.
- Affected requirements: REQ-04/06/11/13.
- Relationship: D-024 assigns the editor for D-023. Each revision still requires an explicit editorial decision.

## D-023 — private study posts

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Draft private study posts from reviewed claims, cite original PDF pages, and queue drafts for editorial review before feed eligibility.
- Consequence: An editorial decision must identify the exact draft. A private feed handoff uses only approved revisions whose evidence is still current.
- Affected requirements: REQ-04/06/13.

## D-022 — reusable Anki edit workflow

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Rehearse explicit Anki revisions on a local copy, apply the exact approved batch, verify scheduling and history, and queue only its revised claims.
- Consequence: A workflow implementation can be exercised on disposable collections. An individual run's live edit still depends on its recorded local batch approval. D-012 continues to govern scheduling authority.
- Affected requirements: REQ-05/08/13.

## D-021 — source discovery and local ingestion

- Status/date/approver: Confirmed, 2026-11-27, owner.
- Scope: Discover and ingest sources needed to support Paideia. Use the existing local ingestion policy for PDFs and retain bibliographic and attachment provenance. Build the private evidence review queue.
- Evidence: The owner confirmed authorization after reviewing the first group and the two staged priority attachments.
- Consequence: Local ingestion is no longer limited to the first D-017 source group. The local data handling policy, Zotero production write boundary under D-020, and Anki authority under D-012 continue to apply.
- Affected requirements: REQ-03/04/05/06/10/13.

## D-020 — reviewed paper additions to Zotero
- Status/date/approver: Confirmed, 2026-11-26, owner (explicitly approved adding the supplied paper and local PDF to Zotero and ingesting it; subsequently authorized updating AGENTS.md to allow paper additions).
- Context: Scholarly discovery found an apparently missing primary funds-of-identity article, and the owner supplied its PDF. The existing discovery prohibition needed a narrow owner-approved exception for reviewed paper imports.
- Alternatives considered: Keep the file local without a Zotero reference; allow automatic import of all search hits; or permit reviewed owner-selected papers with duplicate and hash checks. The owner chose the reviewed import for this paper and authorized the standing paper-addition rule.
- Scope: Add bibliographically checked paper references and local PDF attachments to Zotero for owner-selected sources. Record source identity, duplicate review, attachment hash and readback. This specific article may enter the D-017 ignored local Docling database under the same local-only retention and no-external-content policy. Do not bulk import search results, upload private PDFs to the Zotero Web API, modify unrelated records, or promote extraction to verified claims/cards/posts without source review.
- Evidence: Owner instruction, publisher citation and original PDF first-page review; extraction and write checks are recorded in the task handoff, not assumed at approval time.
- Consequence: AGENTS.md gains a narrow Zotero paper-write exception. D-019 discovery candidates remain proposals; papers are added only after review. D-012 Anki authority and D-017 source-data policy remain unchanged.
- Affected requirements: REQ-03/04/09/10/13.
- Superseded decision: None; clarifies the production-data discovery boundary for selected Zotero papers.

## D-016 — reusable book chapter tool
- Status/date/approver: Confirmed, 2026-11-26, owner ("proceed" after the assistant explained that no reusable pipeline existed).
- Context: A one-off *Funds of Knowledge* split worked but did not handle arbitrary new books.
- Alternatives considered: Continue one-off scripts; create an automatically writing importer; or build a reusable local planner with human-reviewed manifest and explicit Zotero apply step. The owner approved proceeding with the pipeline; the bounded review-gated scope is the implementation choice.
- Evidence: Earlier owner-authorized Zotero chapter creation and read-only chapter discovery pilot. Synthetic tests and read-only checks are reported in the new pipeline handoff, not treated as evidence available at approval time.
- Consequence: Implement a local chapter planning/splitting and Zotero write tool using pinned `pypdf` and the documented local API. No automatic production Zotero writes during development. This does not approve Paideia database ingestion of private sources, change D-013, or settle real-source retention and external-processing policy.
- Affected requirements: REQ-03/04/10/13.
- Superseded decision: None; this is a bounded scope addition beyond D-014.

## D-017 — local-only real-source extraction pilot
- Status/date/approver: Confirmed, 2026-11-26, owner (explicit response approving the proposed local-only pilot policy).
- Context: The owner requested ingestion of selected Zotero books, chapters and papers with Docling. D-013 required a later approved policy and scope before private sources entered Paideia's database.
- Alternatives considered: Continue synthetic-only tests; use external processing/automatic sync; or allow a bounded local-only derived-data pilot. The owner approved the local-only option.
- Scope and policy: The first mapped source group may be extracted into an ignored local SQLite database. Store extracted text, table cells, figure metadata, source locators and hashes. Leave original PDFs in Zotero. Send no source content to external services; make no automatic backup; retain derived records until explicit owner deletion. Do not collect real learner events or change Anki. Public DOI-only metadata lookup for alternative formats is permitted as source discovery, not source-content transfer.
- Evidence: The prior chapter discovery experiment, source candidate mapping, installed Docling 2.82.0 and synthetic store checks. Ingestion results and quality caveats are reported separately; the owner approval itself does not validate extraction fidelity.
- Consequence: A separate real-source ingestion database and code path may be used for this bounded group. The D-014 study loop remains synthetic under D-013. Broader source import, backups, exports, sync, external AI processing, retention changes and use of derived claims/cards require later decisions.
- Affected requirements: REQ-03/04/10/13.
- Superseded decision: None; D-013 still governs the synthetic technical pilot and all unapproved real-data uses.

## D-018 — local concept-to-evidence graph proof
- Status/date/approver: Confirmed, 2026-11-26, owner (accepted the concept-to-evidence map suggestion and directed work on a graph database, NER and external graphs).
- Context: The first approved local source group and Frameworks card review reveal a concrete use case: find passages associated with course concepts, then validate claims for feed posts and graphs.
- Alternatives considered: Documentation only; immediately stand up Neo4j and import external graphs; or start with an auditable local graph projection from existing extraction records. The latter is the bounded implementation choice, not an owner selection of final database technology.
- Scope: Project candidate concept/person mentions and source locators from the D-017 group into ignored local derived storage. Use public labels only for optional external entity searches. No private passage text leaves the device; no external processing of sources, production Anki/Zotero writes, automatic post/card publication, real learner events, or new backup/sync policy.
- Evidence: Existing D-017 extraction identity and read-only card review; pilot counts and synthetic tests are reported separately and do not validate NER accuracy or source claims.
- Consequence: REQ-09 receives a bounded proof path. SQLite edge tables are the current prototype; Neo4j remains a candidate pending measured need. Claims, posts and Anki proposals remain review-gated, and broader derived-content use still needs a decision.
- Affected requirements: REQ-04/06/09/13/18.
- Superseded decision: None; D-013/014/017 retain their respective boundaries.

## D-019 — scholarly metadata discovery pilot
- Status/date/approver: Confirmed, 2026-11-26, owner (directed inspection and use of Research MCP API keys and work on scholarly search pipelines; later confirmed keys were copied to Paideia's ignored `.env`).
- Context: The Frameworks deck review identified missing primary sources, while Google Knowledge Graph returned entity IDs rather than works or evidence.
- Alternatives considered: Automate Google Scholar pages; import Research MCP's full provider runtime; or build a narrow documented-API metadata pilot. The narrow pilot is the implementation choice; no final source provider or license adoption is approved.
- Scope: Query public scholarly metadata through OpenAlex and CORE, optionally validate DOI metadata with Crossref and compare candidate titles/DOIs with Zotero read-only. Keys are read only at runtime from ignored local configuration, never copied into code or reports. No private passage text is sent, no PDFs downloaded, no Zotero/Anki writes, and no candidate becomes an evidence claim automatically.
- Evidence: Read-only Research MCP provider/key-name audit, current public provider documentation, synthetic tests and small live requests. Discovery results are reported separately; they do not validate article contents or search coverage.
- Consequence: REQ-03/04/09/10 receive a candidate acquisition route. Semantic Scholar and broad/bulk import remain deferred. D-017 source retention and D-018 graph evidence gates still apply.
- Affected requirements: REQ-03/04/09/10/13/18.
- Superseded decision: None.
