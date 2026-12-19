"""A small local xAPI Learning Record Store for Paideia's loopback app (decision D-058).

It keeps xAPI 1.0.3 statements and documents (activity state, agent profiles) in one SQLite file under the ignored
`data/` folder. It implements the part of xAPI that cmi5 needs: store and read statements, and read and write
state and agent-profile documents. It is not a conformant general-purpose LRS: no voiding queries, attachments,
`attachments=true`, `format=ids`, activity profiles, `more` paging beyond one page, or signed statements.

Who may write is decided by the caller (`paideia_pilot.cmi5`), which checks a session's auth token and the cmi5 rules
before a statement reaches `store_statements`.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

XAPI_VERSION = "1.0.3"
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS statements(
  id TEXT PRIMARY KEY, registration TEXT, verb TEXT NOT NULL, activity TEXT, actor_key TEXT NOT NULL,
  timestamp TEXT NOT NULL, stored TEXT NOT NULL, body TEXT NOT NULL, seq INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS statements_registration ON statements(registration, seq);
CREATE TABLE IF NOT EXISTS documents(
  kind TEXT NOT NULL CHECK(kind IN ('state','agent_profile')), activity TEXT NOT NULL DEFAULT '',
  agent_key TEXT NOT NULL, registration TEXT NOT NULL DEFAULT '', doc_id TEXT NOT NULL,
  content_type TEXT NOT NULL, body BLOB NOT NULL, etag TEXT NOT NULL, updated TEXT NOT NULL,
  PRIMARY KEY(kind, activity, agent_key, registration, doc_id));
"""


class _Connection(sqlite3.Connection):
    """A connection whose `with` block commits (or rolls back) and then closes, unlike sqlite3's default."""

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


class XAPIError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def agent_key(agent) -> str:
    """One string per agent identifier (IFI), so the same learner matches however the JSON is ordered."""
    if isinstance(agent, str):
        try:
            agent = json.loads(agent)
        except ValueError as exc:
            raise XAPIError(400, "agent is not JSON") from exc
    if not isinstance(agent, dict):
        raise XAPIError(400, "agent must be an object")
    if isinstance(agent.get("account"), dict):
        acc = agent["account"]
        if not isinstance(acc.get("homePage"), str) or not isinstance(acc.get("name"), str):
            raise XAPIError(400, "account needs homePage and name")
        return f"account:{acc['homePage']}|{acc['name']}"
    for ifi in ("mbox", "mbox_sha1sum", "openid"):
        if isinstance(agent.get(ifi), str):
            return f"{ifi}:{agent[ifi]}"
    raise XAPIError(400, "agent has no identifier")


def _check_statement(s) -> dict:
    if not isinstance(s, dict):
        raise XAPIError(400, "a statement must be an object")
    agent_key(s.get("actor"))
    verb = s.get("verb")
    if not isinstance(verb, dict) or not isinstance(verb.get("id"), str) or ":" not in verb["id"]:
        raise XAPIError(400, "verb.id must be an IRI")
    obj = s.get("object")
    if not isinstance(obj, dict) or obj.get("objectType", "Activity") != "Activity" or not isinstance(obj.get("id"), str):
        raise XAPIError(400, "object must be an Activity with an id")
    if "id" in s and not (isinstance(s["id"], str) and UUID_RE.match(s["id"])):
        raise XAPIError(400, "statement id must be a UUID")
    ctx = s.get("context", {})
    if not isinstance(ctx, dict):
        raise XAPIError(400, "context must be an object")
    reg = ctx.get("registration")
    if reg is not None and not (isinstance(reg, str) and UUID_RE.match(reg)):
        raise XAPIError(400, "registration must be a UUID")
    for field in ("stored", "authority"):
        s.pop(field, None)  # set by the LRS
    return s


