# Finding: F-PRIV-3dc357ce-8e72-41d4-96a9-c3e0cd2b7b6d
- Sender agent/session: Claude Code (Opus 5.5) / session claude/worktrees-codex-access-315f16, 2026-11-29 review of uncommitted work
- Recipient agent/role: Codex (author of codex/synthetic-feed-prototype) and owner
- Baseline version/commit: branch codex/synthetic-feed-prototype at 69e2651 plus uncommitted working tree as of 2026-11-29; tracked-diff SHA-256 `b128cce754d1e46bdd384fcae3356fa3fb60823c2f5fea5726e3321e07e2dc16`; untracked files not hashed
- Target document/section/requirement: paideia_trial/server.py and core.py retention handling; D-016 30-day deletion default; REQ-13
- Severity: minor
- Confidence: high
- Verification status: Verified by code reading and file timestamps; trial contents not opened
- Related finding/task IDs: H-acda00e3-7d36-4fd8-b22a-6ed2c82e331d

## Finding and rationale
D-016 requires the single-PDF trial to be deleted within 30 days unless the owner chooses retention. Deletion runs only when a trial CLI command is invoked after expiry, or when a running trial server reaches the deadline. The status notes say the trial server was stopped. So nothing deletes the trial store or its backup on or after the due date, which is around 2026-12-28 (both files are about 1.9 MB and were created 2026-11-28). The expired data can therefore persist indefinitely.

## Evidence (URLs, observed tests, or explicit unknowns)
`main()` checks `store.expired()` only when a command runs. The ignored trial data directory holds trial.sqlite and backup.sqlite dated 2026-11-28. The exact delete_after value was not read.

## Proposed change and alternatives
Record an owner decision now: delete at expiry or extend retention. Then schedule the `python -m paideia_trial.server delete` run, or delete now if D-017 means the trial is no longer needed. Alternative: have the feed server warn at startup when the trial store is past its date.

## Implementation impact and acceptance test
Operational. Acceptance: by the due date the trial files are gone, or a recorded owner decision extends retention.
