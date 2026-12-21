"""Extraction records: run the pinned local Docling, or import a saved Docling JSON export.

Conversion reuses ``source_ingest.pipeline`` exactly: its ``OPTIONS`` (no OCR,
no remote services, no external plugins), its offline converter and its
extraction ID formula, so an extraction here has the same ID as the same PDF
ingested by ``source_ingest``. The Docling export is stored compressed so the
structure stage can be re-run without converting again.
"""

from __future__ import annotations

from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import re
import time
import zlib

from book_chapters.pipeline import digest
from source_ingest.pipeline import OPTIONS, docling_converter

from .offline import NetworkBlocked, no_network, peak_memory_bytes
from .store import canonical, now, stable_id

STAGE = "convert"
VERSION = "2"
CONSTRAINTS = Path(__file__).resolve().parents[1] / "constraints-docling.txt"


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_versions(root: str = "docling") -> dict[str, str]:
    """Installed versions of ``root`` and everything it requires, extras included, for this platform."""
    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    environment = default_environment()
    found, extras_done, todo = {}, set(), [(root, frozenset())]
    while todo:
        name, extras = todo.pop()
        key = _key(name)
        if (key, extras) in extras_done:
            continue
        extras_done.add((key, extras))
        try:
            distribution = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        found[key] = distribution.version
        for text in distribution.requires or []:
            requirement = Requirement(text)
            if requirement.marker and not any(requirement.marker.evaluate({**environment, "extra": extra})
                                              for extra in ("", *extras)):
                continue
            todo.append((requirement.name, frozenset(requirement.extras)))
    return dict(sorted(found.items()))


def pinned_dependencies(path: Path = CONSTRAINTS) -> dict[str, str]:
    pins = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, version = line.split("==", 1)
            pins[_key(name)] = version.strip()
    return pins


def dependency_drift(installed: dict[str, str], pins: dict[str, str]) -> dict[str, list]:
    """Packages in the installed closure that are missing from the pins or pinned to another version."""
    return {name: [version, pins.get(name)] for name, version in installed.items() if pins.get(name) != version}


# The one place the pinned Docling version is written down is constraints-docling.txt, so an
# approved upgrade replaces that file (and the matching line in requirements-docling.txt) only.
PINNED_DOCLING = pinned_dependencies()["docling"]


def constraints_text(installed: dict[str, str], *, captured: str) -> str:
    """A constraints file for ``installed`` (from ``dependency_versions``), with a provenance header."""
    import platform
    import sys

    header = [
        f"# Resolved dependency set for extraction with Docling {installed.get('docling', 'unknown')}.",
        "# Docling's own pin does not fix its dependencies, and other versions of them can change",
        "# extraction structure (DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md, Finding 2).",
        "# Written by `python -m corpus check-dependencies --write`; review it before use.",
        f"# Captured {captured} with Python {platform.python_version()} on {sys.platform}.",
    ]
    return "\n".join(header + [f"{name}=={version}" for name, version in sorted(installed.items())]) + "\n"


def write_constraints(path: Path, installed: dict[str, str], *, captured: str) -> Path:
    """Write a new constraints file; an existing file is never replaced."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(constraints_text(installed, captured=captured))
    return path


def docling_version(trial_version: str | None = None) -> str:
    """Return the installed Docling version if it is the pinned one, or the named trial candidate.

    ``trial_version`` exists only for the upgrade trial
    (``DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md``): it must equal the installed
    version exactly, and the run records it, so no other version is accepted silently.
    """
    version = importlib.metadata.version("docling")
    if version == PINNED_DOCLING or (trial_version is not None and version == trial_version):
        return version
    raise ValueError(f"Unreviewed Docling version: {version}")


def extraction_for_conversion(document_id: str, version: str, settings: dict) -> str:
    return stable_id(document_id, "docling", version, json.dumps(settings, sort_keys=True))


def extraction_for_import(document_id: str, json_sha256: str) -> str:
    return stable_id(document_id, "docling-json", json_sha256)


def _store(db, extraction_id, document_id, origin, settings, version, payload: bytes, dependencies=None):
    db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                  docling_version, docling_json_sha256, docling_json, created_at, dependencies_json)
                  VALUES (?,?,?,?,?,?,?,?,?,?)
                  ON CONFLICT(extraction_id) DO NOTHING""",
               (extraction_id, document_id, "docling", origin, canonical(settings), version,
                sha256(payload).hexdigest(), zlib.compress(payload, 9), now(),
                canonical(dependencies) if dependencies is not None else None))


