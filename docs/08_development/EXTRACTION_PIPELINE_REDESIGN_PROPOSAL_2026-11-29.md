# Extraction pipeline redesign — owner decision proposal

Status: **Proposed**, 2026-11-29. Owner decisions recorded 2026-11-29: O1 to O5 in D-028 to D-032, and phase 2 approved in D-029. Phases 3 and 4 still need their own approval. The text below is the proposal as written. Task: T-4f8c199d-e112-4849-8455-3e2d8d4a837c.

Scope: the path from a source PDF to reviewed claims, concepts and study posts. Today this is `source_ingest`, `book_chapters`, `concept_graph` and `anki_evidence` on branch `codex/anki-evidence-plan`. The feed, the reader and Anki review are out of scope, except where they consume the pipeline's output.

## 1. Summary

The current pipeline is built to make each claim provably traceable to its source. It succeeds at that. It extracts very little, however: one book of 402 PDF pages produced 11 claims, and a 12-chapter book produced 25. Each claim needs many manual steps across about eight separate stores. This proposal keeps the provenance guarantees and replaces the extraction architecture:

1. One corpus store that keeps document structure, sentences, references and citation links, with built-in search.
2. Pipeline stages with recorded inputs and caching, replacing hand-edited ledgers, manifests and approval digests.
3. Span-first claim extraction: each claim is tied to exact source sentences, and code checks the tie.
4. Independent checking by a different model and by deterministic rules, instead of the drafting model checking itself.
5. Attribution resolved through citation-to-reference links instead of guessed by the model.
6. Concepts proposed from the text and merged with review, instead of a hard-coded list.
7. A reference set and scorer, so every method change is measured before adoption.
8. One review screen with batch decisions, replacing chained command-line steps.

## 2. Evidence from the current code

All observations come from reading the code and project docs on `codex/anki-evidence-plan` (e2f2551 plus its uncommitted files) on 2026-11-29. No code was run and no private data was opened. The figures are those recorded in the project's own docs and have not been re-measured.

| # | Problem | Where | Consequence |
|---|---|---|---|
| P1 | Drafting uses Qwen3-1.7B with greedy decoding | `book_chapters/claim_candidates.py`, `passage_review.py` | Recorded results: 0 of 25 drafts fully preserved the target claim and qualifiers; correct attribution fell from 6 to 3 on shared targets; the qualifier-first variant drafted in 13 of 25 cases. |
| P2 | Extraction runs per page, or produces one claim per topic group; the passage-review method drafts freely, then looks for support afterwards | `claim_candidates.run`, `passage_review.run_group` | Paragraphs are cut at page breaks. Low yield (11 claims from 402 pages). Support is fitted to the claim, not the claim to the text. |
| P3 | Document structure is discarded at ingest | `source_ingest/pipeline.py extracted_rows`; `claim_candidates.sections_from_rows` | No heading hierarchy, parent links or reading-order column; order depends on SQLite rowid. Multi-page elements keep only their first page (`prov[0]`). Text before the first heading is dropped, and duplicate heading titles cause errors. |
| P4 | Citations found by regex and never linked to the reference list | `sentence_evidence.citation_strings`, `passage_review.citation_menu` | Attribution is a model guess among nearby citation strings. Reported references cannot be resolved to bibliographic records. |
| P5 | Concepts are a hard-coded list of about ten aliases | `concept_graph/store.py` | No concept discovery, alias merging or cross-source linking. Everything else is curated by hand in topic files. |
| P6 | Search is a full scan with substring matching | `anki_evidence/expansion.discover` | No ranking or similarity search; gets slower as the corpus grows. |
| P7 | Seven or more extraction variants, duplicated model loading, results only in prose handoffs | `claim_candidates` (4 prompts), `passage_review` (3 modes), `qualified_passages`, `qualifier_extraction` | Methods can't be compared reliably, and regressions go unnoticed. |
| P8 | State is spread over source, review, editorial, registry and graph-review databases, plus topic files, bibliography, manifests, ledgers, folio plans, intakes, packets, selections, digests and run directories | `paideia_pilot/private_feed.open_private_feed` and the workflow docs | Recorded failures: a hand-edited ledger with a shortened extraction ID; a reader returning 503 because bibliography entries were missing. |
| P9 | The qualifier and attribution screens reuse the drafting model | `passage_review.evaluate_draft` | The check is not independent of the model that made the error. |
| P10 | Review is a chain of command-line steps, one claim at a time | `SOURCE_CLAIM_WORKFLOW.md`, `STUDY_POST_WORKFLOW.md` | High cost per claim. That cost, not the source material, is what limits throughput. |

