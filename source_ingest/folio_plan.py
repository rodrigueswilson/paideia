"""Propose and verify printed folios before PDF intake."""

from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copyfileobj
from tempfile import TemporaryFile
from typing import NamedTuple

from pypdf import PdfReader, PdfWriter

from book_chapters.pipeline import check_pdf, digest
from . import page_map


PAGE_TOKEN = re.compile(r"(?:[0-9]{1,6}|[IVXLCDMivxlcdm]{1,10}|[A-Za-z]{1,6}[-–][0-9]{1,6})")
HASH = re.compile(r"[a-f0-9]{64}")


class Folios(NamedTuple):
    document: str
    revision: str
    labels: tuple[str | None, ...]


def margin_candidates(page):
    """Return possible printed folios for review, without inferring missing ones."""
    if page.rotation:
        return []
    box = page.cropbox
    left, bottom, right, top = map(float, (box.left, box.bottom, box.right, box.top))
    height = top - bottom
    candidates = set()

    def visit(text, user, text_matrix, *_):
        x, y = text_matrix[4:6]
        x, y = x * user[0] + y * user[2] + user[4], x * user[1] + y * user[3] + user[5]
        if (left <= x <= right and bottom <= y <= top
                and (y <= bottom + .10 * height or y >= top - .12 * height)):
            candidates.update(token for line in text.splitlines()
                              if (token := line.strip()) and PAGE_TOKEN.fullmatch(token))

    page.extract_text(visitor_text=visit)
    return sorted(candidates)


def propose(pdf):
    reader = check_pdf(pdf)
    fingerprint = digest(pdf)
    embedded = page_map.explicit_labels(reader)
    rows = []
    for ordinal, page in enumerate(reader.pages, 1):
        candidates = margin_candidates(page)
        rows.append({"pdf_page": ordinal, "embedded_label": embedded[ordinal - 1] if embedded else None,
                     "margin_candidates": candidates,
                     "printed_page_label": candidates[0] if len(candidates) == 1 else None,
                     "status": "pending"})
    if digest(pdf) != fingerprint:
        raise ValueError("Source PDF changed while detecting folios")
    return {"schema_version": 1, "document_sha256": fingerprint, "pages": rows}


def load_plan(path):
    raw = path.read_bytes()
    plan = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(plan, dict):
        raise ValueError("Invalid printed folio plan")
    document = plan.get("document_sha256", "")
    rows = plan.get("pages")
    if (plan.get("schema_version") != 1 or not isinstance(document, str)
            or not HASH.fullmatch(document) or not isinstance(rows, list) or not rows):
        raise ValueError("Invalid printed folio plan")
    labels = []
    for ordinal, row in enumerate(rows, 1):
        if not isinstance(row, dict) or type(row.get("pdf_page")) is not int or row["pdf_page"] != ordinal:
            raise ValueError("Printed folio plan must enumerate every PDF page in order")
        status, label = row.get("status"), row.get("printed_page_label")
        if status == "unprinted" and label is None:
            labels.append(None)
        elif (status == "verified" and isinstance(label, str) and label and label == label.strip()
              and len(label) <= 80 and not any(ord(c) < 32 or ord(c) == 127 for c in label)):
            labels.append(label)
        else:
            raise ValueError(f"PDF page {ordinal} needs a verified printed label or an unprinted decision")
    return Folios(document, sha256(raw).hexdigest(), tuple(labels))


def load_plans(paths):
    plans = {}
    for path in paths:
        plan = load_plan(path)
        if plan.document in plans:
            raise ValueError("Provide at most one folio plan per PDF")
        plans[plan.document] = plan
    return plans


def verify_input(plan, pdf, pages):
    if digest(pdf) != plan.document or len(plan.labels) != pages:
        raise ValueError("Printed folio plan does not match the source PDF hash and page count")


def render_copy(pdf, plan, output):
    """Write reviewed logical PDF labels to a new local copy, preserving original pages."""
    reader = check_pdf(pdf)
    verify_input(plan, pdf, len(reader.pages))
    if output.resolve() == pdf.resolve() or output.suffix.lower() != ".pdf":
        raise ValueError("Choose a different .pdf output file")
    if reader.root_object.get("/Perms") or any(
        field.get("/FT") == "/Sig" for field in (reader.get_fields() or {}).values()
    ):
        raise ValueError("Use the intake folio plan for signed PDFs")
    writer = PdfWriter(clone_from=reader)
    labels = [label or "" for label in plan.labels]
    for index, label in enumerate(labels):
        writer.set_page_label(index, index, prefix=label)
    with TemporaryFile() as stream:
        writer.write(stream)
        stream.seek(0)
        copied = PdfReader(stream, strict=True)
        if copied.page_labels != labels or len(copied.pages) != len(reader.pages):
            raise ValueError("Written PDF page labels did not verify")
        if any(page_map.page_stream(a) != page_map.page_stream(b)
               or a.extract_text() != b.extract_text()
               for a, b in zip(reader.pages, copied.pages, strict=True)):
            raise ValueError("Page contents changed while setting PDF labels")
        verify_input(plan, pdf, len(reader.pages))
        stream.seek(0)
        with output.open("xb") as destination:
            copyfileobj(stream, destination)
    return {"pages": len(labels), "unprinted": labels.count("")}


def add_commands(subparsers):
    prepare = subparsers.add_parser("plan-folios", help="Propose printed folios from PDF margins")
    prepare.add_argument("pdf", type=Path)
    prepare.add_argument("--out", type=Path, required=True)
    copy = subparsers.add_parser("label-pdf-copy", help="Create a PDF copy with reviewed navigation labels")
    copy.add_argument("pdf", type=Path)
    copy.add_argument("--folio-plan", type=Path, required=True)
    copy.add_argument("--out", type=Path, required=True)


def run_command(args):
    page_map.check_private_path(args.out)
    if args.command == "plan-folios":
        plan = propose(args.pdf)
        page_map.private_json(args.out, plan)
        return {"pages": len(plan["pages"]), "candidates": sum(bool(p["margin_candidates"]) for p in plan["pages"])}
    return render_copy(args.pdf, load_plan(args.folio_plan), args.out)
