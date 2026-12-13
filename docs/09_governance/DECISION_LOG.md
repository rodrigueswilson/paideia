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
| D-048 | Confirmed | Authorize one isolated local real-data PDF trial under the 2026-11-28 bounded data policy and implementation scope |
| D-049 | Confirmed | Show existing approved posts, reviewed claims and concepts together in a read-only local feed |
| D-050 | Confirmed | Add a bounded Anki card view to the existing local feed; Anki remains the grader |
| D-051 | Confirmed | Embed answer reveal and Anki-native ratings in the local feed through AnkiConnect |
| D-052 | Confirmed | Read all decks and all cards in the active Anki profile through the local feed |
| D-053 | Confirmed | Display supported Anki card structure and local media through a constrained feed renderer |
| D-054 | Confirmed | Search all Anki cards and filter by exact deck or card state in the local feed |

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