**What works and must be kept:** content hashes for sources and extractions; the page, whole-book page and printed-folio mapping (`page_map`, `folio_plan`); revision hashes and history for claims and posts; local-only processing; refusal to overwrite anything silently; the distinction between a chapter's own claims and the references it reports; editorial approval before publication; Anki as the sole grader and collection writer.

## 3. Goals and non-goals

Goals:
- At least 5× more reviewed claims per chapter, with no loss in source support or qualifier preservation as measured on the reference set (section 6).
- Every claim tied to exact sentence locations, with deterministic re-verification.
- Attribution resolved to a reference-list entry, or explicitly marked as the chapter's own statement.
- Concepts proposed, deduplicated and linked across sources.
- One store and one review screen; no hand-edited ledgers.
- Each method change scored before it is adopted.

Non-goals:
- Replacing Zotero as the source of record, or Anki as the scheduler.
- Automatic publication: every claim, concept and post still needs an approval decision.
- Cloud processing, unless the owner approves it separately (decision O1).
- Android, sync or the feed interface.

## 4. Target architecture

### 4.1 Corpus store (one SQLite file)

Keep SQLite, which is local and has no server. The proposed tables are below; all IDs stay content-addressed as they are today.

| Table | Content | Replaces |
|---|---|---|
| `documents`, `extractions` | As today: hash, engine, settings, version | same |
| `pages` | Physical page, whole-book page, printed folio and its provenance | the `page_map` tables (logic kept) |
| `nodes` | Docling element with `parent_id`, `ordinal` (reading order), `heading_path`, `label`, `page_first`, `page_last`, boxes, and a furniture flag for headers and footers | flat `elements` |
| `sentences` | Sentence text, `node_id`, character offsets, page or pages, and whether it crosses a page break | ad-hoc splitting in `sentence_evidence` |
| `references` | Parsed reference-list entries (authors, year, title, container) linked to the reference-section node | none |
| `citations` | In-text callout → `sentence_id` plus character span → `reference_id`, with a confidence score | regex citation strings |
| `candidates` | Proposed claims: text, kind, supporting sentence IDs and spans, attribution citation IDs, method run ID, checker scores | JSON run files, packets |
| `claims`, `claim_revisions` | Admitted claims with status and full history | `source_claims` registry, review DB |
| `concepts`, `concept_aliases`, `concept_claims` | Concept registry with definitions tied to sentences | hard-coded aliases, topic files |
| `decisions` | Every approval or rejection: subject, revision hash, reviewer, rationale, time | approval digests, ledgers, editorial DB decisions |
| `posts`, `post_revisions` | As today, but referencing claim and concept revisions in the same store | separate editorial DB |
| `runs` | Stage, input hashes, method hash, model ID, parameters, timings | run.json, protocol hashes |
| FTS5 and sqlite-vec indexes | Keyword (BM25) and similarity search over sentences, nodes and claims | full-scan substring search |

Private data stays in the Git-ignored `data/` directory. Reviewed bibliographic metadata comes from Zotero; the reader's bibliography becomes a view, not a separate file to keep in sync.

### 4.2 Pipeline stages

