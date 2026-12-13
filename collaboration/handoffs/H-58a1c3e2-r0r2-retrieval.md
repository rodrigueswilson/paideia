# Handoff: H-58a1c3e2-r0r2-retrieval
- Agent/session: Claude Code, 2026-12-13 retrieval-kg-design
- Recipient: owner; the LP2 interference study session
- Task IDs: T-58a1c3e2-r0r2-retrieval
- Base: `claude/retrieval-kg-design-b042de` (PR #17), on `main` at `593a23e`
- Status: R0–R2 and R5 completed; R3 first run measured, not ready for review (D-062); R4 not started

## Work completed
- New retrieval modules: `corpus/retrieval.py`, `corpus/ipa_remap.py`, `corpus/embeddings.py`, `corpus/retrieval_eval.py`, `corpus/retrieval_bench.py`. Additive CLI subcommands in `corpus/cli.py`. Existing stores and `store.connect` behaviour are unchanged.
- Built a trial store of 44 sources (42 papers and 2 books), read-only from the ingest store.
- Embedded with two local models on the GPU and ran 7 systems on 40 frozen queries. Agent judges graded the 1,240 pooled passages. Results are in `docs/08_development/RETRIEVAL_R0_R2_EVAL_2026-12-13.md`.

## Files changed
- `corpus/` (5 new modules, `cli.py`), `tests/test_corpus_retrieval.py` (new, 13 tests)
- `docs/09_governance/DECISION_LOG.md` (D-058, D-059, D-060), `docs/06_open_source/COMPONENT_REGISTRY.md` (model records)
- `docs/08_development/RETRIEVAL_R0_R2_EVAL_2026-12-13.md` (new), `PROJECT_STATUS.md` (one line)
- This task and handoff

## Checks actually performed and results
- Full test suite: 166 tests, OK (5 skipped). The new tests use synthetic data only.
- Locator sample: 50 of 50 random units resolve to a page and bounding box.
- No write to the ingest store, the existing corpus stores, Zotero, Anki or Obsidian. The shared `.venv` is unchanged. CUDA torch is in a separate, Git-ignored `.venv` in this worktree (D-060). Models were downloaded from their official repositories at pinned revisions. No source text left the machine.
- Not committed, because they hold private material: the trial store, the glyph remap, the query set, the judgments, the qrels and the run files.

## Unresolved issues
- Resolved: the per-source cap is now off by default and the rerank depth is 100. A second judging round (165 passages, same judges) measured both choices (report finding 8).
- Resolved: bge-m3 with the reranker ties Qwen3 with the reranker; Qwen3 stays the default (report finding 9).
- Relevance judgments come from one agent judge per query, with no agreement measured.
- Seven queries found no fully answering source. Five are covered by Zotero items held only as PDFs, which are not in the ingest store. Q20 was a retrieval miss on OCR text mislabelled as a heading; units now include such orphans. fazer and make/do is unsupported.
- Resolved: book units now carry their chapter, taken from running page headers (report finding 7).

## Next recommended actions
- R5 done under D-061: `corpus/access.py`, `corpus/mcp_server.py`, `tests/test_corpus_access.py`, `docs/08_development/RETRIEVAL_AGENT_INTERFACE.md`. Concept tools wait for R3–R4.
- R3 (D-062) first run: `corpus/concepts.py`, `tests/test_corpus_concepts.py`, report `docs/08_development/R3_CONCEPT_CANDIDATES_EVAL_2026-12-13.md`. 2,529 concept candidates; held-out precision 0.46 concept, 0.24 concept with defining span; abbreviation merges 5/5, embedding merges 0.31. READ 520 seeds are left out of this store by owner decision.
- **Next R3 session (owner deferred it on 2026-12-13):** add a verifying model pass per concept candidate ("is this a domain concept?", "does this quote define it?"), batched by chunk, as a separate cached stage. The 3,255 proposal calls are cached in `model_calls` and are not repeated while the proposal prompt is unchanged. Keep only abbreviation merges and embedding pairs ≥ 0.95. Re-measure on a fresh held-out sample with a new seed, and ask the owner to spot-check a slice of agent grades (D-034). Start Ollama with `OLLAMA_MODELS=G:/Paideia-ollama/models OLLAMA_HOST=127.0.0.1:11434 G:/Paideia-ollama/ollama.exe serve`.
- **R3 fix plan (diagnosis agreed with the owner, 2026-12-13; not started).** Three causes, each with a fix that reuses existing parts:
  1. *Too many non-concepts (0.46 concept precision).* The drafter lists up to 8 terms per chunk, including study conditions, test names and everyday words. Fix: a verifier call per candidate ("would a teacher or researcher put this in a glossary?"), after cheap filters: number of sources (2+ sources scored 0.64), term in a heading or abstract, and rarity in general English (a word-frequency list removes words such as "already").
  2. *Definitions looked for in the wrong place (0.24 with a defining span); the main cause.* Papers rarely define the terms they use; definitions sit in other papers or the books. Fix: split the step. First decide the concepts from multi-source evidence; then, per concept, use the R2 hybrid search over all 44 sources to find defining passages, and have the verifier confirm the best one. This keeps "no concept without a defining span" but allows the span anywhere in the corpus; record it as an owner-approved amendment to D-062 before building.
  3. *Merges mix "same" with "related" (0.31 for embedding pairs).* Keep abbreviation merges (5/5). Have the verifier classify embedding pairs as same / broader-narrower / related; broader-narrower pairs become `skos:broader` candidates (the hierarchy the design wants), not merges.
  - Recommended order: fix 2 with the verifier first. Cost: the 3,255 proposal calls are cached; verifier plus definition search is about 1–2 GPU hours.
  - Fallback if precision stays low: top-down. The owner or an agent lists the 50–100 concepts the interference study needs; code finds and checks their evidence.
  - Measure only on a fresh held-out sample (new seed), tune on a separate tuning sample, and have the owner spot-check a slice of agent grades (D-034). Promise no precision figure before that.
- Owner: review PR #18. R4 (relations) needs its own approval and should wait for a usable R3 queue.
- LP2 study: treat the listed gap topics as unsupported until a source is added.
