# Task: T-dd42c92e-cd2a-4dcf-94a3-cdba3e1931ed
- Agent/session: Claude Code / zotero-source-check-367817
- Lead/owner authorization: Owner request in chat on 2026-12-06 to fix the chapter titles, page ranges and DOIs of all 16 chapter records of Ijalba, Velasco & Crowley (Eds.), *Language, Culture, and Education* (Cambridge, 2019), using DOIs found online.
- Baseline commit/version: f7b5694; Zotero library version 1697 before writes
- Status: Done
- Dependencies: Local Zotero API (127.0.0.1:23119), Crossref REST API
- Allowed files/actions: PATCH title, pages and DOI on the 16 bookSection records of this book; this task and its handoff
- Excluded files/actions: Creators (except the three owner-approved fixes recorded in the handoff), attachments, the parent book record, every other Zotero record

## Objective
Replace PDF-derived chapter titles ("Chapter N" prefix, missing spaces) with the Crossref titles, and add the Crossref page ranges and chapter DOIs (10.1017/9781139976725.001–.016).

## Acceptance evidence
Every PATCH is read back to confirm the title, the page range and the DOI. See H-e06eaed2-8e91-453b-b886-4658da798233.

## Blockers / coordination
None.
