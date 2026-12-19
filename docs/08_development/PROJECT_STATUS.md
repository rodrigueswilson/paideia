# Project status — Phase 0, 2026-11-25

Completed: v0.1 documentation and collaboration templates; local Git baseline and public repository; two review submissions; provisional synthesis and decision sheet; draft requirement coverage, pilot contracts and acceptance scenarios; preliminary read-only Research MCP code inventory. On 2026-11-25 the owner confirmed technical-pilot scope (D-011), interim Anki grading authority (D-012), synthetic-only pilot data (D-013), bounded pilot implementation scope (D-014), and a sanitized public GitHub repository (D-015). A synthetic loopback pilot is implemented on a review branch and has focused tests. The frozen v0.1 master specification hash remains unchanged.

Pending: review and integration of the technical pilot; exact first user-usable release coverage, Anki integration mechanism, real learner-data policy, final finding dispositions and approved requirement-to-milestone traceability; bounded integration and extraction experiments; broader dependency/license checks; literature review; later architecture and broader scope decisions.

Current authorized scope: documentation, read-only discovery, and the bounded synthetic technical pilot of D-014. No production data changes, production integration/device tests, or empirical learning validation have occurred. The Research MCP inventory inspected code structure only and did not execute it. Apart from D-011 through D-015, synthesis recommendations remain unapproved.

Update, 2026-11-26: The owner separately authorized a one-book Zotero chapter creation, completed and recorded in the book chapter discovery report. The owner then approved development of a reusable, review-gated local chapter tool (D-016). Its synthetic tests and two read-only book checks are recorded in `BOOK_CHAPTER_PIPELINE.md`. It has not written a second real book or imported real source content into Paideia. D-013 remains unchanged.

Later update, 2026-11-26: The owner approved a bounded local-only real-source Docling pilot (D-017). Eleven mapped Zotero chapter/article PDFs were ingested into a separate ignored local SQLite database; source PDFs remain in Zotero. The new extraction path and aggregate readback are recorded in `DOCLING_SOURCE_INGEST_PILOT.md`. All extracted elements remain unreviewed; the synthetic study loop, Anki and real learner events remain outside this pilot.

Graph update, 2026-11-26: Under D-018, a separate local graph projection was built from the approved extraction group. It creates candidate concept/person mentions with source and passage locators but no claim-support edges or published feed posts. Synthetic tests and the real-group smoke check are recorded in `CONCEPT_EVIDENCE_GRAPH_PILOT.md`. Neo4j, broad NER, external graph import, and feed publication remain open.

Scholarly discovery update, 2026-11-26: Under D-019, a read-only metadata search pilot uses OpenAlex and CORE, optionally checks Crossref and searches Zotero for exact matches. Keys are read at runtime from ignored local configuration. Synthetic tests and bounded live requests passed; one primary funds-of-identity article was identified as a candidate source. No PDF was downloaded, no Zotero record was created, and no claim or card was generated.

Reviewed paper update, 2026-11-26: The owner supplied the primary funds-of-identity article, approved its Zotero addition and D-017 local ingestion, and authorized future reviewed paper additions (D-020). The article and local PDF attachment passed Zotero readback. The source database now holds 12 extractions, and a fresh D-018 graph projection holds candidate mentions for the expanded set. The reusable importer, checks, counts and review limits are recorded in `PAPER_IMPORT_PILOT.md`. Anki cards and claim/post publication remain unchanged.

Anki evidence update, 2026-11-27: The owner directed execution of the eight-step evidence review workflow. The private workbench connects the copied Frameworks deck to the approved local source group, records page checks and proposed card corrections, and assembles a private study draft. The first pass covers 23 cards and 38 claims, including 25 dispositions and 13 claims still awaiting checks. See [the workbench guide](ANKI_EVIDENCE_WORKBENCH.md) for limitations and retrieval measurements. This is partial evidence for REQ-04/05/06/13. D-012 continues to govern Anki grading and D-020 governs selected Zotero paper additions.

