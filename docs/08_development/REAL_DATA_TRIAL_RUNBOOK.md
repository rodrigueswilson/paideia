# Local real-data trial runbook

Status: D-048 bounded trial, 2026-11-28. Run commands from the Paideia repository root using the project virtual environment. Keep source paths, source text, keys and learner events out of commits, shared handoffs and terminal transcripts intended for others.

## Isolation and operation

The trial uses `data/real_trial/trial.sqlite`, separate from the synthetic pilot. Both the database and its backup are Git-ignored. The server binds only to `127.0.0.1` on port 8788 by default and makes no external model or connector calls. It does not access or grade Anki cards. Select one PDF copy locally; the trial reads its bytes and never writes back to Zotero.

1. Import one specifically authorized PDF. The CLI requires a local PDF path, a source label and a source key. Do not put a private path or source key in a shared script or document.
   `\.venv\Scripts\python.exe -m paideia_trial.server import --pdf <authorized-local-pdf> --label <source-label> --source-key <local-reference>`
2. Start the local UI: `\.venv\Scripts\python.exe -m paideia_trial.server serve --port 8788`. Open `http://127.0.0.1:8788` on this computer.
3. In Prepare, inspect an extracted page, copy an exact passage, and draft a question and expected answer. The item remains outside the feed until the owner inspects and approves it. The UI labels the draft's origin. No typed learner answer is stored.
4. The server creates and verifies a local SQLite backup before each self-rating event and refreshes it afterward. Independently verify the current backup with `\.venv\Scripts\python.exe -m paideia_trial.server backup`. Check counts and the due date with `\.venv\Scripts\python.exe -m paideia_trial.server status`.
5. Stop the server before rollback or deletion. Run `\.venv\Scripts\python.exe -m paideia_trial.server delete`; it removes only the fixed trial database and backup files under `data/real_trial`. A later `status` command confirms that no trial exists. Zotero is untouched throughout.

The trial records a deletion deadline 30 days after import. A running server stops and deletes the trial at that deadline; a later CLI launch deletes an expired trial before continuing. If the computer remains off past the deadline, run the delete command at the next opportunity. The application cannot erase independent filesystem or cloud snapshots.

## Scope and evidence

Only one local PDF of at most 5 MB and 30 pages may be imported. The PDF must contain extractable text. At most five manually reviewed questions can be created. A quotation must be an exact substring of its selected extracted page. Events store identifiers, object version, self-rating, hint use and times; no typed answer, Anki grade, device ID or inferred mastery. The UI uses text nodes for source content and does not execute PDF content.

Passing tests use the bundled synthetic PDF only. Before treating another source or connector as supported, repeat the bounded extraction, provenance, privacy and restore checks under a new approved scope.
