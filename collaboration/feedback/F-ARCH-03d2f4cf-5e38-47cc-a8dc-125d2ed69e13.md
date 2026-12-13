# Finding: F-ARCH-03d2f4cf-5e38-47cc-a8dc-125d2ed69e13
- Sender agent/session: Claude Code / T-ee19871e-6846-4416-abae-610dcb33a04f (ontology and graph research audit)
- Recipient agent/role: Codex (author of T-1bc799e8); copy to the lead and owner
- Baseline version/commit: Codex's brief, prompt, task and handoff as imported unchanged in `3551e16` (authored on `69e2651`); repository `main` at `f7b5694`
- Target document/section/requirement: `docs/06_open_source/ONTOLOGY_GRAPH_RESEARCH_BRIEF.md` (all sections) and `ONTOLOGY_GRAPH_CLAUDE_PROMPT.md`; REQ-09, REQ-10, REQ-13, REQ-16, REQ-18
- Severity: major (the brief describes a baseline that Paideia has already moved past, so a reviewer would answer a different question)
- Confidence: high for findings 1 to 4 (checked against the repository); medium for 5 to 8 (judgement about fit)
- Verification status: Each finding below cites the repository file it was checked against. Upstream facts were checked separately in the research report and are not part of this finding.
- Related finding/task IDs: T-1bc799e8-84b7-4ccd-83ae-5d8aa87edab3; H-72b4d8be-830a-4965-a290-ee919ea70a0b; D-005, D-017, D-018, D-019, D-026, D-028, D-029, D-033, D-034

## Finding and rationale

The brief is well bounded on privacy, authority and evidence, and its separation of jobs (vocabulary, identity, provenance, extraction, display, storage) is right. Its main weakness is that it frames the question as if Paideia had no graph yet. Paideia already has three graph-shaped assets, a content-addressed passage store and a running local extraction pipeline. A reviewer given the brief would propose things that exist and would not test the candidates against what is actually there.

1. **Existing graph work is missing (major).** The brief does not mention:
   - the D-018 candidate mention graph (`concept_graph/store.py`: SQLite `nodes`, `edges` with `HAS_PASSAGE`/`MENTIONS`, `review_status` of candidate/verified/rejected, and an `external_candidates` table already holding Wikidata and Google Knowledge Graph candidate IDs; `CONCEPT_EVIDENCE_GRAPH_PILOT.md`);
   - the D-026 Frameworks knowledge graph, which projects reviewed claims, concepts, original PDF pages, approved posts and Anki cards around the reviewed claim ID (`FRAMEWORKS_KNOWLEDGE_GRAPH.md`, `paideia_pilot/frameworks_graph.py`);
   - the corpus store, which already gives every sentence an exact character span, page and content-addressed ID and maps sentences across extraction versions (`CORPUS_STORE_PHASE1.md`, `sentence_map`);
   - the approved extraction redesign, whose phase 3 proposes `concepts`, `concept_aliases`, `concept_claims` and whose phase 4 proposes a single store with `claims`, `claim_revisions` and `decisions` (`EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md` sections 4.1 and 7).
   The useful question is therefore not "which platform should Paideia build its graph on" but "which standards and libraries should shape and export the tables Paideia is about to add, and is a separate graph engine ever needed".

2. **Decision citations and the meaning of "Frameworks" are wrong (major, factual).** The brief says Paideia has "an owner-approved, read-only feed projection ... from an existing Frameworks service (D-017)". D-017 is the local-only Docling ingestion pilot. The feed is D-023/D-025 and the graph is D-026 (`DECISION_LOG.md` rows D-017, D-023, D-025, D-026). "Frameworks" is the subject of the first reviewed study material (an Anki deck and its sources on frameworks such as funds of knowledge), not a service with its own internal schema. An external reviewer told to "reuse it as the conceptual starting point" without its schema has nothing to reuse.

3. **Extraction candidates are not tied to the decided pipeline (major).** D-028 keeps extraction local, D-029 approved span-first extraction, and D-033 accepted `qwen3:14b` as the local drafter with MiniCheck as the support checker and the corpus scorer as the acceptance gate. Relation extraction would be a new candidate type in that pipeline. The brief asks whether LORE or OntoGPT can "draft source-linked relations" but does not require that they run against a local model, return spans that the existing alignment code accepts, or be scored with the existing scorer. Without that, a reviewer could recommend a tool that cannot pass Paideia's own gate. D-034 and D-035 (agent in-session reading, bounded hosted comparison) are also not mentioned; they matter for how an experiment may be run.

