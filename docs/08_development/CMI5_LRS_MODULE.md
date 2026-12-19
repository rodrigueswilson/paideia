# cmi5 courses and the local LRS

Decision D-058 (confirmed) adds cmi5 courses to Paideia's loopback app. D-059 (confirmed) sets how they are assessed.
Fraction Quest is the first course. D-060 (confirmed) adds a Games section and game posts in the feed.

## Use it

From the repository root, in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r fraction_quest\requirements.txt
.\.venv\Scripts\python.exe -m fraction_quest.build_cmi5 --out data\cmi5\fraction_quest.zip --install
.\.venv\Scripts\python.exe -m paideia_pilot.server
```

Open `http://127.0.0.1:8766/games` and press **Start** (later, **Continue**) to play the whole game. Or open
`http://127.0.0.1:8766/feed` to get one problem, solved one way, at a time as a post, and play it inside the post.
`/cmi5` lists every course. The game opens in the same tab, and
**Back to Paideia** returns to the course list. The list shows whether the course is finished, how many learning
records it has, and the latest stage result.

Other commands:

- `python -m paideia_pilot.cmi5 import <package.zip> [--kind course|game|feed]`: import any cmi5 package whose AUs
  are inside the zip. A `game` is listed under Games. Each AU of a `feed` course becomes a post in the feed.
- `python -m paideia_pilot.cmi5 list`: the courses and the learner's status.
- `python -m paideia_pilot.cmi5 delete-records --course <key>`: delete every record of a course: statements,
  state, sessions and registrations. The course itself stays. This is the deletion route D-059 sets.

## How it works

- **Store.** `paideia_pilot/xapi_lrs.py` keeps xAPI 1.0.3 statements and documents in `data/learning_records.sqlite`
  (ignored by Git). A statement id that arrives again with the same content is accepted once. The same id with
  different content is refused with 409.
- **Launch.** `paideia_pilot/cmi5.py`:
  - makes or resumes the learner's registration and opens a session;
  - marks an earlier session that was never terminated as "abandoned";
  - writes "launched" and the read-only `LMS.LaunchData` state;
  - sends the browser to the AU with `endpoint`, `fetch`, `actor`, `registration` and `activityId`.

  The fetch URL gives its auth token once. A reloaded AU therefore cannot save, and its page says to reopen the
  course from Paideia.
- **Rules.** The AU's token writes only its own registration, session, actor and AU state. The first statement must
  be "initialized", and nothing may follow "terminated". "completed" is accepted once, with the moveOn category and
  `result.completion` true. "passed" and "failed" must agree with a mastery score when the course sets one. When
  every AU's moveOn is met, Paideia records "satisfied" for the course.
- **Content.** Course files are served from `data/cmi5/courses/<key>/`, confined to that folder. The security policy
  allows the page's own inline script and style and connections to this server only.
- **Learner.** One local agent, `account {homePage: http://127.0.0.1/paideia, name: learner}`. The records hold no
  name or email address.

## Fraction Quest

`fraction_quest/build_cmi5.py` renders LP2's page with LP2's own code. The code was copied unchanged: see
`fraction_quest/PROVENANCE.md`. The build changes two things:

- **Reporting.** The SCORM 2004 runtime is replaced by `cmi5_runtime.js`. At start the page reads the launch data
  and the saved place, an xAPI state document. It then sends:
  - "initialized" at the start;
  - "answered" for each question (D-059: success means right on the first try, with tries, hints seen and points);
  - "scored" for each stage, and one for all 36 stages;
  - "completed" once, after the last stage;
  - "terminated" when the page closes.
- **Layout.** At the owner's request, the word problem stays pinned under the score bar. A new step scrolls to the
  step card, not to the top of the page.

Everything else is LP2's game as the owner's class has it: step-by-step questions that never show an answer, hints
aimed at the mistake, read-aloud in English and Brazilian Portuguese, persistence lines, three ways per problem,
chiptune music and sounds, the arcade win screen and the score bar.

## Games and the feed (D-060)

`build_cmi5.py --install` installs two packages:

- `fraction_quest.zip`: the whole game, as a game.
- `fraction_quest_stages.zip`: 36 AUs, one per problem and way, as a feed course. Each page is LP2's engine in its
  single-stage mode, with the same cmi5 runtime and layout patch.

`/feed` asks `GET /api/feed` for the next unplayed post, the number left and the played posts with their results.
A post's stage opens in a frame inside the post. When the stage is completed, it tells the feed through
`postMessage`, and the post offers **Next post**. Inside the frame, **Back to Paideia** leaves the whole page. The
whole game and the stages keep separate progress.

## Limits

- The LRS is not a general xAPI LRS. It has no voiding queries, attachments, activity profiles, signed statements or
  paging, and the module has not been run against the cmi5 or xAPI conformance suites.
- Only "Normal" launch mode, one learner, and AUs inside the package.
- The page still hides its answers only by encoding them, as in LP2: a learner who steps through the script can
  find them.
- The records describe practice on the same 36 stages. They are not a delayed or transfer test (D-059).