def convert(db, path: Path, document_id: str, *, converter=None, trial_version=None) -> tuple[str, bool, dict]:
    """Convert with Docling unless this exact extraction is already stored.

    Returns (extraction ID, converted, measurements). Model loading and conversion
    run inside ``offline.no_network()``. The caller owns the transaction.

    The installed dependency closure is recorded with the extraction. A real
    pinned conversion (no injected converter, no trial version) is refused when
    that closure differs from ``constraints-docling.txt``, because the extraction
    ID names only the Docling version and settings (upgrade trial, Finding 2).
    """
    version = docling_version(trial_version)
    settings = dict(OPTIONS)
    if converter is None:
        from source_ingest import ligatures

        if any(row["status"] == "wrong" for row in ligatures.scan(path)):
            raise ValueError("A font of this PDF maps ligature glyphs to their last letter only (D-072); ingest it "
                             "with source_ingest, which reads a repaired copy, then build from the ingest store")
    extraction_id = extraction_for_conversion(document_id, version, settings)
    if db.execute("SELECT 1 FROM extractions WHERE extraction_id=?", (extraction_id,)).fetchone():
        return extraction_id, False, {}
    dependencies = dependency_versions()
    if converter is None and trial_version is None:
        drift = dependency_drift(dependencies, pinned_dependencies())
        if drift:
            shown = ", ".join(f"{name} {found} (pinned {pinned})" for name, (found, pinned) in list(drift.items())[:5])
            raise ValueError(f"Docling dependencies differ from constraints-docling.txt: {shown}"
                             + (f" and {len(drift) - 5} more" if len(drift) > 5 else ""))
    started = time.perf_counter()
    with no_network() as attempts:
        result = (converter or docling_converter(settings)).convert(str(path))
    seconds = time.perf_counter() - started
    if attempts:
        raise NetworkBlocked(f"Conversion attempted {len(attempts)} network connections")
    if getattr(result.status, "value", result.status) != "success":
        raise RuntimeError(f"Docling did not complete: {result.status}")
    if digest(path) != document_id:
        raise ValueError("Source PDF changed during conversion")
    payload = json.dumps(result.document.export_to_dict(), ensure_ascii=False, sort_keys=True).encode()
    _store(db, extraction_id, document_id, "converted", settings, version, payload, dependencies)
    return extraction_id, True, {"docling_version": version, "conversion_seconds": round(seconds, 3),
                                 "peak_memory_bytes": peak_memory_bytes(), "network_attempts": 0,
                                 "dependencies_sha256": sha256(canonical(dependencies).encode()).hexdigest()}


def import_json(db, json_path: Path, document_id: str) -> str:
    """Register a saved Docling export (``export_to_dict`` JSON) for an already-hashed PDF."""
    payload = Path(json_path).read_bytes()
    json.loads(payload)  # must be JSON; DoclingDocument validation happens in the structure stage
    extraction_id = extraction_for_import(document_id, sha256(payload).hexdigest())
    _store(db, extraction_id, document_id, "imported_json", {"imported": True}, None, payload)
    return extraction_id


