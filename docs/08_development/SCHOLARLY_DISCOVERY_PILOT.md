# Scholarly discovery pilot

Status: bounded read-only metadata pilot, 2026-11-26. It addresses REQ-03/04/09/10/13 and remains separate from the Docling source-ingestion and study-object workflows. Results are candidate reading leads, not source evidence or Zotero changes.

## Providers and credentials

The owner's ignored Paideia `.env` contains a CORE API key and Zotero Web API key. No OpenAlex or Semantic Scholar key was present at inspection. Key values were not printed, copied to the repository, or placed in result files. The CLI reads only named settings at runtime from `--env-file`. It uses OpenAlex's keyless basic access, the CORE key in an HTTPS authorization header, Crossref's public DOI lookup, and Zotero's local read-only API when configured; Zotero Web API is a fallback when no local endpoint is configured. The Google Knowledge Graph key serves entity lookup, not scholarly works. No Google Scholar API key exists in this workflow.

OpenAlex's current documentation says basic queries work without a key, while a free key increases the budget and enables deeper paging. Crossref documents unauthenticated public access. Semantic Scholar documents a public API, but an unauthenticated smoke query returned HTTP 429 and there was no configured key, so it is deferred. [OpenAlex authentication](https://help.openalex.org/api/authentication/), [Crossref access](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication), [Semantic Scholar API](https://api.semanticscholar.org/api-docs).

Research MCP already has an OpenAlex provider, a CORE provider, a Semantic Scholar provider, and Crossref metadata resolvers. Its CORE provider expects `CORE_API_KEY`; the local CORE client is version 0.1.0, depends on `requests>=2.25.0`, and carries an AGPL-3.0 license file. The Research MCP working tree contains substantial unrelated changes and no project-root license. Its OpenAlex config describes a former email-based polite pool, inconsistent with the current OpenAlex key/budget documentation. For this narrow pilot, Paideia reused the credential name and documented API behavior but did not copy or import Research MCP provider code or dependencies. A later adoption decision needs a reproducible code snapshot, license interpretation, and maintenance review.

## Pipeline

`scholarly_discovery` uses Python's standard library. Search queries should be public topic/title strings, never private passages or learner notes. The pipeline:

1. Queries OpenAlex and CORE for public work metadata.
2. Normalizes DOI and groups exact duplicate DOI records across providers; absent a DOI, groups only exact normalized title/year matches.
3. Optionally checks DOI metadata against Crossref. A Crossref 404 is a per-record `doi_not_found` result, not evidence that the work does not exist.
4. Optionally searches Zotero by title through the configured loopback API, with a Web API fallback if no local endpoint is configured. It reports only exact DOI or normalized-title matches. A zero-result title search does not establish library absence.
5. Writes an ignored JSON candidate report with provider ID, title, year, authors, DOI, landing URL, possible open-access URL, Crossref status, and Zotero match key. It does not store abstracts, full text, API keys, PDFs, or source passage content. It does not follow or download an open-access URL.

Example from a Paideia worktree:

```powershell
python -m scholarly_discovery --query "funds of identity Esteban Guitart Moll" `
  --env-file <path-to-ignored-paideia-env> `
  --output data/scholarly_candidates.json `
  --limit 4 --check-zotero --verify-crossref
```

The JSON contains candidates for review, not a ranked bibliography or proof of support. A later curation step should classify relevance, verify publisher/DOI records and accessible format rights, compare against the entire Zotero library, and only then propose Zotero import or Docling extraction. Candidate discovery must not generate claims/cards/posts directly.

## Live smoke checks and useful lead

The CORE key authenticated for a public query. OpenAlex returned works without a key. Zotero Web API `/keys/current` authenticated; its title search found a known library item. Zotero's local API also returned that item, and was faster in this pilot. Semantic Scholar returned HTTP 429 without a key. Three topic searches plus one exact-title search produced 26 candidate rows across query outputs (some works may repeat), including 14 distinct DOIs; all output files are ignored local data. No Zotero item was written.

The exact-title search surfaced Esteban-Guitart and Moll's 2014 primary article, *Funds of Identity: A new concept based on the Funds of Knowledge approach*, DOI `10.1177/1354067X13515934`. Its publisher page identifies both authors and defines the concept in the abstract. It was not returned by this pilot's exact Zotero title search. This is a strong candidate to fill the primary-source gap in the Frameworks card review, pending library-wide duplicate check, access and source review. [Publisher record](https://journals.sagepub.com/doi/10.1177/1354067X13515934).

## Validation and limits

Five focused synthetic tests passed: DOI grouping, named-key isolation and omission of full text, local Zotero preference, rejection of near-title matches, and Crossref 404 classification. A real run tested the public endpoints and ignored output path. Search relevance remains uneven: broad queries returned unrelated CORE results. The pipeline does not rank scholarly quality, resolve variant titles, verify full Zotero absence, or establish what an article argues. It has no caching, paging, retry/backoff, or bulk sync; keep use small until those are implemented and provider terms are reviewed.
