"""One-source trial store with exact quotation anchors and local retention controls."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
from uuid import uuid4

from pypdf import PdfReader

from paideia_pilot.core import PilotError, Store


MAX_PDF_BYTES = 5_000_000
MAX_PAGES = 30


class TrialStore(Store):
    """Reuse the pilot's event and backup contract in a separate database."""

    def __init__(self, path: Path):
        super().__init__(path)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS trial_meta (
                    id INTEGER PRIMARY KEY CHECK(id=1), source_label TEXT NOT NULL,
                    source_key TEXT NOT NULL, imported_at TEXT NOT NULL,
                    delete_after TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trial_pages (
                    page_number INTEGER PRIMARY KEY, text TEXT NOT NULL,
                    text_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trial_object_pages (
                    object_id TEXT PRIMARY KEY REFERENCES objects(id),
                    page_number INTEGER NOT NULL REFERENCES trial_pages(page_number)
                );
                """
            )

    def metadata(self) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM trial_meta WHERE id=1").fetchone()
        return dict(row) if row else None

    def expired(self) -> bool:
        meta = self.metadata()
        return bool(meta and datetime.now(timezone.utc) >= datetime.fromisoformat(meta["delete_after"]))

    def import_authorized_pdf(self, pdf: bytes, source_label: str, source_key: str) -> dict:
        if self.metadata() is not None:
            raise PilotError("This trial already has one source")
        if not (pdf.startswith(b"%PDF-") and 0 < len(pdf) <= MAX_PDF_BYTES):
            raise PilotError("PDF is missing or exceeds the 5 MB trial limit")
        source_label = source_label.strip()
        source_key = source_key.strip()
        if not (1 <= len(source_label) <= 200 and 1 <= len(source_key) <= 80):
            raise PilotError("Source label or key is invalid")
        try:
            reader = PdfReader(BytesIO(pdf), strict=True)
            if reader.is_encrypted or not (1 <= len(reader.pages) <= MAX_PAGES):
                raise PilotError("Encrypted or oversized PDF is outside the trial")
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
        except PilotError:
            raise
        except Exception as exc:
            raise PilotError("Could not safely extract the selected PDF") from exc
        if sum(len(page) for page in pages) < 150:
            raise PilotError("Selected PDF has too little extractable text")
        document_id = sha256(pdf).hexdigest()
        extraction_text = "\n\f\n".join(pages)
        extraction_id = sha256((document_id + self.EXTRACTOR).encode()).hexdigest()
        source_id = str(uuid4())
        imported_at = datetime.now(timezone.utc)
        delete_after = imported_at + timedelta(days=30)
        with self._connect() as db:
            if db.execute("SELECT 1 FROM trial_meta WHERE id=1").fetchone():
                raise PilotError("This trial already has one source")
            db.execute("INSERT INTO sources VALUES (?,?,?)", (source_id, source_label, "authorized Zotero PDF copy"))
            db.execute("INSERT INTO documents VALUES (?,?,?,?)", (document_id, source_id, pdf, imported_at.isoformat()))
            db.execute(
                "INSERT INTO extractions VALUES (?,?,?,?,?,?)",
                (extraction_id, document_id, self.EXTRACTOR, extraction_text,
                 sha256(extraction_text.encode()).hexdigest(), imported_at.isoformat()),
            )
            db.executemany(
                "INSERT INTO trial_pages VALUES (?,?,?)",
                ((number, text, sha256(text.encode()).hexdigest()) for number, text in enumerate(pages, 1)),
            )
            db.execute(
                "INSERT INTO trial_meta VALUES (1,?,?,?,?)",
                (source_label, source_key, imported_at.isoformat(), delete_after.isoformat()),
            )
        return {"document_id": document_id, "pages": len(pages), "delete_after": delete_after.isoformat()}

    def pages(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT page_number,text,text_hash FROM trial_pages ORDER BY page_number").fetchall()
        return [dict(row) for row in rows]

    def add_question(self, data: dict) -> dict:
        if self.expired():
            raise PilotError("Trial retention date has passed")
        try:
            page_number = int(data["page_number"])
            quote = str(data["quote"]).strip()
            question = str(data["question"]).strip()
            answer = str(data["expected_answer"]).strip()
        except (KeyError, ValueError, TypeError) as exc:
            raise PilotError("Question fields are invalid") from exc
        if not (1 <= len(quote) <= 1200 and 1 <= len(question) <= 500 and 1 <= len(answer) <= 1000):
            raise PilotError("Question fields are empty or too long")
        with self._connect() as db:
            if db.execute("SELECT COUNT(*) FROM objects").fetchone()[0] >= 5:
                raise PilotError("This trial is limited to five questions")
            page = db.execute("SELECT text FROM trial_pages WHERE page_number=?", (page_number,)).fetchone()
            if page is None or quote not in page["text"]:
                raise PilotError("Quotation does not match the selected PDF page")
            extraction = db.execute("SELECT id FROM extractions LIMIT 1").fetchone()
            if extraction is None:
                raise PilotError("Import a source first")
            position = db.execute("SELECT COALESCE(MAX(position)+1,0) FROM objects").fetchone()[0]
            object_id = str(uuid4())
            db.execute(
                "INSERT INTO objects VALUES (?,?,?,?,?,?,?,?,?)",
                (object_id, extraction["id"], position, 1, quote, question, answer, "draft", "agent-drafted for owner review"),
            )
            db.execute("INSERT INTO trial_object_pages VALUES (?,?)", (object_id, page_number))
        return {"id": object_id, "position": position, "status": "draft"}

    def objects(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT o.id,o.position,o.version,o.quote,o.question,o.expected_answer,
                          o.status,o.origin,e.text_hash,e.extractor,d.id AS document_id,
                          p.page_number
                   FROM objects o JOIN extractions e ON e.id=o.extraction_id
                   JOIN documents d ON d.id=e.document_id
                   JOIN trial_object_pages p ON p.object_id=o.id ORDER BY o.position"""
            ).fetchall()
        return [dict(row) for row in rows]

    def approve(self, object_id: str) -> dict:
        if self.expired():
            raise PilotError("Trial retention date has passed")
        return super().approve(object_id)

    def record_attempt(self, data: dict) -> dict:
        if self.expired():
            raise PilotError("Trial retention date has passed")
        return super().record_attempt(data)

    def verify_backup(self, destination: Path) -> bool:
        destination = Path(destination)
        if not destination.is_file():
            return False
        with closing(sqlite3.connect(f"{destination.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return False
            meta = db.execute("SELECT * FROM trial_meta WHERE id=1").fetchone()
            counts = {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                      for name in ("sources", "documents", "objects", "attempts")}
            document = db.execute("SELECT id,bytes FROM documents LIMIT 1").fetchone()
            if document and sha256(document["bytes"]).hexdigest() != document["id"]:
                return False
        own_meta = self.metadata()
        own_counts = self.summary()
        with self._connect() as db:
            own_hash = db.execute("SELECT id FROM documents LIMIT 1").fetchone()
        return (dict(meta) if meta else None) == own_meta and counts == {
            key: own_counts[key] for key in counts
        } and (document["id"] if document else None) == (own_hash[0] if own_hash else None)


def delete_trial_files(directory: Path) -> list[str]:
    """Delete only known trial database and backup files from a fixed trial directory."""
    directory = Path(directory).resolve()
    expected = (Path.cwd() / "data" / "real_trial").resolve()
    if directory != expected:
        raise PilotError("Deletion is restricted to the repository trial directory")
    return _delete_known_files(directory)


def _delete_known_files(directory: Path) -> list[str]:
    """Remove only trial-owned files; preserve unrelated files in the directory."""
    removed = []
    for name in ("trial.sqlite", "trial.sqlite-wal", "trial.sqlite-shm", "backup.sqlite", "backup.sqlite-wal", "backup.sqlite-shm"):
        path = directory / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed
