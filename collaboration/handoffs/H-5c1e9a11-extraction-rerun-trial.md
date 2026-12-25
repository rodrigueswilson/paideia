# Handoff: H-5c1e9a11-extraction-rerun-trial
- Agent/session: Claude Code, 2026-12-25 (worktree `admiring-morse-0f0e7b`)
- Recipient: owner
- Task IDs: T-5c1e9a11-extraction-rerun-trial
- Status: **done**. The trial imported nothing. Afterwards, at the owner's request, one concept with two quotes was added to the real store (see "Follow-up"). Zotero was not changed.

## Method
- Read again: `L7KZL5K8` (65 units, references left out) and the 29 units in 14 other sources whose text is not found in one piece in the store from before D-071.
- Two agent readers with the D-067 brief, unchanged for the article; for the loose passages it asked for one entry per source and no list of undefined terms. They were not told what was repaired or what is already stored.
- Each entry went through `concept_agent.recheck`, then was compared with the stored labels, aliases and quotes, and with the text before D-071 and D-072.

## Results
- 42 entries; 41 passed the code check ("Latinate constraint" failed: the term is not in its quote).
- 33 of the 41 quotes are already stored, in full or in part. The other 8:

| Source | Label | Strength | State in the store |
|---|---|---|---|
| L7KZL5K8 | Subset Principle | defines | accepted, but as a different principle (see below) |
| L7KZL5K8 | double-object construction | defines | accepted; has a defining quote from this source |
| L7KZL5K8 | prepositional ditransitive | partial | no definition |
| L7KZL5K8 | maze-task | partial | no definition |
| L7KZL5K8 | acceptability judgment task | partial | not in the store |
| GT9VF9C6 | closed-class element | partial | accepted as "closed-class words", defined from this source |
| GT9VF9C6 | preposition | partial | no definition |
| UCL3GI6D | crosslinguistic performance congruity | defines | accepted; has three defining quotes from this source |

- **Effect of the repairs: no missed definition found.** Five of the 8 quotes read the same before the repairs. The other three (the first three rows) were there with letters missing. In the rejoined passages, the only two entries that needed the repair are "false cognate" (7W2J4IUL) and "accentedness" (CEJQAHGY), and both are already stored as owner quotes.

- **Two principles share the name "Subset Principle".** The accepted concept is the Distributed Morphology principle (D66NXERV). `L7KZL5K8` means the learnability principle of L2 acquisition, and the D-074 review rejected its shorter quote for that reason. The learnability principle has no concept of its own; that gap comes from grouping by label, not from the text repairs. `compare.py` matches labels only, so it did not show this.

## Limits
- One reader per packet, so this does not measure what both rounds missed. The local model pipeline was not rerun. Nobody judged the new entries.

## Evidence
- Git-ignored: `data/retrieval/concepts/rerun_trial_20261225/` (packets, brief, outputs, `compare.py`, `comparison.json`). The store copy was deleted afterwards; `compare.py` needs a new copy as `trial.sqlite` to run again.
- Reader cost: about 163k tokens.

## Follow-up: a separate Subset Principle (2026-12-25)
- The owner chose a separate concept for the learnability principle. `corpus.owner_quotes` gained `--new-concept` (D-070 amendment; branch `claude/owner-concepts`).
- Added "Subset Principle (L2 acquisition)" with both `L7KZL5K8` quotes: p. 334 (`defines`) and p. 332 (`partial`). The owner accepted the concept and both quotes on 2026-12-25; the decision was given in chat and recorded by the agent as reviewer `owner`.
- Rehearsed on a copy first. On the real store, the only changes are 1 concept, 2 definitions, 3 aliases and 2 run records; integrity and foreign keys are ok.
- Backup: `data/retrieval/interference.pre-owner-concept-20261225.sqlite`. The graph page was rebuilt (1,114 concepts).
- Full suite, run as four parallel parts: 402 tests, OK (41 skipped).

## Next recommended actions
1. No rerun on the real store.
2. On request, plan and sync the Zotero highlights for the two new quotes.