class LRS:
    def __init__(self, path: Path | str, authority: dict | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.authority = authority or {"objectType": "Agent", "name": "Paideia",
                                       "account": {"homePage": "http://127.0.0.1/paideia", "name": "paideia-lms"}}
        self._lock = threading.Lock()
        with self.connect() as db:
            db.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, factory=_Connection)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    # ------------------------------------------------------------------------------------------------ statements
    def store_statements(self, statements: list[dict], db: sqlite3.Connection | None = None) -> list[str]:
        """Store checked statements in one transaction. A repeated id with identical content is a no-op."""
        own = db is None
        db = db or self.connect()
        ids = []
        try:
            with self._lock:
                seq = db.execute("SELECT COALESCE(MAX(seq),0) FROM statements").fetchone()[0]
                for raw in statements:
                    s = _check_statement(json.loads(json.dumps(raw)))
                    s.setdefault("id", str(uuid.uuid4()))
                    s["id"] = s["id"].lower()
                    old = db.execute("SELECT body FROM statements WHERE id=?", (s["id"],)).fetchone()
                    if old:
                        prior = json.loads(old["body"])
                        prior.pop("stored", None), prior.pop("authority", None)
                        for filled in ("timestamp", "version"):  # set by this LRS when the first copy lacked them
                            s.setdefault(filled, prior.get(filled))
                        if prior != s:
                            raise XAPIError(409, f"statement {s['id']} already exists with different content")
                        ids.append(s["id"])
                        continue
                    s.setdefault("timestamp", now())
                    s.setdefault("version", XAPI_VERSION)
                    s["stored"] = now()
                    s["authority"] = self.authority
                    seq += 1
                    db.execute("INSERT INTO statements VALUES(?,?,?,?,?,?,?,?,?)",
                               (s["id"], s.get("context", {}).get("registration"), s["verb"]["id"], s["object"]["id"],
                                agent_key(s["actor"]), s["timestamp"], s["stored"],
                                json.dumps(s, ensure_ascii=False, separators=(",", ":")), seq))
                    ids.append(s["id"])
            if own:
                db.commit()
        except Exception:
            if own:
                db.rollback()
            raise
        finally:
            if own:
                db.close()
        return ids

    def get_statement(self, statement_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT body FROM statements WHERE id=?", (statement_id.lower(),)).fetchone()
        return json.loads(row["body"]) if row else None

    def query_statements(self, registration=None, verb=None, activity=None, agent=None, since=None,
                         limit: int = 0, ascending: bool = False) -> dict:
        where, args = [], []
        for col, val in (("registration", registration), ("verb", verb), ("activity", activity)):
            if val:
                where.append(f"{col}=?")
                args.append(val)
        if agent:
            where.append("actor_key=?")
            args.append(agent_key(agent))
        if since:
            where.append("stored>?")
            args.append(since)
        sql = "SELECT body FROM statements" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY seq " + ("ASC" if ascending else "DESC")
        limit = max(0, min(int(limit or 0), 1000)) or 1000
        sql += f" LIMIT {limit}"
        with self.connect() as db:
            rows = db.execute(sql, args).fetchall()
        return {"statements": [json.loads(r["body"]) for r in rows], "more": ""}

    # ------------------------------------------------------------------------------------------------- documents
    @staticmethod
    def _etag(body: bytes) -> str:
        return '"' + hashlib.sha1(body).hexdigest() + '"'

    def get_document(self, kind: str, doc_id: str, agent, activity: str = "", registration: str = ""):
        with self.connect() as db:
            row = db.execute("SELECT content_type, body, etag FROM documents WHERE kind=? AND activity=? AND agent_key=? "
                             "AND registration=? AND doc_id=?",
                             (kind, activity or "", agent_key(agent), registration or "", doc_id)).fetchone()
        return (row["content_type"], bytes(row["body"]), row["etag"]) if row else None

    def put_document(self, kind: str, doc_id: str, agent, body: bytes, content_type: str, activity: str = "",
                     registration: str = "", merge: bool = False, if_match: str | None = None,
                     if_none_match: str | None = None) -> str:
        key = agent_key(agent)
        with self._lock, self.connect() as db:
            row = db.execute("SELECT content_type, body, etag FROM documents WHERE kind=? AND activity=? AND agent_key=? "
                             "AND registration=? AND doc_id=?",
                             (kind, activity or "", key, registration or "", doc_id)).fetchone()
            if if_none_match == "*" and row:
                raise XAPIError(412, "document exists")
            if if_match and (not row or if_match not in (row["etag"], "*")):
                raise XAPIError(412, "document changed")
            if merge and row:
                if not (content_type.startswith("application/json") and row["content_type"].startswith("application/json")):
                    raise XAPIError(400, "POST merges JSON documents only")
                try:
                    old, new = json.loads(row["body"]), json.loads(body)
                except ValueError as exc:
                    raise XAPIError(400, "document is not JSON") from exc
                if not isinstance(old, dict) or not isinstance(new, dict):
                    raise XAPIError(400, "POST merges JSON objects only")
                old.update(new)
                body = json.dumps(old, ensure_ascii=False).encode("utf-8")
            elif content_type.startswith("application/json"):
                try:
                    json.loads(body)
                except ValueError as exc:
                    raise XAPIError(400, "document is not JSON") from exc
            etag = self._etag(body)
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?,?,?)",
                       (kind, activity or "", key, registration or "", doc_id, content_type, body, etag, now()))
        return etag

    def delete_document(self, kind: str, doc_id: str, agent, activity: str = "", registration: str = "") -> None:
        with self._lock, self.connect() as db:
            db.execute("DELETE FROM documents WHERE kind=? AND activity=? AND agent_key=? AND registration=? AND doc_id=?",
                       (kind, activity or "", agent_key(agent), registration or "", doc_id))
