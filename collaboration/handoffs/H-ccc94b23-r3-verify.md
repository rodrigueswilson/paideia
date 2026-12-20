# Handoff: H-ccc94b23-r3-verify
- Agent/session: Claude Code, 2026-12-19 R3 verifying pass (worktree `knowledge-graphs-progress-b80522`)
- Recipient: owner; the next retrieval/graph session
- Task IDs: T-ccc94b23-096e-424b-b07d-76dae0672195
- Base: `main` at `9627043`, branch `claude/knowledge-graphs-progress-b80522`
- Status: R3 verifying pass built, run and measured; awaiting owner spot-check of agent grades (D-034). R4 not started.

## Work completed
- The owner approved an amendment to D-065: definitions may come from anywhere in the retrieval store, found by R2 hybrid search, confirmed by the drafter and aligned by code. It is recorded as a dated note under D-065 and quotes the owner.
- New stage `corpus/concept_verify.py`, with CLI commands `run`, `summary`, `sample` and `score`. It adds three tables to the retrieval store: `concept_verdicts`, `concept_definitions` and `concept_merge_verdicts`. Existing rows are not changed.
- Full run over the 44-source trial store: 5,418 cached `qwen3:14b` calls in about 1 h 20 min. The review queue is 548 concepts. 60 merges are labelled `same` and 138 `broader_narrower`.
- Fresh held-out sample (seed 20261219), judged by four agent judges. Concepts with a defining span: 0.54 (first run 0.24). Where the verifier said `defines`: 0.69. `same` merge agreement: 0.88. Full figures are in `docs/08_development/R3_VERIFY_EVAL_2026-12-19.md`.

## Files changed
- `corpus/concept_verify.py` (new), `tests/test_corpus_concept_verify.py` (new, 13 tests)
- `docs/09_governance/DECISION_LOG.md` (amendment note under D-065)
- `docs/08_development/R3_VERIFY_EVAL_2026-12-19.md` (new), `PROJECT_STATUS.md` (one line)
- This task and handoff

## Checks actually performed and results
- Full test suite: 278 tests, OK (7 skipped); after the v2/v3 checks, 282 tests, OK (7 skipped). The new tests use a scripted model and synthetic stores only.
- All 548 kept definitions were re-checked against their unit text after the run, and none was misaligned. `decisions` is empty. All 2,529 concepts and 407 merges are still `candidate`.
- Backup before the run: `interference.pre-r3verify-20261219.sqlite`, beside the store.
- No write to the ingest store, Zotero, Anki or Obsidian. No new dependency. No source text in committed files.
- Not committed, because they hold private source text: the evaluation packets, judgments, sample and score. They are in this worktree's Git-ignored `data/retrieval/concepts/verify_20261219/`.

## Unresolved issues
- **Move the evaluation files before this worktree is removed.** Copy `data/retrieval/concepts/verify_20261219/` from the worktree to `G:/Paideia/data/retrieval/concepts/verify_20261219/` in the main checkout. A hook blocked writing there from this session.
- **The owner spot-check of agent grades (D-034) has not been done.** Each item had one judge, and no agreement was measured.
- Coverage: only about 0.35 of real concepts reach the queue. This was measured on the first run's blind-graded sample: 16 of 46.
- The twelve sources ingested on 2026-12-19 are not in the retrieval store.
- This session started the Ollama server on loopback. Stop it when it is no longer needed.

## Later work, 2026-12-19 (same session)
- **v2/v3 verifier checks:** stem match, any-shown-unit and opening alignment, a `longer_term` rule, the table-row cap, failure reasons and hyphenated line breaks. Stage version is now 3, and the store holds the v3 rows.
- **Snapshots:** `interference.v2-20261219.sqlite` holds the v2 rows. The v1 rows can be rebuilt from commit `2b61e80` with the cache, and the v1 queue ids are in `data/retrieval/concepts/verify_20261219/v1_queue_ids.json`.
- **Agent pilot (D-067):** three sources, blind Sonnet judges. Agents reached 0.88 precision against 0.78 for local, and found 62 against 29 good concepts. See `docs/08_development/R3_AGENT_PILOT_2026-12-19.md`. The pilot files are under the worktree's `data/retrieval/concepts/verify_20261219/agent_pilot/`: exports, agent outputs, checked outputs, packets, key, judgments and score.
- **NotebookLM recall list:** `data/retrieval/concepts/verify_20261219/notebooklm/recall_set.json`, names only.
- **Follow-up:** `checks.locate` normalizes line-break hyphens in the quote but not in the text, which may affect the claim pipeline too. It was not changed here.
- **Graph view (owner request, after the pilot):** `corpus/concept_graph.py` builds a self-contained HTML page with no external scripts. It shows the v3 queue plus the agent-pilot concepts:
  - **Nodes:** each concept, with its verbatim definition, printed page label and full APA citation from the local Zotero API (read-only GET); and each source.
  - **Edges:** "defined in" (concept to source); the verifier's same and broader/narrower labels; and code-made "narrower by label" links ("semantic transfer" to "transfer").
  - **Status:** everything is shown as `candidate`.
  - **Output:** `data/retrieval/concepts/concept_graph.html` in the worktree. It holds source quotes, so keep it Git-ignored and unpublished.
  - **Zotero quirk:** the citation for `UCL3GI6D` reads "(0 ed.)" because its Edition field is "0". Zotero was not changed.

