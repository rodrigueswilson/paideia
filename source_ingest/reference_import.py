"""Review-gated, metadata-only Zotero reference import through the Zotero Web API.

Under D-037 bibliographic references (no files) are written with the owner's
Web API key, so no local Zotero dialog is needed. PDFs stay on the local
loopback route in ``paper_import`` (D-020 forbids uploading private PDFs to
the Web API). Every write is planned, duplicate-checked, approved, rechecked
and read back; the key is read at runtime and never stored in a manifest.
"""

import argparse
import hashlib
import json
import re
import secrets
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from book_chapters.pipeline import KEY_ALPHABET, normalized
from scholarly_discovery.pipeline import read_secret

WEB_API = "https://api.zotero.org"
KEY_NAME = "ZOTERO_WEB_API_KEY"
TYPES = ("journalArticle", "book", "bookSection", "report", "case")
# Official government hosts whose report URL may identify a report with no DOI, ISBN or OCLC (D-039).
GOV_HOSTS = (".gov", ".gov.au", ".gc.ca", ".govt.nz", ".gov.uk")
CASE_FIELDS = ("caseName", "dateDecided", "court", "reporter", "reporterVolume", "firstPage")
SKIP_TYPES = ("attachment", "note", "annotation")


class ZoteroWeb:
    """Minimal Zotero Web API v3 client for the owner's personal library."""

    def __init__(self, api_key, base=WEB_API):
        if not api_key:
            raise ValueError(f"{KEY_NAME} is not configured")
        self.base = base.rstrip("/")
        self._key = api_key
        self.user_id = None

    def request(self, path, method="GET", body=None, headers=None, allow_404=False):
        if self.user_id is not None:
            path = path.replace("/users/0/", f"/users/{self.user_id}/", 1)
        req_headers = {"Zotero-API-Key": self._key, "Zotero-API-Version": "3", **(headers or {})}
        request = Request(self.base + path, data=body, method=method, headers=req_headers)
        try:
            with urlopen(request, timeout=60) as response:
                raw = response.read()
                return response.status, (json.loads(raw) if raw else None), response.headers
        except HTTPError as error:
            if allow_404 and error.code == 404:
                return 404, None, error.headers
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Zotero Web API {method} returned HTTP {error.code}: {detail}") from None

    def connect(self):
        info = self.request("/keys/current")[1]
        if not info.get("access", {}).get("user", {}).get("write"):
            raise PermissionError("The Zotero Web API key lacks personal-library write access")
        self.user_id = info["userID"]

    @property
    def server_id(self):
        return f"web:{self.user_id}"

    def item(self, key):
        return self.request(f"/users/0/items/{key}", allow_404=True)[1]

    def create(self, records):
        token = secrets.token_hex(16)
        result = self.request("/users/0/items", "POST",
                              json.dumps(records, ensure_ascii=False).encode(),
                              {"Content-Type": "application/json", "Zotero-Write-Token": token})[1]
        if result.get("failed") or len(result.get("success", {})) + len(result.get("unchanged", {})) != len(records):
            raise RuntimeError(f"Zotero item creation failed: {result.get('failed')}")


def _digits(value):
    return re.sub(r"[^0-9X]", "", (value or "").upper())


def _isbns(value):
    return {_digits(part) for part in re.split(r"[\s,;]+", value or "") if len(_digits(part)) in (10, 13)}


def _doi(value):
    return (value or "").strip().lower().removeprefix("https://doi.org/")


def _edition(value):
    return re.sub(r"\D", "", value or "")


def _extra(record, label):
    match = re.search(rf"^{label}:\s*(\S+)", record.get("extra", ""), re.M | re.I)
    return match.group(1) if match else ""


def title_of(record):
    return record.get("title") or record.get("caseName") or ""


def official(record):
    """A court case's reporter citation, or a government report's official URL (D-039)."""
    if record.get("itemType") == "case" and all(record.get(f) for f in ("reporterVolume", "reporter", "firstPage")):
        cite = f"{record['reporterVolume']} {record['reporter']} {record['firstPage']}"
        return "cite:" + re.sub(r"[\s.]", "", cite).lower()
    match = re.match(r"https://([^/?#]+)(/[^?#]*)?", record.get("url") or "")
    if record.get("itemType") == "report" and match and match.group(1).lower().endswith(GOV_HOSTS):
        return "url:" + (match.group(1) + (match.group(2) or "")).lower().rstrip("/")
    return ""


def identifier(record):
    """DOI (journal article or extra field), ISBN, OCLC number in extra, or official id; one is required.

    OCLC (D-038) is for book or chapter records with no DOI or ISBN, typically
    older volumes. It is written in ``extra`` as ``OCLC: <digits>``. The official
    id (D-039) is a case's reporter citation or a government report's https URL.
    """
    oclc = _extra(record, "OCLC")
    return (_doi(record.get("DOI") or _extra(record, "DOI")), _isbns(record.get("ISBN")),
            oclc if oclc.isdigit() else "", official(record))


