# Paideia — Personal Learning System
Foundation release v0.1 | 2026-11-25 | Draft for independent review

Paideia supports lifelong self-education through source-grounded learning, durable retention, conceptual understanding and skill development. Inspired by the Greek ideal of paideia and Werner Jaeger's work, it is intended for one learner initially, across Windows and Android.

## Start here
- [Master specification](docs/PAIDEIA_MASTER_SPECIFICATION.md): public-safe conceptual review baseline.
- [Project charter](docs/00_foundation/PROJECT_CHARTER.md) and [requirements](docs/09_governance/REQUIREMENTS_REGISTRY.md): authority and scope.
- [AGENTS.md](AGENTS.md): instructions for every collaborating agent.
- [Agent collaboration](docs/09_governance/AI_COLLABORATION_PROTOCOL.md): durable feedback and handoffs.
- [Review protocol](docs/10_peer_review/REVIEW_PROTOCOL.md) and [review prompts](docs/10_peer_review/REVIEW_PROMPTS.md).
- [Roadmap](docs/08_development/DEVELOPMENT_ROADMAP.md), [MVP](docs/08_development/MVP_SPECIFICATION.md), [status](docs/08_development/PROJECT_STATUS.md).
- [Local initialization](LOCAL_START.md): private, owner/Codex only.

## Status
The frozen v0.1 master specification is an independent-review baseline. Two reviews and a provisional synthesis are recorded; the decision log includes owner approval for a bounded synthetic technical pilot. A preliminary read-only Research MCP code inventory exists. The pilot uses no production integrations and provides no empirical learning validation. Confirmed owner requirements remain distinct from proposed designs and research candidates. Do not interpret the pilot approval as authorization to modify existing collections.

## Run the synthetic technical pilot

Requires Python 3.12 or newer. In PowerShell from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m paideia_pilot.server
```

Open `http://127.0.0.1:8766`. Import the bundled synthetic PDF and approve its three fixture-authored passages. The feed then shows an excerpt, a claim attributed to the fixture, study guidance, and a question. Filter the posts, inspect their supporting excerpt, then start a timed session. The fixed feed order is explained under “Why shown.” Each pilot question has a front and a Show answer step (Space or Enter while the card is focused), followed by Paideia self-ratings without saving typed text. The server binds to loopback only, and its SQLite data is under ignored `data/`.

cmi5 courses (D-058) open at `http://127.0.0.1:8766/cmi5`. Games such as Fraction Quest are listed at `/games`, and `/feed` gives one game post at a time: one problem solved one way, played inside the post (D-060). See [the module guide](docs/08_development/CMI5_LRS_MODULE.md) for building and importing a course.

Run the focused checks with `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. The pilot does not import arbitrary PDFs, connect to Zotero/Obsidian/Kindle/Anki, grade Anki cards, or provide Android offline access. Its [PDF dependency decision](docs/06_open_source/ADOPTION_PYPDF_PILOT.md) is limited to this synthetic fixture.

## Run the existing-content feed

The separate local [feed runbook](docs/08_development/EXISTING_CONTENT_FEED.md) covers the Frameworks reader and AnkiConnect setup. With those services running, start `.\.venv\Scripts\python.exe -m paideia_feed.server --port 8789 --upstream-port 8767`. The feed reads every card in every deck of the active Anki profile as you scroll; the Anki cards view can search the full collection and filter by deck or card state. Study now follows Anki's current native queue while Browse retains every card. Card controls can request Anki-owned ratings, suspend/resume, flags and latest-action undo. Bury remains in Anki's browser. Anki remains the sole grader and collection writer of Anki-owned cards.

For external reviewers, send the separate review packet, not the full repository. It excludes local paths and agent working records. All AI outputs are proposals until reviewed; multiple agreeing models are not independent empirical evidence.

## License
The project license has not been selected. See REQ-18 and the decision log before reusing or distributing project code.