Each stage is a function: inputs → rows. It records its `runs` entry and is skipped when its input and method hashes are unchanged. Candidate runner: [Apache Hamilton](https://hamilton.apache.org/concepts/caching/), which provides caching and lineage; a small in-house runner is the fallback if it adds too much weight.

```
ingest ─► structure ─► sentences ─► references+citations ─► candidates ─► checks ─► concepts ─► review queue
  (Docling)   (nodes)    (offsets)     (link callouts)       (span-first)  (independent) (merge)    (one screen)
```

### 4.3 Span-first claim extraction (fixes P1, P2)

- **Unit:** one paragraph (node) at a time, given with its heading path and the paragraphs on either side. Sentences are numbered, and page breaks don't split them.
- **Method:** three steps, following [Claimify](https://arxiv.org/abs/2502.10855) (ACL 2025):
  1. Select the sentences that contain checkable propositions.
  2. Resolve ambiguity using the surrounding context; skip what can't be resolved.
  3. Break the result into standalone claims.

  Each claim returns the IDs of its supporting sentences and its exact source spans. Many claims per paragraph are expected.
- **Grounding:** code aligns each returned span with the stored sentence text and rejects claims it can't align, following [LangExtract](https://github.com/google/langextract)'s character-interval approach. No claim enters the queue without an aligned span.
- **Output format:** JSON that matches a schema, enforced during generation ([Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs), or llama.cpp grammars). This removes the malformed-output retry logic.
- **Model:** set per run and recorded in `runs`. The choice is decision O1.

### 4.4 Independent checks (fixes P9)

- **Support check:** a separate fact-checking model judges whether the claim follows from its spans, for example [MiniCheck](https://github.com/Liyan06/MiniCheck) (Flan-T5 770M, EMNLP 2024). It is a different model family from the drafter.
- **Qualifier rule:** hedges ("some", "may", "often"), quantities, ages, populations, comparisons and negation present in the spans must also appear in the claim, or the claim is flagged. This is deterministic and directly targets the failure measured in P1.
- **Attribution rule:** a claim attributed to a reported study must cite a callout inside its own spans that resolves to a reference. A neighbouring sentence's callout is not enough, which matches the current editorial rule.
- The check scores are stored and used to sort the review queue. They never approve anything on their own.

### 4.5 References and citation linking (fixes P4)

- Parse each chapter's or article's reference list into `references`. Candidates are [GROBID](https://github.com/kermitt2/grobid), whose docs report 0.76–0.91 F1 for resolving citation callouts on scholarly articles, and [AnyStyle](https://github.com/inukshuk/anystyle) for reference strings. Neither is designed for textbooks; both need testing on owner-selected books before adoption.
- Link author–year callouts to entries by surname and year, with a, b, c suffixes, et al. and possessive forms (the existing regexes are reused here). Unresolved callouts stay visible in review.

### 4.6 Concepts (fixes P5)

- Extraction proposes candidate terms with defining sentences (a definition sub-task with its own schema).
- Similarity search (sqlite-vec embeddings) plus string normalization groups variants and aliases, following [KGGen](https://github.com/stair-lab/kg-gen)'s entity resolution.
- A reviewer approves merges into `concepts`. Existing approved concept profiles are imported as seed records.

### 4.7 Search (fixes P6)

FTS5 for keyword search and sqlite-vec for similarity, merged by reciprocal rank fusion. This is an established single-file local design ([Simon Willison](https://simonwillison.net/2024/Oct/4/hybrid-full-text-search-and-vector-search-with-sqlite/), [scrydb](https://arxiv.org/pdf/2608.24060)). The embedding model runs locally.

### 4.8 Review screen (fixes P10)

- One local page in the existing loopback app: the original page image with the supporting spans highlighted, the claim, its checks and its attribution, plus Accept, Edit, Reject and Merge.
- Batch actions, sorted by check confidence and grouped by paragraph.
- Each decision is written to `decisions` against the exact revision hash. This replaces the digest-then-approve command sequence while keeping the binding to an exact revision.
- [Argilla](https://github.com/argilla-io/argilla), self-hosted, is the alternative if adopting a tool is preferred to building one.

### 4.9 Posts

Posts are assembled from approved claims and concepts in the same store, grouped by concept. Editorial approval stays exactly as it is today. Projection to the feed, reader and graph reads views of this store, so the reader can no longer drift out of sync with the bibliography.

## 5. Candidate components and verification status

None of these is approved. Each needs the REUSE_POLICY check (exact version, license, dependencies, security, maintenance) before adoption. The status column records what this proposal verified, which for every row is only what public pages describe.

| Component | Role | Status in this proposal |
|---|---|---|
| Docling (already pinned 2.82.0) | Layout and hierarchy; its [chunker](https://docling-project.github.io/docling/concepts/chunking/) keeps heading context | In use; storing its hierarchy needs no new dependency |
| SQLite FTS5 | Keyword search | Built into SQLite; check the build on the target Python |
| sqlite-vec | Similarity search | Not verified: license, version, Windows build |
| Local embedding model | Vectors for search and concept merging | Not selected |
| Drafting model via Ollama or llama.cpp | Span-first extraction with enforced JSON | Not selected; depends on O1 and hardware |
| MiniCheck | Independent support check | Not verified: license and current model availability |
| GROBID / AnyStyle | Reference parsing | Not verified; sources disagree on AnyStyle's license; both need textbook trials |
| Apache Hamilton | Stage caching and lineage | Not verified; incubating project |
| LangExtract | Reference design for span alignment | Pattern reuse; library adoption optional |
| DSPy | Optional prompt optimization against the scorer | Optional; not verified |
| Argilla | Optional review tool | Optional; license reported as Apache-2.0, not verified |

## 6. Evaluation harness (fixes P7; prerequisite for every other phase)

- **Reference set:** start from the 25 frozen editorial targets and the 10-target held-back set. Add full-paragraph annotations (every checkable claim in a sample of paragraphs) so coverage can be measured, not only precision. Keep separate tuning and held-out splits. Store it privately; record only its hash in shared docs.
- **Metrics:**
  - support: each claim follows from its spans;
  - coverage: share of reference claims found;
  - qualifier preservation (strict);
  - attribution accuracy;
  - span alignment rate;
  - reviewer minutes per accepted claim.
- **Rule:** a method change is adopted only if it improves the target metric on the held-out split without a statistically meaningful drop in support or qualifier preservation. Results go in `runs` and in a dated report, not only in handoffs.

## 7. Phased plan

Each phase is a separate scope request with its own acceptance test. Each can stop on its own without leaving the system broken.

| Phase | Work | Acceptance test |
|---|---|---|
| 0. Prerequisites | Reconcile decision IDs across branches (section 9); owner decisions O1–O5; freeze the reference set | Decision log has unique IDs; reference set hashed |
| 1. Structure and baseline | Add `nodes`, `sentences`, `pages` to the corpus store from existing completed extractions without re-running Docling where possible; FTS5; the scorer; measure the current method as the baseline | Every existing claim's locator resolves to sentences; the baseline score is reproduced from stored runs; search returns ranked results |
| 2. Span-first extraction and checks | Candidates stage, support and qualifier checks, alignment | On held-out data: coverage at least 5× baseline, support ≥ baseline, qualifier preservation > baseline |
| 3. Citations and concepts | References, citation links, attribution rule, concept proposals and merging | Attribution accuracy > baseline; every existing approved concept maps to a registry entry |
| 4. Single store and review screen | Move claims, decisions and posts into the store; review screen; feed, reader and graph read views; retire ledgers and digests | The existing approved posts reproduce exactly (same revision hashes or a documented one-time migration); no hand-edited files are needed to publish |

Migration: existing claim and post revisions keep their hashes and history. They are imported with a `migrated_from` link and not rewritten. Old stores stay read-only until phase 4 passes, then are archived according to the retention decision.

## 8. Risks

- **Model capacity:** if O1 limits the model to its current size, phase 2 targets may not be reachable. The harness will show this early, at phase 2's first run.
- **Textbook references:** reference parsers are trained mainly on journal articles, so citation linking may need custom rules for books.
- **Concurrent work:** Codex is actively changing these modules, and its uncommitted work would conflict. Phase 1 needs a coordination point and an agreed freeze.
- **Migration errors:** mitigated by import-only migration and exact hash comparison.
- **Dependency footprint:** each new component adds maintenance. The proposal prefers built-in SQLite features and keeps optional tools optional.
- **Review shortcuts:** sorting by checker score could bias reviewers. Periodically sample low-priority items, and record reviewer agreement.

## 9. Decisions required from the owner

- **O1 — Model and processing location.** (a) A larger local drafting model, chosen against available GPU memory; (b) owner-consented external processing for named sources, which requires a new data-policy decision; or (c) keep the current model and accept limited gains.
- **O2 — Scope.** Approve phases 0–1 as bounded implementation, with later phases approved one at a time on their acceptance results.
- **O3 — Dependencies.** Authorize license and security review of the section 5 components, and choose between building the review screen and adopting a tool.
- **O4 — Migration.** Import existing claims and posts (recommended), or rebuild from sources.
- **O5 — Agent roles.** Designate the lead for this work, and decide how Codex's in-progress pipeline changes are frozen or merged first.

**Governance prerequisite:** decision IDs D-016 to D-024 mean different things on `codex/anki-evidence-plan` (for example D-024 there delegates editorial authority for private posts) and on `codex/synthetic-feed-prototype` (where D-024 is the Anki Study now queue). The lead should renumber before either branch merges. Until then, this proposal cites decisions by branch.

## 10. Unchanged by this proposal

Owner authority over confirmed requirements and privacy boundaries; local-only processing unless O1(b) is approved; Zotero as the source of record; D-012 Anki authority; the requirement that every published claim and post has a recorded approval for its exact revision; and REQ-13 provenance. Requirements affected: REQ-04, REQ-09, REQ-13 and REQ-14, as implementation evidence only. No requirement changes status.

## Sources

[Claimify, ACL 2025](https://arxiv.org/abs/2502.10855) · [LangExtract](https://github.com/google/langextract) · [MiniCheck](https://github.com/Liyan06/MiniCheck) · [GROBID](https://github.com/kermitt2/grobid) · [AnyStyle](https://github.com/inukshuk/anystyle) · [KGGen](https://github.com/stair-lab/kg-gen) · [Docling chunking](https://docling-project.github.io/docling/concepts/chunking/) · [SQLite hybrid search](https://simonwillison.net/2024/Oct/4/hybrid-full-text-search-and-vector-search-with-sqlite/) · [scrydb](https://arxiv.org/pdf/2608.24060) · [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) · [Apache Hamilton caching](https://hamilton.apache.org/concepts/caching/) · [DSPy metrics](https://dspy.ai/learn/evaluation/metrics) · [Argilla](https://github.com/argilla-io/argilla) · [PaperQA2](https://github.com/Future-House/paper-qa) (reference design for evidence retrieval over scientific PDFs)