def validate(record):
    if record.get("itemType") not in TYPES:
        raise ValueError(f"Unsupported item type: {record.get('itemType')}")
    if record["itemType"] == "case":
        if any(not record.get(key) for key in CASE_FIELDS) or "title" in record:
            raise ValueError("A case needs caseName, dateDecided, court, reporter, reporterVolume and firstPage")
    elif any(not record.get(key) for key in ("title", "date", "creators")):
        raise ValueError("Title, date and creators are required")
    # A person has lastName (and usually firstName); an organisation uses Zotero's single-field "name".
    if any(not (c.get("lastName") or c.get("name")) or not c.get("creatorType")
           or (c.get("name") and (c.get("lastName") or c.get("firstName"))) for c in record.get("creators", [])):
        raise ValueError("Each creator needs creatorType and either lastName or a single-field name")
    if "DOI" in record and record["itemType"] != "journalArticle":
        raise ValueError("Store a non-article DOI in extra as 'DOI: ...'")
    if "key" in record or "version" in record:
        raise ValueError("Keys are assigned by the planner")
    if _extra(record, "OCLC") and not identifier(record)[2]:
        raise ValueError("An OCLC number in extra must be digits only")
    if identifier(record)[2] and record["itemType"] not in ("book", "bookSection"):
        raise ValueError("OCLC identifies a book; use it only for book or bookSection")
    if record["itemType"] == "report" and official(record) and not record.get("institution"):
        raise ValueError("A report identified by its official URL needs its institution")
    if not any(identifier(record)):
        raise ValueError(f"A verified DOI, ISBN, OCLC number or official id is required: {title_of(record)}")
    return record


def is_duplicate(existing, record):
    """Same identifier, or same title and type without a differing edition."""
    if existing.get("itemType") in SKIP_TYPES:
        return False
    doi, isbns, oclc, ident = identifier(record)
    old_doi, old_isbns, old_oclc, old_ident = identifier(existing)
    if (doi and doi == old_doi) or (isbns & old_isbns) or (ident and ident == old_ident):
        return True
    # A chapter's OCLC names its whole volume, so it marks a duplicate only between books.
    if oclc and oclc == old_oclc and record["itemType"] == existing.get("itemType") == "book":
        return True
    if normalized(title_of(existing)) != normalized(title_of(record)):
        return False
    if existing.get("itemType") != record["itemType"]:
        return False
    old_ed, new_ed = _edition(existing.get("edition")), _edition(record.get("edition"))
    return not (old_ed and new_ed and old_ed != new_ed)


def find_existing(client, record):
    doi, isbns, oclc, _ = identifier(record)
    queries = ([(title_of(record), "titleCreatorYear")] +
               [(q, "everything") for q in [doi, *isbns, oclc, record.get("url", "") if official(record) else ""] if q])
    found = {}
    for q, mode in queries:
        rows = client.request("/users/0/items?" + urlencode({"q": q, "qmode": mode, "limit": 100}))[1]
        if len(rows) == 100:
            raise ValueError("Zotero search limit reached; review duplicates manually")
        for item in rows:
            if is_duplicate(item.get("data", {}), record):
                found[item["key"]] = title_of(item["data"])
    return found


def _hash(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _new_key(client, taken):
    while True:
        key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(8))
        if key not in taken and client.item(key) is None:
            return key


def plan(records, client):
    client.connect()
    entries, taken = [], set()
    for record in records:
        validate(record)
        existing = find_existing(client, record)
        key = None if existing else _new_key(client, taken)
        taken.add(key)
        entries.append({"record": record, "record_sha256": _hash(record),
                        "existing": existing, "planned_key": key})
    return {"schema_version": 1, "approved": False, "zotero_server_id": client.server_id,
            "entries": entries}


def apply(manifest_path, client, commit=False):
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported reference manifest")
    client.connect()
    if client.server_id != manifest["zotero_server_id"]:
        raise ValueError("Zotero library changed since planning")
    pending, summary = [], []
    for entry in manifest["entries"]:
        record = validate(entry["record"])
        if _hash(record) != entry["record_sha256"]:
            raise ValueError(f"Record changed since planning: {title_of(record)}")
        if entry.get("resolved_key"):
            summary.append({"title": title_of(record), "status": "already_written", "key": entry["resolved_key"]})
            continue
        existing = find_existing(client, record)
        if existing:
            summary.append({"title": title_of(record), "status": "duplicate_skipped", "existing": existing})
            continue
        if client.item(entry["planned_key"]) is not None:
            raise ValueError(f"Planned key is already used: {entry['planned_key']}")
        pending.append(entry)
        summary.append({"title": title_of(record), "status": "will_create", "key": entry["planned_key"]})
    if not commit or not pending:
        return summary
    if manifest.get("approved") is not True:
        raise ValueError("Manifest must be reviewed and approved before commit")
    # version 0 makes Zotero refuse the write if the planned key already exists.
    client.create([{"key": e["planned_key"], "version": 0, **e["record"]} for e in pending])
    for entry in pending:
        item = client.item(entry["planned_key"])
        data = (item or {}).get("data", {})
        if (not item or title_of(data) != title_of(entry["record"]) or
                identifier(data) != identifier(entry["record"])):
            raise RuntimeError(f"Readback failed for {title_of(entry['record'])}")
        entry["resolved_key"] = entry["planned_key"]
        entry["resolved_version"] = item.get("version")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in summary:
        if row["status"] == "will_create":
            row["status"] = "created_verified"
    return summary


def main():
    parser = argparse.ArgumentParser(description="Plan or apply reviewed Zotero references (no files)")
    parser.add_argument("--env-file", type=Path, help="Ignored local file holding ZOTERO_WEB_API_KEY")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("plan")
    prep.add_argument("--records", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    run = sub.add_parser("apply")
    run.add_argument("manifest", type=Path)
    run.add_argument("--commit", action="store_true")
    args = parser.parse_args()
    client = ZoteroWeb(read_secret(KEY_NAME, args.env_file))
    if args.command == "plan":
        if args.out.exists():
            parser.error("Manifest already exists")
        records = json.loads(args.records.read_text(encoding="utf-8"))
        manifest = plan(records, client)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps([{"title": title_of(e["record"]), "existing": e["existing"]}
                          for e in manifest["entries"]], ensure_ascii=False, indent=1))
    else:
        print(json.dumps(apply(args.manifest, client, commit=args.commit), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