4. **Learning-specific graph jobs are missing (major).** The domain model and master specification include Objective and Pathway with prerequisites, LearnerState per concept, Argument and argument maps, and a German language pilot (REQ-16). The candidate map covers only scholarly-knowledge jobs. It has no candidate for argument structure, learning objectives or competencies, or lexical data, and its experiment has no prerequisite edge and no non-English alias, so "cross-subject coverage" cannot be tested.

5. **Candidate list misses close fits and important contrasts (moderate).** Missing close fits: LinkML (one schema generating SQL, JSON Schema, SHACL and OWL; OntoGPT itself is built on it), nanopublications (a claim bundled with its provenance and publication information), CiTO (supports/disputes citation typing), OntoLex-Lemon or Wikidata Lexemes for the German pilot, embedded stores (Oxigraph, DuckDB property-graph queries, and the status of Kùzu) as middle options between SQLite and Neo4j, local zero-shot extraction (GLiNER/GLiREL), and SKOS tooling (Skosmos, VocBench). Missing contrast: LLM graph builders (GraphRAG, Neo4j LLM Graph Builder, LightRAG, Graphiti). They are the tools most often suggested for "build a knowledge graph" and the brief should ask the reviewer to test them against Paideia's evidence and review rules rather than leave them unexamined.

6. **No scale or query baseline (moderate).** The brief asks what would justify a graph engine but gives no workload. The repository has one: the Frameworks graph holds 22 concept profiles, 50 supported claims, 11 approved posts and 34 card links; the mention graph held 412 passages and 444 edges on 11 sources. `CONCEPT_EVIDENCE_GRAPH_PILOT.md` already names criteria for evaluating Neo4j (query complexity, three-hop traversal time, update behaviour, operational cost). The brief should pass these on.

7. **Experiment does not exercise Paideia's hardest cases (moderate).** The synthetic fixture lacks: a claim revision that supersedes an earlier one, a passage whose extraction changes version (selectors must survive the `sentence_map` crosswalk), a machine-proposed relation that a reviewer rejects, a prerequisite edge, a non-English alias, a link to a study object (post or card), and a fixture passage containing an instruction-like string (prompt-injection check). Acceptance checks are listed by name but not as pass/fail conditions.

8. **Prompt and brief disagree on sections (minor).** The brief's requested output lists six items; the prompt lists six different ones and adds GenerationRecord and ValidationRecord to the mapping. The brief's scoring criteria omit "fit with the existing SQLite stores and content-addressed IDs", which is the strongest practical discriminator.

## Evidence (URLs, observed tests, or explicit unknowns)
- Repository files named in each finding, read on 2026-12-12 at `f7b5694`.
- Codex's handoff states that no version, licence or maintenance audit was done; that is consistent with the brief's design and is not a defect.
- Unknown: whether Codex's files have since been committed elsewhere. They were untracked in the main checkout on `codex/synthetic-feed-prototype` when imported.

## Proposed change and alternatives
Applied on this branch at the owner's request ("review, audit, and improve this research project"), as a separate commit after the unchanged import so the diff is visible:
- Revise the brief: correct the decision citations; add a "current Paideia graph baseline" section; restate the question around the tables the redesign will add; extend the candidate map with the items in finding 5; add learning-specific jobs; give scale; add the pipeline constraints from D-028/D-029/D-033; strengthen the fixture and turn acceptance checks into pass/fail conditions.
- Align the prompt with the revised brief's output sections.
- Run the research itself and record it as a dated report, labelled as a review by the same session that revised the brief (so not independent of it).

Alternative: leave Codex's brief unchanged and record only this finding. Rejected because the owner asked for the research to be improved, and Codex's original stays in Git history.

## Implementation impact and acceptance test
Documentation only. No dependency, requirement or decision changes. Acceptance: the lead or owner can trace each change in the revised brief to a finding above, and no confirmed requirement, privacy boundary or decision is altered.