Queue update, 2026-11-27: D-021 records broader owner authorization for source discovery and local ingestion as needed. The two priority PDFs passed ingestion, bringing the local database to 14 sources. The [review queue](ANKI_EVIDENCE_WORKBENCH.md#review-queue) has candidates for all eight claims that remain open after the second review pass.

Frameworks review completion, 2026-11-27: The final eight claims received dispositions through the local queue after original-PDF checks. Across 23 cards and 38 claims, 20 are supported, 9 qualified, 3 contradicted, and 6 have insufficient evidence. The private edit packet records source-backed replacements and remaining gaps.

Frameworks Anki revision, 2026-11-27: The owner authorized the proposed edits. A rehearsal and live readback through Anki 25.9.4 verified 18 existing note edits and one new card from a split question. The deck now has 24 cards. Existing card IDs, scheduling, tags, and review history were preserved. The revised claim queue recorded 20 supported claims from previously checked sources, with five supported claims carried forward on retained cards. The old dispositions remain available in the private review history.

Reusable Anki edits, 2026-11-27: Under D-022, the [edit workflow](ANKI_EDIT_WORKFLOW.md) turns the Frameworks steps into a CLI. The disposable backend checks exercised rehearsal, approval, stale collection rejection, schedule and review preservation, and batch-scoped queueing.

Private post workflow, 2026-11-27: Under D-023, the [study post workflow](STUDY_POST_WORKFLOW.md) assembles active supported claims, cites verified original PDF attachments and pages, and queues an exact revision for editorial review. The Frameworks comparison draft has three cited claims and is pending. The approved-only feed handoff is empty.

Frameworks editorial review, 2026-11-27: Three paraphrases passed checks against two original PDF pages. The approved revision and all three page citations were verified in the private feed handoff. The workflow guide records opportunities to group source page checks and automate feed readback.

Editorial packet, 2026-11-27: The private packet groups claims by original PDF page and displays each hash-verified page beside its claims. The approval command now checks the exact revision and citations in the dynamic feed handoff. The Frameworks packet contains two original pages and three claims.

Editorial authority, 2026-11-27: Under D-024, the owner assigned the agent responsibility for editorial approval of private study posts that satisfy the documented original-source checks. The agent records a decision on each exact revision.

Frameworks study posts, 2026-11-27: Seven additional private posts cover the 22 active supported claims outside the first study post. Each revision passed editorial review against the original pages and was verified in the private feed. The eight approved posts cover all 25 active supported Frameworks claims.

Private reader, 2026-11-27: D-025 connects the approved feed to the [local Frameworks reader](PRIVATE_FRAMEWORKS_READER.md). Eight posts and 25 cited claims passed live readback. Recall questions, key point reveal, and browser-local practice were verified at desktop and phone widths.

Unified Frameworks graph, 2026-11-27: D-026 connects all 25 current reviewed claims to 16 concepts, 23 original PDF pages, eight approved posts and 24 Anki card records in the [local knowledge graph](FRAMEWORKS_KNOWLEDGE_GRAPH.md). Desktop and phone checks verified its main browsing and navigation paths.

Frameworks concept study material, 2026-11-27: Eight approved replacement posts include all 16 profiles alongside the 25 reviewed claims. The profiles include nine examples from the sources, seven illustrative examples, and bilingual classroom suggestions. The private Anki proposal specifies 12 card revisions and four additions for review.

Frameworks concept card application, 2026-11-27: The owner approved the 16 edits. After rehearsal, 12 existing cards were updated and four added. Live readback preserved existing card scheduling and review history. The scoped queue has 25 revised claims. The intersectionality example was expanded in Anki and the private post. Graph claim details show the reviewed passages beside their source citations.

Frameworks review refresh, 2026-11-27: Original-page review completed for all 25 revised claims, with 23 supported and two qualified. The graph links 38 supported claims to all 28 current Anki cards, including the narrower wording for the two qualifications and one carried-forward claim. The eight approved posts remain available.

Frameworks corrections and navigation, 2026-11-27: The two qualified cards and their posts now use the supported wording. The expanded intersectionality example labels the job-mobility explanation as interpretation. The app has a top navigation bar for Posts, Concepts, Claims and Connections.

Frameworks source expansion, 2026-11-27: Existing ingested sources supported six new concepts and 12 reviewed claims. Three approved private posts teach applications, and six copy-rehearsed Anki proposals await live batch approval. The [expansion workflow](SOURCE_STUDY_EXPANSION.md) adds source passage discovery and repeatable review staging.

Frameworks source-expansion application, 2026-11-27: All six owner-approved cards passed fresh rehearsal and live readback. The reusable handoff remaps 12 supported claims and their source locators to the live card IDs and updates three approved post revisions. The graph now shows 34 live Anki cards.

Frameworks graph overview, 2026-11-27: The overview displays all reviewed claims with concept labels and filters. Claim details use Claim, Evidence, and Reasoning and show the recorded review rationale. All 25 current claims have a rationale. Desktop keyboard and phone layout checks covered the overview and the path to the source, post and card.

Connected map and concept profiles, 2026-11-27: The Frameworks map draws 41 concept-to-claim connections and opens the existing CER view from a claim. All 16 concepts have a source-linked definition and a bilingual classroom suggestion. Nine examples are sourced and seven are labeled illustrative.

Extraction redesign, 2026-11-29: Phase 1 of the redesign proposal (corpus store, structure, sentences, search, scorer and held-out baseline) is merged, with Docling 2.154.0 adopted. The owner delegated questions O1 to O5 to the agent; the answers are recorded as D-028 to D-032, and phase 2 is approved under D-029 (local model only, scored before adoption, no approval or publication by the pipeline). Phases 3 and 4 need separate approval.

Zotero reference route, 2026-12-05 to 2026-12-06: Metadata-only references now go through the Zotero Web API with the owner's key under D-037, because Zotero's local approval did not persist (D-036). Planning, edition-aware duplicate checks, an approval gate and readback are required; seven owner-approved references were written and read back. PDF attachments stay on the local route and may still prompt. The decisions were renumbered from D-033/D-034 to avoid IDs used by open PRs. Merged as PR #10. See `docs/08_development/PAPER_IMPORT_PILOT.md`.

Zotero OCLC identifier, 2026-12-10: Under D-038, `reference_import` accepts a verified OCLC number for book and chapter records without a DOI or ISBN. Lambert (1974) was added as `3W6HNY88` and read back. A new `source_ingest.attach_pdf` attached the ERIC ED096820 full text locally as `5TAE8Q89`. *The Handbook of Bilingualism* was split into chapter items with printed-page-labelled PDFs; chapter splits now keep page labels. See `docs/08_development/PAPER_IMPORT_PILOT.md`.

Ontology and graph research, 2026-12-12: The [research report](../06_open_source/ONTOLOGY_GRAPH_RESEARCH_REPORT_2026-12-12.md) recommends keeping SQLite as the only store, with standard vocabularies as the export layer. The owner delegated its six open decisions to the agent, recorded as D-040 to D-045. A fictional-data experiment is approved as a separate task (D-041) and has not started. No dependency is adopted. Neo4j remains a candidate under REQ-09, and D-005 remains proposed.

Relation types, 2026-12-12: The owner added efficient and final cause (D-046), bringing the relation types to nine. Causal relations need a source span that states them and are attributed to their source.

Learning relations, 2026-12-12: The owner approved eight relations linking objectives, study objects, criteria and evidence (D-047), adapted from the LP2 project's design. Paideia now has seventeen relation types. None is implemented yet; the D-041 experiment will exercise them on fictional data.

Retrieval and graph design, 2026-12-13: The [design proposal](RETRIEVAL_KG_DESIGN_2026-12-13.md) measures the source stores and the 42 interference papers. Reference lists, table fragments and symbol-font IPA degrade keyword search. It proposes phases R0–R5: zones and corpus import, Docling chunks, local embeddings with fusion and reranking, span-grounded concepts and relations under D-042, and a read-only agent interface. Nothing is approved; owner decisions D1–D7 are open.

Retrieval R0–R2, 2026-12-13: Under D-061–D-063, a trial store holds 44 sources as zoned chunks and table rows, with repaired IPA, local embeddings, fusion and reranking. On 40 frozen queries, hybrid Qwen3-0.6B with bge-reranker raises held-out nDCG@10 from 0.50 to 0.71 against zoned BM25 ([report](RETRIEVAL_R0_R2_EVAL_2026-12-13.md)).

Retrieval agent interface (R5), 2026-12-13: Under D-064, `corpus.access` and a local stdio MCP server give agents read-only search, passages, quote checks and source descriptions over the retrieval store. Contract tests pass and an acceptance agent completed its tasks without SQL ([interface](RETRIEVAL_AGENT_INTERFACE.md)).

Concept candidates (R3), 2026-12-13: Under D-065, the local drafter proposed span-grounded terms over the interference store, giving 2,529 concept candidates with defining spans and 407 merge candidates, all `candidate`. Held-out precision is too low for review (0.24 real concepts with a defining span), so a verifying pass is the next step, deferred by the owner to a later session ([report](R3_CONCEPT_CANDIDATES_EVAL_2026-12-13.md)).

cmi5 courses, 2026-12-19: Under D-058 the loopback app has a cmi5 module: a local xAPI LRS in SQLite, course import, launch and the session rules. The owner's Fraction Quest game from LP2 is its first course. The game's code was copied unchanged; only its reporting layer was replaced, and the word problem now stays in view while the learner answers. Automated tests and a full play-through of all 36 stages as a learner are recorded in the handoff. The owner approved the assessment rule (D-059): first-try success per question, game points kept but not graded, records kept until deleted. See [the module guide](CMI5_LRS_MODULE.md).

Games and the feed, 2026-12-19: Under D-060 (owner-directed) the app has a Games section (`/games`) and a feed page (`/feed`). The build makes a second Fraction Quest package with one cmi5 AU per problem and way (36). Each is a game post in the feed, played inside the post, with the next post offered when it is completed. The whole game and the feed keep separate progress. Played as a learner: one post to the end (16 of 18 first try), its records, and the move to post 2. The Reading posts section links the Frameworks posts but was not tried with a private feed configured.

Printed page labels, 2026-12-19: Under D-066 (owner-directed) every PDF import carries reviewed printed page labels. `plan-folios` accepts margin-confirmed folios and flags the rest; `paper_import` and `attach_pdf` upload a labelled copy; `source_ingest ingest` refuses a source without a reviewed plan unless `--without-folios`. The twelve interference sources that were only in Zotero (the Handbook of Portuguese Linguistics, five theses, six articles) were labelled, nine of them replaced in Zotero by labelled copies, and ingested: the store has 93 sources. Handoff H-3ae20fc0.
