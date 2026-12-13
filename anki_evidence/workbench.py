"""Read-only source retrieval and private claim review.

This module never writes to Anki, Zotero, or the Docling source database.
Candidate retrieval has no authority to set a claim verdict.
"""

from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def digest(*values: object) -> str:
    return hashlib.sha256("\x1f".join(str(v) for v in values).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"br", "p", "div", "li"}:
            self.parts.append(" ")


def plain(value: str) -> str:
    parser = _PlainText()
    parser.feed(value)
    return " ".join("".join(parser.parts).split())


def read_only(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


class ReviewStore:
    """An ignored private SQLite store. Paths and content must not be committed."""

    def __init__(self, path: str | Path, *, readonly=False):
        self.path = Path(path)
        self.readonly = readonly
        if readonly:
            with closing(self.connect()) as db:
                db.execute("SELECT 1 FROM claims LIMIT 1")
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            existing = {name for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )}
            review_tables = {"cards", "claims", "candidates", "reviews", "dispositions"}
            if app_id not in {0, 0x50414556} or (existing and existing not in (
                review_tables, review_tables | {"disposition_evidence"}
            )):
                raise ValueError("Choose a separate Paideia review database")
            db.execute("PRAGMA application_id=0x50414556")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cards (
                    note_id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL, deck TEXT NOT NULL,
                    fingerprint TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
                    captured_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY, note_id INTEGER NOT NULL REFERENCES cards(note_id),
                    statement TEXT NOT NULL, kind TEXT NOT NULL, atomic INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'unreviewed'
                        CHECK(status IN ('unreviewed','supported','qualified','contradicted','insufficient')),
                    card_fingerprint TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candidates (
                    candidate_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    source_id TEXT NOT NULL, zotero_item_key TEXT NOT NULL,
                    document_id TEXT NOT NULL, extraction_id TEXT NOT NULL,
                    element_id TEXT NOT NULL, local_page INTEGER,
                    rank_score INTEGER NOT NULL, retrieval_terms TEXT NOT NULL,
                    UNIQUE(claim_id,source_id,element_id)
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    review_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id),
                    stance TEXT NOT NULL CHECK(stance IN ('supports','qualifies','contradicts','irrelevant')),
                    original_pdf_sha256 TEXT NOT NULL, original_pdf_page INTEGER NOT NULL,
                    original_checked INTEGER NOT NULL CHECK(original_checked=1),
                    rationale TEXT NOT NULL, reviewer TEXT NOT NULL, reviewed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dispositions (
                    disposition_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    status TEXT NOT NULL CHECK(status IN ('supported','qualified','contradicted','insufficient')),
                    rationale TEXT NOT NULL, proposed_edit TEXT, reviewer TEXT NOT NULL,
                    decided_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS disposition_evidence (
                    disposition_id TEXT NOT NULL REFERENCES dispositions(disposition_id),
                    review_id TEXT NOT NULL REFERENCES reviews(review_id),
                    PRIMARY KEY(disposition_id,review_id)
                );
            """)

    def connect(self) -> sqlite3.Connection:
        db = read_only(self.path) if self.readonly else sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def inventory(self, anki_db: str | Path, deck_name: str) -> dict:
        """Copy only one deck's cards from an authorized Anki snapshot."""
        with closing(read_only(anki_db)) as anki:
            decks = anki.execute("SELECT id,name FROM decks WHERE name COLLATE BINARY=?", (deck_name,)).fetchall()
            if len(decks) != 1:
                raise ValueError("Expected exactly one deck with that name")
            rows = anki.execute("""
                SELECT n.id,c.id,n.flds FROM cards c JOIN notes n ON n.id=c.nid
                WHERE (c.did=? AND c.odid=0) OR c.odid=? ORDER BY n.id,c.id
            """, (decks[0][0], decks[0][0])).fetchall()
        if len({row[0] for row in rows}) != len(rows):
            raise ValueError("This workbench currently requires one card per note")
        with closing(self.connect()) as db, db:
            changed = 0
            for note_id, card_id, fields in rows:
                parts = fields.split("\x1f")
                question = plain(parts[0]) if parts else ""
                answer = plain(parts[1]) if len(parts) > 1 else ""
                fingerprint = digest(fields)
                previous = db.execute("SELECT fingerprint FROM cards WHERE note_id=?", (note_id,)).fetchone()
                if previous and previous[0] != fingerprint:
                    changed += 1
                db.execute("""INSERT INTO cards VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(note_id) DO UPDATE SET card_id=excluded.card_id,
                    fingerprint=excluded.fingerprint, question=excluded.question,
                    answer=excluded.answer, captured_at=excluded.captured_at""",
                    (note_id, card_id, deck_name, fingerprint, question, answer, now()))
                if not db.execute("SELECT 1 FROM claims WHERE note_id=? AND card_fingerprint=?", (note_id, fingerprint)).fetchone():
                    db.execute("INSERT OR IGNORE INTO claims VALUES (?,?,?,?,?,?,?,?)",
                               (digest(note_id, "undivided", fingerprint), note_id, answer, "not_decomposed", 0,
                                "unreviewed", fingerprint, now()))
            return {"cards": len(rows), "changed_cards": changed,
                    "undecomposed": db.execute("""SELECT COUNT(DISTINCT c.note_id) FROM cards c
                        JOIN claims a ON a.note_id=c.note_id WHERE a.atomic=0""").fetchone()[0]}

    def add_claim(self, note_id: int, statement: str, kind: str) -> str:
        statement = statement.strip()
        if not statement or not kind.strip():
            raise ValueError("Claim and kind are required")
        with closing(self.connect()) as db, db:
            card = db.execute("SELECT fingerprint FROM cards WHERE note_id=?", (note_id,)).fetchone()
            if not card:
                raise KeyError(note_id)
            claim_id = digest(note_id, card[0], kind, statement)
            db.execute("INSERT OR IGNORE INTO claims VALUES (?,?,?,?,?,?,?,?)",
                       (claim_id, note_id, statement, kind, 1, "unreviewed", card[0], now()))
            return claim_id

    @staticmethod
    def _check_revision_target(db, deck, note_id, expected):
        current = db.execute("SELECT deck,fingerprint FROM cards WHERE note_id=?", (note_id,)).fetchone()
        if current and (current[0] != deck or current[1] not in expected):
            raise ValueError(f"Review store has a different deck or version for note {note_id}")

    def check_revision_targets(self, deck, targets):
        with closing(self.connect()) as db:
            for note_id, previous in targets:
                self._check_revision_target(db, deck, note_id, {previous})

    def enqueue_revisions(self, deck, revisions):
        """Import only verified edit readback and enqueue its exact claim wording."""
        ids = []
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for row in revisions:
                note_id, card_id = row["note_id"], row["card_id"]
                front, back = row["fields"]
                fingerprint = digest("\x1f".join(row["fields"]))
                self._check_revision_target(db, deck, note_id, {row["before_fingerprint"], fingerprint})
                db.execute("""INSERT INTO cards VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(note_id) DO UPDATE SET card_id=excluded.card_id,
                    fingerprint=excluded.fingerprint,question=excluded.question,
                    answer=excluded.answer,captured_at=excluded.captured_at""",
                    (note_id, card_id, deck, fingerprint, plain(front), plain(back), now()))
                db.execute("DELETE FROM claims WHERE note_id=? AND card_fingerprint=? AND atomic=0",
                           (note_id, fingerprint))
                for statement in row["revised_claims"]:
                    claim_id = digest(note_id, fingerprint, "paraphrase", statement)
                    db.execute("INSERT OR IGNORE INTO claims VALUES (?,?,?,?,?,?,?,?)",
                               (claim_id, note_id, statement, "paraphrase", 1, "unreviewed", fingerprint, now()))
                    ids.append(claim_id)
        return ids

    def mark_decomposed(self, note_id: int) -> None:
        with closing(self.connect()) as db, db:
            if not db.execute("SELECT 1 FROM claims WHERE note_id=? AND atomic=1", (note_id,)).fetchone():
                raise ValueError("Add an atomic claim first")
            db.execute("DELETE FROM claims WHERE note_id=? AND atomic=0", (note_id,))

    def search(self, source_db: str | Path, claim_id: str, terms: list[str], limit: int = 20,
               item_key: str | None = None) -> list[dict]:
        terms = list(dict.fromkeys(" ".join(t.casefold().split()) for t in terms if t.strip()))
        if not terms or not 1 <= limit <= 100:
            raise ValueError("Provide terms and a limit from 1 to 100")
        with closing(self.connect()) as db:
            claim = db.execute("""SELECT a.atomic,a.card_fingerprint,c.fingerprint FROM claims a
                JOIN cards c ON c.note_id=a.note_id WHERE a.claim_id=?""", (claim_id,)).fetchone()
            if not claim or not claim[0] or claim[1] != claim[2]:
                raise ValueError("Claim is missing, undecomposed, or stale")
        matches = []
        with closing(read_only(source_db)) as src:
            rows = src.execute("""SELECT s.source_id,s.zotero_item_key,sd.document_id,
                e.extraction_id,e.element_id,e.local_page,e.content
                FROM elements e JOIN extractions x ON x.extraction_id=e.extraction_id
                JOIN source_documents sd ON sd.document_id=x.document_id
                JOIN sources s ON s.source_id=sd.source_id
                WHERE e.kind='text' AND e.content IS NOT NULL AND x.status='complete'
                AND (? IS NULL OR s.zotero_item_key=?)""", (item_key, item_key))
            for source_id, item_key, document_id, extraction_id, element_id, page, content in rows:
                original, content = content, " ".join(content.casefold().split())
                hit = [t for t in terms if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", content)]
                if hit and page is not None:
                    matches.append({"source_id": source_id, "zotero_item_key": item_key,
                                    "document_id": document_id, "extraction_id": extraction_id,
                                    "element_id": element_id, "local_page": page,
                                    "rank_score": len(hit), "retrieval_terms": ", ".join(hit),
                                    "extracted_text": original})
        matches.sort(key=lambda x: (-x["rank_score"], x["zotero_item_key"],
                                    x["local_page"] or 0, x["element_id"]))
        matches = matches[:limit]
        with closing(self.connect()) as db, db:
            for row in matches:
                row["candidate_id"] = digest(claim_id, row["source_id"], row["element_id"])
                db.execute("INSERT OR IGNORE INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (row["candidate_id"], claim_id, row["source_id"], row["zotero_item_key"],
                            row["document_id"], row["extraction_id"], row["element_id"],
                            row["local_page"], row["rank_score"], row["retrieval_terms"]))
        return matches

    def review(self, source_db: str | Path, claim_id: str, candidate_id: str,
               pdf: str | Path, stance: str, rationale: str, reviewer: str, *,
               checked_page: int) -> str:
        if stance not in {"supports", "qualifies", "contradicts", "irrelevant"}:
            raise ValueError("Invalid stance")
        if not rationale.strip() or not reviewer.strip():
            raise ValueError("Reviewer and rationale are required")
        with closing(self.connect()) as db:
            row = db.execute("""SELECT k.document_id,k.extraction_id,k.element_id,k.local_page,
                a.card_fingerprint,c.fingerprint FROM candidates k JOIN claims a ON a.claim_id=k.claim_id
                JOIN cards c ON c.note_id=a.note_id WHERE k.candidate_id=? AND k.claim_id=?""",
                (candidate_id, claim_id)).fetchone()
        if not row or row[4] != row[5] or row[3] != checked_page or checked_page < 1:
            raise ValueError("Candidate is missing, lacks a page, or card changed")
        pdf_hash = file_sha256(Path(pdf))
        if pdf_hash != row[0]:
            raise ValueError("Original PDF does not match the extracted document")
        with closing(read_only(source_db)) as src:
            found = src.execute("""SELECT 1 FROM elements e JOIN extractions x
                ON x.extraction_id=e.extraction_id WHERE e.element_id=? AND e.extraction_id=?
                AND x.document_id=?""", (row[2], row[1], row[0])).fetchone()
        if not found:
            raise ValueError("Source extraction changed; candidate is stale")
        review_id = digest(claim_id, candidate_id, stance, rationale, reviewer)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO reviews VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (review_id, claim_id, candidate_id, stance, pdf_hash, row[3], 1,
                        rationale.strip(), reviewer.strip(), now()))
        return review_id

    def decide(self, source_db: str | Path, claim_id: str, status: str, rationale: str, reviewer: str,
               proposed_edit: str = "") -> str:
        if status not in {"supported", "qualified", "contradicted", "insufficient"}:
            raise ValueError("Invalid disposition")
        if not rationale.strip() or not reviewer.strip():
            raise ValueError("Reviewer and rationale are required")
        with closing(self.connect()) as db, db:
            row = db.execute("""SELECT a.atomic,a.card_fingerprint,c.fingerprint FROM claims a
                JOIN cards c ON c.note_id=a.note_id WHERE a.claim_id=?""", (claim_id,)).fetchone()
            if not row or not row[0] or row[1] != row[2]:
                raise ValueError("Claim missing, undecomposed, or stale")
            evidence = self._current_reviews(source_db, db, claim_id)
            stances = {row[0] for row in evidence}
            required = {"supported": "supports", "qualified": "qualifies", "contradicted": "contradicts"}
            if status in required and required[status] not in stances:
                raise ValueError("Disposition requires a matching original-PDF review")
            if status == "insufficient" and not stances:
                raise ValueError("Insufficient requires at least one reviewed source")
            if status == "supported" and stances & {"qualifies", "contradicts"}:
                raise ValueError("Resolve conflicting evidence before calling the claim supported")
            review_ids = sorted(row[-1] for row in evidence)
            decided_at = now()
            disposition_id = digest(claim_id, status, rationale, reviewer, proposed_edit, decided_at, *review_ids)
            db.execute("INSERT OR IGNORE INTO dispositions VALUES (?,?,?,?,?,?,?)",
                       (disposition_id, claim_id, status, rationale.strip(), proposed_edit.strip(),
                        reviewer.strip(), decided_at))
            db.executemany("INSERT OR IGNORE INTO disposition_evidence VALUES (?,?)",
                           ((disposition_id, rid) for rid in review_ids))
            db.execute("UPDATE claims SET status=? WHERE claim_id=?", (status, claim_id))
            return disposition_id

    def current_evidence(self, source_db, db, claim_id):
        return [row[:-1] for row in self._current_reviews(source_db, db, claim_id)]

    def _current_reviews(self, source_db, db, claim_id):
        rows = db.execute("""SELECT r.stance,k.zotero_item_key,k.local_page,k.element_id,
            k.extraction_id,k.document_id,k.source_id,r.review_id FROM reviews r
            JOIN candidates k ON k.candidate_id=r.candidate_id WHERE r.claim_id=?""", (claim_id,))
        with closing(read_only(source_db)) as src:
            return [row for row in rows if src.execute("""SELECT 1 FROM elements e
                JOIN extractions x ON e.extraction_id=x.extraction_id
                JOIN source_documents sd ON sd.document_id=x.document_id
                JOIN sources s ON s.source_id=sd.source_id
                WHERE s.source_id=? AND x.document_id=? AND x.extraction_id=? AND e.element_id=?
                AND e.local_page=? AND s.zotero_item_key=? AND x.status='complete'""",
                (row[6], row[5], row[4], row[3], row[2], row[1])).fetchone()]

    def effective_status(self, source_db, db, claim_id, status):
        if status == "unreviewed":
            return status
        evidence = self._current_reviews(source_db, db, claim_id)
        decision = db.execute("""SELECT disposition_id FROM dispositions WHERE claim_id=?
            ORDER BY decided_at DESC,rowid DESC LIMIT 1""", (claim_id,)).fetchone()
        recorded = {row[0] for row in db.execute(
            "SELECT review_id FROM disposition_evidence WHERE disposition_id=?", decision or (None,))}
        if not recorded:
            recorded = {row[0] for row in db.execute(
                "SELECT review_id FROM reviews WHERE claim_id=?", (claim_id,))}
        if not recorded or not recorded.issubset({row[-1] for row in evidence}):
            return "stale"
        if status == "supported" and any(row[0] in {"qualifies", "contradicts"} for row in evidence):
            return "contested"
        return status

    def draft(self, source_db, title, objective, claim_ids):
        """Assemble a private, unpublished draft using reviewed paraphrases."""
        if not title.strip() or not objective.strip() or not claim_ids:
            raise ValueError("Title, objective and claims are required")
        with closing(self.connect()) as db:
            sections = []
            for claim_id in dict.fromkeys(claim_ids):
                claim = db.execute("""SELECT a.statement FROM claims a JOIN cards c ON c.note_id=a.note_id
                    WHERE a.claim_id=? AND a.status='supported' AND a.card_fingerprint=c.fingerprint""",
                    (claim_id,)).fetchone()
                evidence = self.current_evidence(source_db, db, claim_id)
                if (not claim or self.effective_status(source_db, db, claim_id, "supported") != "supported"
                        or not any(row[0] == "supports" for row in evidence)):
                    raise ValueError("Each draft claim needs current, unconflicted support")
                citations = sorted({(row[1], row[2]) for row in evidence if row[0] == "supports"})
                sources = ", ".join(f"Zotero {key}, local PDF p. {page}" for key, page in citations)
                sections.append(f"- Reviewed paraphrase · {claim[0]} ({sources})")
        return "\n\n".join([f"# {title}", f"Private draft — pending editorial review\n\nObjective · {objective}",
                               "\n".join(sections)]) + "\n"

    def summary(self) -> dict:
        with closing(self.connect()) as db:
            cards = db.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
            claims = db.execute("SELECT atomic,status,COUNT(*) FROM claims GROUP BY atomic,status").fetchall()
            stale = db.execute("""SELECT COUNT(*) FROM claims a JOIN cards c ON c.note_id=a.note_id
                WHERE a.card_fingerprint!=c.fingerprint""").fetchone()[0]
            return {"cards": cards, "claims": claims, "stale_claims": stale,
                    "candidates": db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0],
                    "original_pdf_reviews": db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]}
