# Handoff: H-58a1c3e2-r0r2-retrieval
- Agent/session: Claude Code, 2026-12-13 retrieval-kg-design
- Recipient: owner; the LP2 interference study session
- Task IDs: T-58a1c3e2-r0r2-retrieval
- Base: `claude/retrieval-kg-design-b042de` (PR #17), on `main` at `593a23e`
- Status: completed (implementation and evaluation; R3–R5 not started)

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
- Owner: review PR #18; decide whether R3–R4 (concepts and relations) start next.
- LP2 study: treat the listed gap topics as unsupported until a source is added.
