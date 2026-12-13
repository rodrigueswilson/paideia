# Handoff H-9eb944ba-0fbc-49d4-9baa-1363faed1c3c

- Agent/session: Codex / reusable Anki edit workflow
- Task: T-61341f49-c2e3-4a85-bc61-843a0d2324ae
- Baseline: 11ae426

Added a CLI for inspection, rehearsal, exact batch approval, and verified application through the installed Anki backend. The workflow saves the local backup and rehearsal, compares collection state before writing, and verifies card scheduling, existing note metadata and the full review log. The review store receives a transaction containing only the explicitly revised claims. Opening the queue with a batch receipt limits the view to that batch.

The standard environment passed 23 tests and skipped the four Anki backend tests. All four passed separately on disposable Anki 25.9.4 collections. They covered approval changes, intervening schedule changes, existing card and review preservation, split card creation, rollback on failed in-backend readback, and a queue retry without a second edit. Live Anki data was outside the test scope.

The workflow guide describes the current single-card Front/Back scope and recovery after a saved application receipt. A run interrupted before that receipt needs inspection of the collection and backup. The local approval record assumes trusted local run files.
