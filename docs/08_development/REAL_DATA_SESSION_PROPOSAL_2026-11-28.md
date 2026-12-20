# First real-data session — owner decision proposal

Status: bounded implementation basis approved by the owner on 2026-11-28 as D-048. The inventory remains a pre-implementation observation; the specific outcome is recorded in the implementation handoff. D-012 remains unchanged.

## Read-only availability and connector inventory

| System | Observed on this machine or in the repository | Safe current path | Unverified before use |
|---|---|---|---|
| Zotero | A local application configuration directory exists; the owner previously confirmed Zotero use. No item, library, attachment, database, or credential was opened. | Owner selects and explicitly authorizes one item and an exported copy, then Paideia reads only that copy under new scope. Research MCP has a candidate read-only Zotero adapter, but its production behavior is untested. | Active library, item/attachment mapping, API version, export rights, and available suitable PDF. |
| Obsidian / Kindle | Obsidian configuration directory exists; project decisions say Kindle imports arrive through Obsidian. No vault or note content was opened. | Later, an owner-selected note copy and minimal metadata-only format check. | Active vault, Kindle plugin format, provenance and locator quality. |
| Anki | Local data directory exists; no profile or collection was opened. The Anki feed proposal is unapproved. | Disposable synthetic profile experiment first. In the initial real-data session, do not access Anki cards or review history. | Adapter/API, version, due semantics, safe card rendering and backup/restore. D-012 keeps Anki as sole grader. |
| Research MCP | Prior code-only inventory found a candidate Zotero provider and PDF extractor; its working tree was not reproducible as a clean snapshot. No code was run in this session. | Compare a narrow read-only adapter on authorized copies after exact license/dependency and behavior review. | Current snapshot, side effects, license and production compatibility. |
| Paideia pilot | Source inspection shows `/api/import-sample` only; its PDF is generated in memory, and its local SQLite backup method was tested only with synthetic data in the prior pilot. | Add a separately approved, constrained import path for one authorized copy after policy approval. | Real-PDF extraction quality, unsafe input handling, event minimization, restore and deletion behavior. |

The machine checks found no running Zotero, Obsidian or Anki process. Configuration-directory existence does not establish what real content is available. No production connector was called and no learner data was counted or sampled.

## Proposed minimum session

1. The owner identifies **one** PDF source already in Zotero that they have the right to process, and provides an explicitly authorized copy through a local, owner-controlled selection. Record only a source label, Zotero item key if permitted, document hash, extraction version and passage locator. Keep the original Zotero item untouched. If a suitable PDF is unavailable, stop and choose a new source under a revised proposal; do not fall back to scanning private libraries.
2. Import that copy into a separate local Paideia trial store, not the current synthetic pilot database. Extract a small number of passages and use manually authored questions for the first session. Require owner review of each quotation, claim and question before display. Clearly label verbatim text, source extraction and owner annotation; any later generated explanation needs its own provenance and validation. No automatic publication or remote model call.
3. Run one short, local feed/session with Paideia-native questions. Store only event ID, object/version reference, timestamp, selected self-rating and retry identity needed to make the event durable. Do not store typed responses, raw Anki data, device identifiers or inferred mastery in this first session. Anki cards remain outside this session.
4. Review the resulting objects and events with the owner, test restore from a pre-session backup, and either keep or delete the trial store according to the approved retention choice. No sync, external sharing, Android production access or Research MCP write is included.

## Proposed privacy, consent and recovery contract for approval

- **Specific consent:** the owner selects the exact source copy and acknowledges that its extracted text and generated study objects will be stored locally. Broad consent to scan Zotero/Obsidian/Kindle is not implied. No credentials, private text or learner events enter Git, shared review packets, logs, telemetry or external providers.
- **Location and access:** use a distinct, Git-ignored local trial directory; loopback-only service. Limit access to the owner on this machine. Record the selected source's provenance without exposing a machine-local path in shared documentation.
- **Retention:** proposed default is deletion of the trial source copy, extracted text, objects, and events within 30 days unless the owner explicitly elects to retain them. Record the exact deletion date at session start. A deletion procedure must remove the trial store and its trial backups and verify absence; do not promise secure erasure of device or cloud snapshots.
- **Backup:** before import, make a restorable backup of the current synthetic pilot store if it will be used for comparison, and keep the real trial in a separate store. Before the first real event, create a local backup of the trial store in the same privacy boundary. Verify restoration into a separate temporary location without pointing the app at a live production database. Do not copy private contents into the repository.
- **Rollback:** stop the local service, remove the isolated trial store and its trial backups after the agreed retention/deletion step, and return to the untouched synthetic pilot. Zotero and other authoritative sources are unchanged, so no production-source rollback is needed. Document any failure to delete or restore.
- **External processing:** none in this session. Any cloud model, remote API, public issue/PR attachment or uploaded source requires a new explicit approval describing destination and data fields.
- **Failure behavior:** if the selected PDF is scanned, malformed, encrypted or lacks a reliably located passage, hold it for review and stop rather than fabricating quotations or silently switching sources.

## Decisions required from the owner before implementation or real-data access

1. **Data policy:** approve or amend the source-specific local processing, fields, retention/deletion period, backup location and external-processing prohibition above. This supersedes D-013 only for the stated isolated trial; the existing synthetic pilot remains synthetic.
2. **Implementation scope:** approve a bounded extension to D-014 for a constrained, local PDF-copy import, manual question entry and owner approval of extracted learning objects, isolated real-data store, minimal events, and tested restore/deletion. State whether the first session may use the current prototype UI after isolation, or requires a separate trial build.
3. **Source authorization:** identify the one exact source copy (or authorize the owner to select it locally at run time) and confirm processing rights. This is separate from general approval of a connector.

After approval, the lead should record a new confirmed decision with approver/date/consequences, update requirement traceability and project status, then implement and verify the bounded path. The first session cannot claim Zotero connector completion, Anki integration, Android support, educational effectiveness or a first user-usable release.
