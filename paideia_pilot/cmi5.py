"""cmi5 for Paideia's loopback app: course import, launch and the LMS rules (decision D-058).

A cmi5 package is a zip with `cmi5.xml` (the course structure) and its assignable units (AUs). `import` checks and
unpacks it under the ignored `data/cmi5/courses/`. A launch makes (or resumes) a registration for the local learner,
opens a session, writes the `LMS.LaunchData` state document and a "launched" statement, and sends the browser to the AU
with the cmi5 query parameters. The AU trades the one-time fetch URL for an auth token and reports to `/xapi/`
(`paideia_pilot.xapi_lrs`). Statements are checked against the cmi5 session rules before they are stored.

Learning records stay on this computer: no backup, sync or upload (D-058). `delete-records` removes a course's
records on the owner's request.

    python -m paideia_pilot.cmi5 import path/to/package.zip [--kind game|feed|course]
    python -m paideia_pilot.cmi5 list
    python -m paideia_pilot.cmi5 delete-records --course <key>
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import re
import secrets
import shutil
import sqlite3
import sys
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, urlencode
from xml.etree import ElementTree

from .xapi_lrs import LRS, XAPI_VERSION, XAPIError, agent_key, now

NS = "{https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd}"
CMI5_CATEGORY = "https://w3id.org/xapi/cmi5/context/categories/cmi5"
MOVEON_CATEGORY = "https://w3id.org/xapi/cmi5/context/categories/moveon"
SESSION_EXT = "https://w3id.org/xapi/cmi5/context/extensions/sessionid"
VERBS = {
    "launched": "http://adlnet.gov/expapi/verbs/launched",
    "initialized": "http://adlnet.gov/expapi/verbs/initialized",
    "completed": "http://adlnet.gov/expapi/verbs/completed",
    "passed": "http://adlnet.gov/expapi/verbs/passed",
    "failed": "http://adlnet.gov/expapi/verbs/failed",
    "abandoned": "https://w3id.org/xapi/adl/verbs/abandoned",
    "waived": "https://w3id.org/xapi/adl/verbs/waived",
    "terminated": "http://adlnet.gov/expapi/verbs/terminated",
    "satisfied": "https://w3id.org/xapi/adl/verbs/satisfied",
}
AU_VERBS = {VERBS[v] for v in ("initialized", "completed", "passed", "failed", "terminated")}
MOVE_ON = {"Passed", "Completed", "CompletedAndPassed", "CompletedOrPassed", "NotApplicable"}
LEARNER = {"objectType": "Agent", "name": "Paideia learner",
           "account": {"homePage": "http://127.0.0.1/paideia", "name": "learner"}}
KINDS = ("course", "game", "feed")  # where Paideia lists a course: the course list, the Games section, the feed (D-060)
RETURN_PAGES = ("/cmi5", "/games", "/feed")
# A game's stages package has the game's course id plus this suffix (fraction_quest/build_cmi5.py), and both name a
# stage by the same key at the end of its activity id ("/stage/p01w1"). That lets each course show the stages solved
# in the other. Progress stays separate (D-060): this is display only and changes no registration.
STAGES_SUFFIX = "-stages"
STAGE_KEY = re.compile(r"/stage/([A-Za-z0-9_.-]+)$")


def stage_key(activity_id: str) -> str | None:
    m = STAGE_KEY.search(activity_id or "")
    return m.group(1) if m else None
MAX_PACKAGE = 64 * 1024 * 1024
MAX_BODY = 1024 * 1024
CONTENT_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data:; media-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'self'; "
               "form-action 'none'")
SCHEMA = """
CREATE TABLE IF NOT EXISTS cmi5_courses(
  key TEXT PRIMARY KEY, course_id TEXT NOT NULL, title TEXT NOT NULL, package_sha256 TEXT NOT NULL,
  structure TEXT NOT NULL, imported TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cmi5_registrations(
  id TEXT PRIMARY KEY, course_key TEXT NOT NULL REFERENCES cmi5_courses(key), actor TEXT NOT NULL,
  actor_key TEXT NOT NULL, created TEXT NOT NULL, satisfied INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS cmi5_au_status(
  registration TEXT NOT NULL REFERENCES cmi5_registrations(id), au_index INTEGER NOT NULL,
  completed INTEGER NOT NULL DEFAULT 0, passed INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(registration, au_index));
CREATE TABLE IF NOT EXISTS cmi5_sessions(
  id TEXT PRIMARY KEY, registration TEXT NOT NULL REFERENCES cmi5_registrations(id), au_index INTEGER NOT NULL,
  fetch_key TEXT NOT NULL UNIQUE, token_hash TEXT UNIQUE, fetched INTEGER NOT NULL DEFAULT 0,
  initialized INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0, launched TEXT NOT NULL);
"""


class Cmi5Error(ValueError):
    pass


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "course"


def _lang(el) -> str:
    if el is None:
        return ""
    strings = el.findall(f"{NS}langstring")
    for s in strings:
        if (s.get("lang") or "").lower().startswith("en"):
            return (s.text or "").strip()
    return (strings[0].text or "").strip() if strings else ""


def _langs(el) -> dict:
    return {} if el is None else {s.get("lang") or "": (s.text or "").strip() for s in el.findall(f"{NS}langstring")}


def parse_structure(xml: bytes) -> dict:
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise Cmi5Error("cmi5.xml must not declare a DOCTYPE or entities")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise Cmi5Error(f"cmi5.xml does not parse: {exc}") from exc
    if root.tag != f"{NS}courseStructure":
        raise Cmi5Error("cmi5.xml root must be courseStructure in the cmi5 namespace")
    course = root.find(f"{NS}course")
    if course is None or not course.get("id"):
        raise Cmi5Error("cmi5.xml needs a course with an id")
    aus = []
    for i, au in enumerate(root.iter(f"{NS}au")):
        url = (au.findtext(f"{NS}url") or "").strip()
        move_on = au.get("moveOn", "NotApplicable")
        if not au.get("id") or not url:
            raise Cmi5Error(f"AU {i + 1} needs an id and a url")
        if move_on not in MOVE_ON:
            raise Cmi5Error(f"AU {i + 1}: unknown moveOn {move_on}")
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) or url.startswith(("/", "\\")):
            raise Cmi5Error(f"AU {i + 1}: only a relative url inside the package is supported")
        mastery = au.get("masteryScore")
        aus.append({"index": i, "id": au.get("id"), "title": _lang(au.find(f"{NS}title")), "url": url,
                    "titles": _langs(au.find(f"{NS}title")), "descriptions": _langs(au.find(f"{NS}description")),
                    "moveOn": move_on, "launchMethod": au.get("launchMethod", "AnyWindow"),
                    "masteryScore": float(mastery) if mastery else None})
    if not aus:
        raise Cmi5Error("cmi5.xml has no AU")
    return {"course_id": course.get("id"), "title": _lang(course.find(f"{NS}title")) or course.get("id"), "aus": aus}


class Cmi5:
    def __init__(self, db_path: Path | str, courses_dir: Path | str, learner: dict | None = None):
        self.lrs = LRS(db_path)
        self.courses_dir = Path(courses_dir)
        self.learner = learner or LEARNER
        with self.lrs.connect() as db:
            db.executescript(SCHEMA)
            if "kind" not in {r["name"] for r in db.execute("PRAGMA table_info(cmi5_courses)")}:
                db.execute("ALTER TABLE cmi5_courses ADD COLUMN kind TEXT NOT NULL DEFAULT 'course'")

    # ------------------------------------------------------------------------------------------------ courses
    def import_package(self, data: bytes, kind: str = "course") -> dict:
        if kind not in KINDS:
            raise Cmi5Error(f"kind must be one of {', '.join(KINDS)}")
        if len(data) > MAX_PACKAGE:
            raise Cmi5Error("package too large")
        digest = hashlib.sha256(data).hexdigest()
        try:
            zf = zipfile.ZipFile(__import__("io").BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise Cmi5Error("not a zip file") from exc
        with zf:
            names = zf.namelist()
            if "cmi5.xml" not in names:
                raise Cmi5Error("the zip has no cmi5.xml at its root")
            for n in names:
                p = PurePosixPath(n)
                if p.is_absolute() or ".." in p.parts or "\\" in n or ":" in n:
                    raise Cmi5Error(f"unsafe path in zip: {n}")
            if sum(i.file_size for i in zf.infolist()) > MAX_PACKAGE * 4:
                raise Cmi5Error("package expands too large")
            structure = parse_structure(zf.read("cmi5.xml"))
            for au in structure["aus"]:
                if au["url"].split("?", 1)[0].split("#", 1)[0] not in names:
                    raise Cmi5Error(f"AU url {au['url']} is not in the package")
            key = _key(structure["course_id"].rsplit("/", 1)[-1] or structure["title"])
            target = self.courses_dir / key
            tmp = self.courses_dir / f".{key}.{uuid.uuid4().hex}"
            tmp.mkdir(parents=True)
            try:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    out = tmp.joinpath(*PurePosixPath(info.filename).parts)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(zf.read(info))
                with self.lrs.connect() as db:
                    old = db.execute("SELECT course_id FROM cmi5_courses WHERE key=?", (key,)).fetchone()
                    if old and old["course_id"] != structure["course_id"]:
                        raise Cmi5Error(f"course key {key} is used by another course")
                    db.execute("INSERT OR REPLACE INTO cmi5_courses(key, course_id, title, package_sha256, structure, "
                               "imported, kind) VALUES(?,?,?,?,?,?,?)",
                               (key, structure["course_id"], structure["title"], digest,
                                json.dumps(structure, ensure_ascii=False), now(), kind))
                if target.exists():
                    shutil.rmtree(target)
                tmp.rename(target)
            finally:
                if tmp.exists():
                    shutil.rmtree(tmp)
        return {"key": key, "title": structure["title"], "aus": len(structure["aus"]), "sha256": digest, "kind": kind}

    def course(self, key: str, db: sqlite3.Connection | None = None) -> dict:
        own = db is None
        db = db or self.lrs.connect()
        try:
            row = db.execute("SELECT * FROM cmi5_courses WHERE key=?", (key,)).fetchone()
        finally:
            if own:
                db.close()
        if not row:
            raise Cmi5Error("no such course")
        c = dict(row)
        c["structure"] = json.loads(c["structure"])
        return c

    @staticmethod
    def activity_id(course: dict, au: dict) -> str:
        """The LMS's id for an AU in this import: stable for the same course and AU (cmi5 section 9.6.2)."""
        return "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"paideia-cmi5:{course['course_id']}:{au['id']}"))

    def courses(self, kind: str | None = None) -> list[dict]:
        out = []
        with self.lrs.connect() as db:
            rows = db.execute("SELECT key FROM cmi5_courses" + (" WHERE kind=?" if kind else "") + " ORDER BY title",
                              (kind,) if kind else ()).fetchall()
            for row in rows:
                c = self.course(row["key"], db)
                reg = db.execute("SELECT * FROM cmi5_registrations WHERE course_key=? AND actor_key=? "
                                 "ORDER BY created DESC LIMIT 1", (c["key"], agent_key(self.learner))).fetchone()
                status = {}
                if reg:
                    status = {"registration": reg["id"], "satisfied": bool(reg["satisfied"]),
                              "completed": [r["au_index"] for r in db.execute(
                                  "SELECT au_index FROM cmi5_au_status WHERE registration=? AND completed=1", (reg["id"],))],
                              "statements": db.execute("SELECT COUNT(*) FROM statements WHERE registration=?",
                                                       (reg["id"],)).fetchone()[0],
                              "results": self.results(reg["id"], db)}
                    status["solved"] = sorted({r["stage"] for r in status["results"] if r["stage"]})
                out.append({"key": c["key"], "title": c["title"], "imported": c["imported"], "kind": c["kind"],
                            "aus": [{"index": a["index"], "title": a["title"], "moveOn": a["moveOn"],
                                     "stage": stage_key(a["id"])} for a in c["structure"]["aus"]], **status})
            self._link_related(out, db)
        return out

    def _link_related(self, out: list[dict], db: sqlite3.Connection) -> None:
        """Pair each game with its stages course (and back), with the stages solved in the partner's registration."""
        everyone = {}
        for row in db.execute("SELECT key FROM cmi5_courses").fetchall():
            c = self.course(row["key"], db)
            everyone[c["course_id"]] = c
        for item in out:
            mine = self.course(item["key"], db)["course_id"]
            partner_id = mine[:-len(STAGES_SUFFIX)] if mine.endswith(STAGES_SUFFIX) else mine + STAGES_SUFFIX
            partner = everyone.get(partner_id)
            if not partner:
                continue
            reg = db.execute("SELECT id FROM cmi5_registrations WHERE course_key=? AND actor_key=? "
                             "ORDER BY created DESC LIMIT 1", (partner["key"], agent_key(self.learner))).fetchone()
            solved = sorted({r["stage"] for r in self.results(reg["id"], db) if r["stage"]}) if reg else []
            stages = [{"stage": stage_key(a["id"]), "title": a["title"]} for a in partner["structure"]["aus"]
                      if stage_key(a["id"])]
            item["related"] = {"key": partner["key"], "title": partner["title"], "kind": partner["kind"],
                               "solved": solved, "stages": stages}

    def feed_posts(self) -> dict:
        """Each AU of a feed course is one post (D-060): the next unfinished one first, then the finished ones."""
        posts = []
        with self.lrs.connect() as db:
            for row in db.execute("SELECT key FROM cmi5_courses WHERE kind='feed' ORDER BY title").fetchall():
                c = self.course(row["key"], db)
                reg = db.execute("SELECT id FROM cmi5_registrations WHERE course_key=? AND actor_key=? "
                                 "ORDER BY created DESC LIMIT 1", (c["key"], agent_key(self.learner))).fetchone()
                done = set()
                if reg:
                    done = {r["au_index"] for r in db.execute(
                        "SELECT au_index FROM cmi5_au_status WHERE registration=? AND completed=1", (reg["id"],))}
                for au in c["structure"]["aus"]:
                    result = None
                    if reg and au["index"] in done:
                        hit = db.execute("SELECT body FROM statements WHERE registration=? AND verb=? AND activity LIKE ? "
                                         "ORDER BY seq DESC LIMIT 1",
                                         (reg["id"], "http://adlnet.gov/expapi/verbs/scored",
                                          self.activity_id(c, au) + "/stage/%")).fetchone()
                        if hit:
                            body = json.loads(hit["body"])
                            score = body.get("result", {}).get("score", {})
                            result = {"raw": score.get("raw"), "max": score.get("max"), "timestamp": body["timestamp"]}
                    posts.append({"type": "game_stage", "course": c["key"], "course_title": c["title"], "au": au["index"],
                                  "title": au.get("titles", {}) or {"en-US": au["title"]},
                                  "text": au.get("descriptions", {}), "done": au["index"] in done, "result": result})
        pending = [p for p in posts if not p["done"]]
        finished = sorted((p for p in posts if p["done"]), key=lambda p: (p["result"] or {}).get("timestamp", ""), reverse=True)
        return {"next": pending[0] if pending else None, "remaining": len(pending), "total": len(posts), "done": finished}

    def results(self, registration: str, db: sqlite3.Connection) -> list[dict]:
        """Each "scored" statement of a registration, oldest first: what the learner sees as their record."""
        rows = db.execute("SELECT body FROM statements WHERE registration=? AND verb=? ORDER BY seq",
                          (registration, "http://adlnet.gov/expapi/verbs/scored")).fetchall()
        out = []
        for r in rows:
            s = json.loads(r["body"])
            score = s.get("result", {}).get("score", {})
            ext = s.get("result", {}).get("extensions", {})
            parts = s["object"]["id"].rsplit("/", 2)
            out.append({"activity": s["object"].get("definition", {}).get("name", {}).get("en-US", s["object"]["id"]),
                        "id": s["object"]["id"], "part": parts[-2] if len(parts) == 3 else "",
                        "stage": stage_key(s["object"]["id"]),
                        "raw": score.get("raw"), "max": score.get("max"), "timestamp": s["timestamp"],
                        "points": ext.get("https://paideia.local/xapi/extensions/points"),
                        "points_max": ext.get("https://paideia.local/xapi/extensions/points-max")})
        return out

    # --------------------------------------------------------------------------------------------------- launch
    def launch(self, key: str, au_index: int, origin: str, new_registration: bool = False,
               return_url: str = "/cmi5") -> dict:
        if return_url not in RETURN_PAGES:
            raise Cmi5Error("unknown return page")
        actor = self.learner
        with self.lrs.connect() as db:
            course = self.course(key, db)
            aus = course["structure"]["aus"]
            if not 0 <= au_index < len(aus):
                raise Cmi5Error("no such AU")
            au = aus[au_index]
            reg = None if new_registration else db.execute(
                "SELECT id FROM cmi5_registrations WHERE course_key=? AND actor_key=? ORDER BY created DESC LIMIT 1",
                (key, agent_key(actor))).fetchone()
            registration = reg["id"] if reg else str(uuid.uuid4())
            if not reg:
                db.execute("INSERT INTO cmi5_registrations(id, course_key, actor, actor_key, created) VALUES(?,?,?,?,?)",
                           (registration, key, json.dumps(actor), agent_key(actor), now()))
            activity = self.activity_id(course, au)
            stale = db.execute("SELECT * FROM cmi5_sessions WHERE registration=? AND au_index=? AND closed=0",
                               (registration, au_index)).fetchall()
            statements = []
            for s in stale:  # a session that was never terminated is abandoned (cmi5 section 9.3.9)
                db.execute("UPDATE cmi5_sessions SET closed=1 WHERE id=?", (s["id"],))
                if s["initialized"]:
                    statements.append(self._lms_statement(course, au, registration, s["id"], "abandoned", actor))
            session = str(uuid.uuid4())
            fetch_key = secrets.token_urlsafe(24)
            db.execute("INSERT INTO cmi5_sessions(id, registration, au_index, fetch_key, launched) VALUES(?,?,?,?,?)",
                       (session, registration, au_index, fetch_key, now()))
            launch_data = {
                "contextTemplate": {"contextActivities": {"grouping": [{"id": au["id"]}]},
                                    "extensions": {SESSION_EXT: session}},
                "launchMode": "Normal", "launchMethod": au["launchMethod"], "moveOn": au["moveOn"],
                "returnURL": return_url,
            }
            if au["masteryScore"] is not None:
                launch_data["masteryScore"] = au["masteryScore"]
            statements.append(self._lms_statement(course, au, registration, session, "launched", actor,
                                                  extensions={"https://w3id.org/xapi/cmi5/context/extensions/launchmode": "Normal",
                                                              "https://w3id.org/xapi/cmi5/context/extensions/moveon": au["moveOn"],
                                                              "https://w3id.org/xapi/cmi5/context/extensions/launchparameters": ""}))
            self.lrs.store_statements(statements, db)
            db.commit()
        self.lrs.put_document("state", "LMS.LaunchData", actor, json.dumps(launch_data).encode("utf-8"),
                              "application/json", activity, registration)
        params = {"endpoint": f"{origin}/xapi/", "fetch": f"{origin}/cmi5/fetch/{fetch_key}",
                  "actor": json.dumps(actor, separators=(",", ":")), "registration": registration, "activityId": activity}
        url = f"/cmi5/content/{quote(key)}/{au['url']}"
        url += ("&" if "?" in url else "?") + urlencode(params)
        return {"url": url, "registration": registration, "session": session}

    def _lms_statement(self, course, au, registration, session, verb, actor, extensions=None, object_id=None):
        ctx = {"registration": registration,
               "contextActivities": {"grouping": [{"id": au["id"]}], "category": [{"id": CMI5_CATEGORY}]},
               "extensions": {SESSION_EXT: session, **(extensions or {})}}
        if verb == "satisfied":
            ctx["contextActivities"] = {"category": [{"id": CMI5_CATEGORY}]}
            ctx["extensions"] = {SESSION_EXT: session}
        return {"id": str(uuid.uuid4()), "actor": actor, "verb": {"id": VERBS[verb], "display": {"en-US": verb}},
                "object": {"objectType": "Activity", "id": object_id or self.activity_id(course, au)},
                "context": ctx, "timestamp": now()}

    def fetch(self, fetch_key: str) -> dict:
        """cmi5 section 8.2: the first POST returns the auth token; any later one returns an error (still 200)."""
        token = secrets.token_urlsafe(32)
        with self.lrs.connect() as db:
            row = db.execute("SELECT id, fetched, closed FROM cmi5_sessions WHERE fetch_key=?", (fetch_key,)).fetchone()
            if not row:
                return {"error-code": "3", "error-text": "unknown launch"}
            if row["fetched"] or row["closed"]:
                return {"error-code": "1", "error-text": "the auth token was already fetched"}
            credential = base64.b64encode(f"{row['id']}:{token}".encode()).decode()
            db.execute("UPDATE cmi5_sessions SET fetched=1, token_hash=? WHERE id=?",
                       (hashlib.sha256(credential.encode()).hexdigest(), row["id"]))
        return {"auth-token": credential}

    def session_for(self, authorization: str | None, db: sqlite3.Connection):
        if not authorization or not authorization.startswith("Basic "):
            raise XAPIError(401, "authorization required")
        credential = authorization[6:].strip()
        row = db.execute("SELECT * FROM cmi5_sessions WHERE token_hash=?",
                         (hashlib.sha256(credential.encode()).hexdigest(),)).fetchone()
        if not row:
            raise XAPIError(401, "unknown or expired token")
        reg = db.execute("SELECT * FROM cmi5_registrations WHERE id=?", (row["registration"],)).fetchone()
        course = self.course(reg["course_key"], db)
        return row, reg, course, course["structure"]["aus"][row["au_index"]]

    # ------------------------------------------------------------------------------------------------ AU rules
    def accept(self, authorization: str | None, statements: list[dict]) -> list[str]:
        with self.lrs.connect() as db:
            session, reg, course, au = self.session_for(authorization, db)
            if session["closed"]:
                raise XAPIError(403, "the session has ended")
            activity = self.activity_id(course, au)
            status = db.execute("SELECT * FROM cmi5_au_status WHERE registration=? AND au_index=?",
                                (reg["id"], au["index"])).fetchone()
            done = {k: bool(status[k]) if status else False for k in ("completed", "passed", "failed")}
            initialized, closing, lms = bool(session["initialized"]), False, []
            for s in statements:
                if closing:
                    raise XAPIError(403, "no statement may follow terminated")
                if not isinstance(s, dict):
                    raise XAPIError(400, "a statement must be an object")
                if agent_key(s.get("actor")) != reg["actor_key"]:
                    raise XAPIError(403, "actor does not match the launch")
                ctx = s.get("context") or {}
                if ctx.get("registration") != reg["id"]:
                    raise XAPIError(403, "registration does not match the launch")
                if (ctx.get("extensions") or {}).get(SESSION_EXT) != session["id"]:
                    raise XAPIError(403, "session id does not match the launch")
                verb = (s.get("verb") or {}).get("id")
                cats = {c.get("id") for c in (ctx.get("contextActivities") or {}).get("category", []) if isinstance(c, dict)}
                defined = CMI5_CATEGORY in cats
                if defined:
                    if verb not in AU_VERBS:
                        raise XAPIError(403, "an AU may not send this cmi5 verb")
                    if (s.get("object") or {}).get("id") != activity:
                        raise XAPIError(403, "a cmi5 statement's object must be the AU")
                if not initialized and not (defined and verb == VERBS["initialized"]):
                    raise XAPIError(403, "the first statement of a session must be initialized")
                if defined and verb == VERBS["initialized"]:
                    if initialized:
                        raise XAPIError(403, "initialized was already sent in this session")
                    initialized = True
                result = s.get("result") or {}
                if defined and verb in (VERBS["completed"], VERBS["passed"], VERBS["failed"]):
                    name = next(k for k, v in VERBS.items() if v == verb)
                    if done["completed"] and name == "completed" or (done["passed"] and name in ("passed", "failed")):
                        raise XAPIError(403, f"{name} was already recorded for this registration")
                    if MOVEON_CATEGORY not in cats:
                        raise XAPIError(403, "completed, passed and failed need the moveOn category")
                    if name == "completed" and result.get("completion") is not True:
                        raise XAPIError(403, "completed needs result.completion true")
                    if name in ("passed", "failed") and au["masteryScore"] is not None:
                        scaled = (result.get("score") or {}).get("scaled")
                        if not isinstance(scaled, (int, float)) or (scaled >= au["masteryScore"]) != (name == "passed"):
                            raise XAPIError(403, "passed/failed does not agree with the mastery score")
                    done[name] = True
                if defined and verb == VERBS["terminated"]:
                    closing = True
            ids = self.lrs.store_statements(statements, db)
            db.execute("UPDATE cmi5_sessions SET initialized=?, closed=? WHERE id=?",
                       (int(initialized), int(closing), session["id"]))
            db.execute("INSERT OR REPLACE INTO cmi5_au_status VALUES(?,?,?,?,?)",
                       (reg["id"], au["index"], int(done["completed"]), int(done["passed"]), int(done["failed"])))
            if not reg["satisfied"] and self._satisfied(course, reg["id"], db):
                db.execute("UPDATE cmi5_registrations SET satisfied=1 WHERE id=?", (reg["id"],))
                lms.append(self._lms_statement(course, au, reg["id"], session["id"], "satisfied",
                                               json.loads(reg["actor"]), object_id=course["course_id"]))
                self.lrs.store_statements(lms, db)
            db.commit()
        return ids

    @staticmethod
    def _satisfied(course: dict, registration: str, db) -> bool:
        rows = {r["au_index"]: r for r in db.execute("SELECT * FROM cmi5_au_status WHERE registration=?", (registration,))}
        for au in course["structure"]["aus"]:
            r = rows.get(au["index"])
            c, p = bool(r and r["completed"]), bool(r and r["passed"])
            ok = {"NotApplicable": True, "Completed": c, "Passed": p, "CompletedAndPassed": c and p,
                  "CompletedOrPassed": c or p}[au["moveOn"]]
            if not ok:
                return False
        return True

    def check_document_access(self, authorization, agent, activity, registration):
        """An AU may read and write only its own documents (its actor, AU activity and registration)."""
        with self.lrs.connect() as db:
            session, reg, course, au = self.session_for(authorization, db)
        if agent_key(agent) != reg["actor_key"]:
            raise XAPIError(403, "agent does not match the launch")
        if activity is not None and activity != self.activity_id(course, au):
            raise XAPIError(403, "activity does not match the launch")
        if registration is not None and registration not in ("", reg["id"]):
            raise XAPIError(403, "registration does not match the launch")
        return session

    # ------------------------------------------------------------------------------------------------- records
    def delete_records(self, key: str) -> dict:
        with self.lrs.connect() as db:
            self.course(key, db)
            regs = [r["id"] for r in db.execute("SELECT id FROM cmi5_registrations WHERE course_key=?", (key,))]
            n = 0
            for r in regs:
                n += db.execute("DELETE FROM statements WHERE registration=?", (r,)).rowcount
                db.execute("DELETE FROM documents WHERE registration=?", (r,))
                db.execute("DELETE FROM cmi5_sessions WHERE registration=?", (r,))
                db.execute("DELETE FROM cmi5_au_status WHERE registration=?", (r,))
            db.execute("DELETE FROM cmi5_registrations WHERE course_key=?", (key,))
            db.commit()
        return {"course": key, "registrations": len(regs), "statements": n}


# ------------------------------------------------------------------------------------------------------ HTTP layer
def handle(app: Cmi5, method: str, path: str, query: str, headers, body: bytes, origin: str):
    """Answer a /xapi/, /cmi5/ or /api/cmi5/ request. Returns (status, headers, body bytes)."""
    q = {k: v[0] for k, v in parse_qs(query, keep_blank_values=True).items()}
    try:
        if path.startswith("/cmi5/content/") and method == "GET":
            return _content(app, path.removeprefix("/cmi5/content/"))
        if path.startswith("/cmi5/fetch/") and method == "POST":
            return _json(200, app.fetch(path.removeprefix("/cmi5/fetch/")))
        if path == "/api/cmi5/courses" and method == "GET":
            return _json(200, {"courses": app.courses(q.get("kind") or None)})
        if path == "/api/feed" and method == "GET":
            return _json(200, app.feed_posts())
        if path == "/api/cmi5/launch" and method == "POST":
            data = json.loads(body or b"{}")
            if not isinstance(data, dict) or not isinstance(data.get("course"), str):
                return _json(400, {"error": "course required"})
            return _json(200, app.launch(data["course"], int(data.get("au", 0)), origin, bool(data.get("new_registration")),
                                         str(data.get("return") or "/cmi5")))
        if path == "/xapi/about" and method == "GET":
            return _json(200, {"version": [XAPI_VERSION]})
        if path.startswith("/xapi/"):
            if not headers.get("X-Experience-API-Version", "").startswith("1.0"):
                return _json(400, {"error": "X-Experience-API-Version 1.0.x required"})
            return _xapi(app, method, path.removeprefix("/xapi/"), q, headers, body)
    except (Cmi5Error, ValueError) as exc:
        if isinstance(exc, XAPIError):
            return _json(exc.status, {"error": str(exc)})
        return _json(400, {"error": str(exc)})
    return _json(404, {"error": "Not found"})


def _json(status, payload, extra=None):
    out = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    h = {"Content-Type": "application/json; charset=utf-8", "X-Experience-API-Version": XAPI_VERSION,
         "Cache-Control": "no-store", **(extra or {})}
    return status, h, out


def _content(app: Cmi5, rest: str):
    parts = PurePosixPath(rest).parts
    if len(parts) < 2 or any(p in ("..", ".") or "\\" in p or ":" in p for p in parts):
        return _json(404, {"error": "Not found"})
    base = (app.courses_dir / parts[0]).resolve()
    file = base.joinpath(*parts[1:]).resolve()
    if base not in file.parents or not file.is_file() or parts[0].startswith("."):
        return _json(404, {"error": "Not found"})
    mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
        mime += "; charset=utf-8"
    return 200, {"Content-Type": mime, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": CONTENT_CSP}, file.read_bytes()


def _xapi(app: Cmi5, method, resource, q, headers, body):
    auth = headers.get("Authorization")
    if resource == "statements":
        if method == "GET":
            with app.lrs.connect() as db:
                session, reg, _, _ = app.session_for(auth, db)
            if q.get("statementId"):
                s = app.lrs.get_statement(q["statementId"])
                if not s or s.get("context", {}).get("registration") != reg["id"]:
                    return _json(404, {"error": "Not found"})
                return _json(200, s)
            res = app.lrs.query_statements(registration=reg["id"], verb=q.get("verb"), activity=q.get("activity"),
                                           since=q.get("since"), limit=int(q.get("limit") or 0),
                                           ascending=q.get("ascending") == "true")
            return _json(200, res)
        if method in ("POST", "PUT"):
            try:
                data = json.loads(body)
            except ValueError:
                return _json(400, {"error": "statements must be JSON"})
            if method == "PUT":
                if not isinstance(data, dict) or not q.get("statementId"):
                    return _json(400, {"error": "PUT needs statementId and one statement"})
                if data.get("id", q["statementId"]).lower() != q["statementId"].lower():
                    return _json(400, {"error": "statementId does not match the statement id"})
                data["id"] = q["statementId"]
                app.accept(auth, [data])
                return 204, {"X-Experience-API-Version": XAPI_VERSION}, b""
            ids = app.accept(auth, data if isinstance(data, list) else [data])
            return _json(200, ids)
    kinds = {"activities/state": "state", "agents/profile": "agent_profile"}
    if resource in kinds:
        kind = kinds[resource]
        doc_id = q.get("stateId" if kind == "state" else "profileId")
        agent = q.get("agent")
        if not doc_id or not agent:
            return _json(400, {"error": "document id and agent required"})
        activity = q.get("activityId") if kind == "state" else None
        if kind == "state" and not activity:
            return _json(400, {"error": "activityId required"})
        registration = q.get("registration", "")
        app.check_document_access(auth, agent, activity, registration if kind == "state" else None)
        if kind == "state" and doc_id == "LMS.LaunchData" and method != "GET":
            return _json(403, {"error": "LMS.LaunchData is read-only for the AU"})
        if kind == "agent_profile" and method != "GET":
            return _json(403, {"error": "the learner preferences are read-only for the AU"})
        if method == "GET":
            doc = app.lrs.get_document(kind, doc_id, agent, activity or "", registration)
            if not doc:
                return _json(404, {"error": "Not found"})
            ctype, data, etag = doc
            return 200, {"Content-Type": ctype, "ETag": etag, "X-Experience-API-Version": XAPI_VERSION,
                         "Cache-Control": "no-store"}, data
        if method in ("PUT", "POST"):
            if len(body) > MAX_BODY:
                return _json(413, {"error": "document too large"})
            ctype = headers.get("Content-Type", "application/octet-stream")
            etag = app.lrs.put_document(kind, doc_id, agent, body, ctype, activity or "", registration,
                                        merge=method == "POST", if_match=headers.get("If-Match"),
                                        if_none_match=headers.get("If-None-Match"))
            return 204, {"ETag": etag, "X-Experience-API-Version": XAPI_VERSION}, b""
        if method == "DELETE":
            app.lrs.delete_document(kind, doc_id, agent, activity or "", registration)
            return 204, {"X-Experience-API-Version": XAPI_VERSION}, b""
    return _json(404, {"error": "Not found"})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Paideia cmi5 courses and learning records")
    ap.add_argument("--db", type=Path, default=Path("data/learning_records.sqlite"))
    ap.add_argument("--courses", type=Path, default=Path("data/cmi5/courses"))
    sub = ap.add_subparsers(dest="action", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("zip", type=Path)
    imp.add_argument("--kind", choices=KINDS, default="course", help="list it in the course list, Games, or the feed")
    sub.add_parser("list")
    d = sub.add_parser("delete-records", help="delete every learning record of a course (not the course itself)")
    d.add_argument("--course", required=True)
    args = ap.parse_args(argv)
    app = Cmi5(args.db, args.courses)
    try:
        if args.action == "import":
            out = app.import_package(args.zip.read_bytes(), args.kind)
        elif args.action == "list":
            out = app.courses()
        else:
            out = app.delete_records(args.course)
    except Cmi5Error as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
