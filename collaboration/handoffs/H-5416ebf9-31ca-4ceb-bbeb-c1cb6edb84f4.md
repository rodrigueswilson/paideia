# Handoff: H-5416ebf9-31ca-4ceb-bbeb-c1cb6edb84f4
- Agent/session: Codex / 2026-11-28 Anki reviewer source inspection
- Recipient: Owner and lead editor
- Task IDs: T-a9403ed4-82f6-4d9d-b65e-3fbbd218d615
- Base and resulting revision: Paideia 69e2651 plus preceding uncommitted prototype; only this task and handoff added.
- Status: Read-only source inspection complete.

## Work completed
Inspected public `ankitects/anki` at commit `d089d4a338e0f71da7b7897dd5edf6c95b810eeb`. In `qt/aqt/reviewer.py`, `_showQuestion` obtains the card question, sends it to the web view and shows the answer button (around lines 371-402); `_showAnswer` switches to answer state, renders the card answer and shows ease buttons (around 461-484); `_answerCard` refuses grading unless in answer state, builds a scheduler answer and advances after a successful operation (around 532-562). The bottom bar's Show Answer button routes `ans` through `_linkHandler` and `_getTypedAnswer`; Space/Enter uses `onEnterKey` (around 600-625, 658-679, 807-813, 848-869). The answer button list varies between 2, 3 or 4 choices; the full set is Again, Hard, Good, Easy (around 895-945).

In `ts/reviewer/index.ts`, `_updateQA` replaces the `#qa` HTML; `_showQuestion` displays the front and `_showAnswer` displays the answer template and scrolls to its answer anchor (around lines 146-245). This is a replacement of rendered card content, while Paideia's synthetic pilot appends a separated answer panel within its card. These are observed code differences, not proposed adoption decisions.

## Files changed
This task and handoff only. No Paideia product file or Anki file changed.

## Checks actually performed and results
- Read the pinned public GitHub files and repository LICENSE. No Anki app/profile/collection was accessed.
- No code execution, integration, device or empirical learning test was performed for this inspection.
- Root LICENSE and reviewer file headers state GNU AGPL version 3 or later, with listed exceptions elsewhere in the repository. No license compatibility review for code reuse was performed.

## Unresolved issues / feedback IDs
D-012 remains in force: Anki-owned cards are graded only in Anki pending separate authority decision. Exact Anki version/tag and integration mechanism remain open. The inspected commit is a moving-branch snapshot, not a released-version claim.

## Next recommended actions
For visual behavior, continue to use a separate Paideia implementation. Before any direct Anki code reuse or integration, select an exact release, complete license and dependency review, and test with a disposable profile under an approved scope.