def import_ingest_export(db, source_db, extraction_id: str) -> str:
    """Copy a Docling export saved by ``source_ingest`` (table ``docling_exports``), keeping its ID.

    The extraction ID, engine settings and Docling version are taken from the
    ingest store unchanged, so both stores name the same extraction.
    """
    row = source_db.execute("""SELECT e.document_id, e.engine, e.settings_json, e.docling_version,
                                      x.export_sha256, x.export_zlib
                               FROM extractions e JOIN docling_exports x USING(extraction_id)
                               WHERE e.extraction_id=?""", (extraction_id,)).fetchone()
    if row is None:
        raise ValueError("The ingest store has no saved Docling export for this extraction")
    document_id, engine, settings_json, version, export_sha, compressed = row
    payload = zlib.decompress(compressed)
    if sha256(payload).hexdigest() != export_sha:
        raise ValueError("Saved Docling export does not match its hash")
    if engine != "docling" or extraction_id != stable_id(document_id, "docling", version, settings_json):
        raise ValueError("Ingest extraction ID does not follow the shared formula")
    db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                  docling_version, docling_json_sha256, docling_json, created_at)
                  VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(extraction_id) DO NOTHING""",
               (extraction_id, document_id, "docling", "ingest_export", settings_json, version,
                export_sha, compressed, now()))
    return extraction_id


def ingest_stage_function(source_db, extraction_id: str):
    def run(db, document_id, params):
        import_ingest_export(db, source_db, extraction_id)
        return {"extraction_id": extraction_id, "converted": False, "output_hash": current_hash(db, document_id)}

    return run


def current_hash(db, document_id: str) -> str:
    from .store import hash_value
    return hash_value([list(row) for row in db.execute(
        """SELECT extraction_id, docling_json_sha256 FROM extractions WHERE document_id=?
           ORDER BY extraction_id""", (document_id,))])


def stage_function(path: Path, *, docling_json: Path | None = None, converter=None, trial_version=None):
    """Return the convert (or import) stage bound to one verified PDF; paths are not recorded."""

    def run(db, document_id, params):
        measured = {}
        if docling_json is not None:
            extraction_id, converted = import_json(db, docling_json, document_id), False
        else:
            extraction_id, converted, measured = convert(db, path, document_id, converter=converter,
                                                         trial_version=trial_version)
        return {"extraction_id": extraction_id, "converted": converted, **measured,
                "output_hash": current_hash(db, document_id)}

    return run


def load_document(db, extraction_id: str):
    """Rebuild the DoclingDocument from its stored export (requires docling-core)."""
    from docling_core.types.doc import DoclingDocument

    row = db.execute("SELECT docling_json, docling_json_sha256 FROM extractions WHERE extraction_id=?",
                     (extraction_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown extraction")
    payload = zlib.decompress(row["docling_json"])
    if sha256(payload).hexdigest() != row["docling_json_sha256"]:
        raise ValueError("Stored Docling export does not match its hash")
    return DoclingDocument.model_validate_json(payload)


def time_conversions(path: Path, *, runs: int = 3, trial_version=None) -> dict:
    """Convert one PDF ``runs`` times without storing anything; report time and peak memory.

    One converter is reused, so the first run includes model loading. Every run is guarded.
    """
    version = docling_version(trial_version)
    settings = dict(OPTIONS)
    timings = []
    with no_network() as attempts:
        converter = docling_converter(settings)
        for _ in range(max(1, int(runs))):
            started = time.perf_counter()
            result = converter.convert(str(path))
            timings.append(round(time.perf_counter() - started, 3))
            if getattr(result.status, "value", result.status) != "success":
                raise RuntimeError(f"Docling did not complete: {result.status}")
    pages = len(result.document.pages)
    return {"docling_version": version, "pages": pages, "seconds": timings,
            "seconds_per_page_after_first": (round(sorted(timings[1:])[len(timings[1:]) // 2] / pages, 3)
                                             if len(timings) > 1 and pages else None),
            "peak_memory_bytes": peak_memory_bytes(), "network_attempts": len(attempts)}