## Next recommended actions
- Owner spot-check: about 20 concept grades and 10 merge grades from the judgments folder.
- **Owner decision, 2026-12-19:** "We will leave the insufficient concepts as they are. If we need to define them later, we will look for new sources and definitions." The 1,063 domain concepts with no kept definition stay `candidate` with their verdicts, outside the review queue. Nothing is deleted. Coverage is not pursued in bulk: a definition is sought, from a new source if needed, only when a concept is needed. Do not schedule a 93-source rebuild to raise R3 coverage.
- Decide how to treat `partial` definitions, as definitions or as "described in" evidence, before the review UI.
- R4 relation candidates need their own approval (D-029).

## D-067 extension: ten more sources (2026-12-19)
- Agent extraction ran on ten more sources, and 139 of 144 entries passed the code check.
- Results, blind-judged: agents 0.84 with a defining span (local 0.63); agent `defines` 0.88 fully defined; pooled recall 117 of 140 against the local pipeline's 47.
- Cost: 874k extraction tokens plus 498k judging, 1.37M in total. The ledger is `data/retrieval/concepts/verify_20261219/agent_costs.json`.
- Outputs are in `data/retrieval/concepts/verify_20261219/agent_batch2/`, Git-ignored. They are not imported into the store.
- Next: the owner's D-034 spot-check (`agent_pilot/SPOT_CHECK_AGENT.md`), then an owner decision on going wider or importing.

## Second D-067 extension: all remaining sources (2026-12-19)
- 44 agents covered 29 articles and the two books, each book in 7 parts. 718 of 746 entries passed the code check.
- In total there are 929 kept agent entries across all 44 sources, or 793 distinct labels.
- A blind sample of 128 scored 0.88 with a defining span (0.83–0.94); agent `defines` scored 0.86 fully defined.
- Cost: 4.03M extraction plus 0.28M judging. All D-067 agent work came to 6.43M tokens. The ledger is `agent_costs.json`.
- Outputs are in `data/retrieval/concepts/verify_20261219/agent_batch3/`, Git-ignored and not imported.
- Next: the owner's D-034 spot-check; a decision on replacing the local drafter; then an import step that merges duplicates across book parts and sources into `candidate` rows. (Done below.)

## Import of agent entries (2026-12-19)
- The owner asked to import them, recorded under D-067. The new stage `corpus/concept_agent.py` (CLI `python -m corpus.concept_agent --db STORE FOLDER...`) rechecks each entry and groups by normalized label. It attaches a group to an existing concept or creates an origin-`agent` concept, and proposes alias merges as `candidate`.
- Result: 929 of 929 kept, 362 attached and 431 new, 929 definitions, 117 alias merge candidates. `decisions` is empty, and the integrity check is ok. The backup is `interference.pre-agent-import-20261219.sqlite`.
- Schema: `concepts.origin` and `concept_definitions.origin` CHECKs now allow `agent`. `widen_check` rebuilds a table in place, keeping its rows and indexes, and ran on the live store.
- The local pipeline is scoped to its own rows: its verify rerun, queue and hashes ignore `agent` rows, and `build_concepts` keeps agent aliases.
- Graph: `concept_graph.py` reads agent definitions from the store. The page was rebuilt: 1,168 concepts, 44 sources.
- Tests: `tests/test_corpus_concept_agent.py` (new, 7 tests) and one fixture updated in `test_corpus_concept_verify.py`. Full suite: 291, OK (7 skipped).
- Note: the next local verify run will also label the 117 alias merges with the local model, because they are `candidate` merges.
- Views (owner request): the graph page has a reference selector and an author selector, using Zotero authors when built with `--zotero`. A view shows the concepts the chosen reference(s) define, plus the other references that define the same concepts. Source nodes are labelled by author and year.
- **Move before the worktree goes:** copy the whole `data/retrieval/concepts/verify_20261219/` folder, including `agent_batch2`, `agent_batch3` and `agent_costs.json`, to the main checkout's Git-ignored `data/`.
