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


AUTO_REVIEW_VERSION = 1
ROMAN = (("m", 1000), ("cm", 900), ("d", 500), ("cd", 400), ("c", 100), ("xc", 90),
         ("l", 50), ("xl", 40), ("x", 10), ("ix", 9), ("v", 5), ("iv", 4), ("i", 1))


def roman(number):
    out = ""
    for letters, value in ROMAN:
        while number >= value:
            out, number = out + letters, number - value
    return out


def roman_value(token):
    """Value of a canonical Roman numeral, or None."""
    lower, total, index = token.lower(), 0, 0
    for letters, value in ROMAN:
        while lower.startswith(letters, index):
            total, index = total + value, index + len(letters)
    return total if index == len(lower) and total and roman(total) == lower else None


def _best_offset(rows, values):
    """The page offset most pages confirm, with its confirmed pages; None on a tie or no support."""
    support = {}
    for row in rows:
        for offset in {value - row["pdf_page"] for value in values(row)}:
            support.setdefault(offset, []).append(row["pdf_page"])
    ranked = sorted(support.items(), key=lambda item: -len(item[1]))
    if not ranked or (len(ranked) > 1 and len(ranked[0][1]) == len(ranked[1][1])):
        return None, []
    offset, pages = ranked[0]
    return offset, [page for page in pages if page + offset >= 1]


def _run(rows, offset, confirmed, min_pages):
    """First and last confirmed page when the confirmed pages cover at least half of that span."""
    if offset is None or len(confirmed) < min_pages:
        return None
    first, last = min(confirmed), max(confirmed)
    return (first, last) if len(confirmed) * 2 >= last - first + 1 else None


def _outside_label(number, body, offset, front, roman_offset):
    """The folio a page outside the spans would carry if it continued the arabic count, or
    opened the Roman front matter; None when neither count reaches it."""
    if body and number + offset >= 1:
        return str(number + offset)
    if front and number == front[0] - 1 and number + roman_offset >= 1:
        return roman(number + roman_offset)
    return None


def auto_review(plan, pdf):
    """Accept folios only where one constant offset is confirmed in the margins; flag the rest.

    Arabic folios: the offset most pages confirm (a page confirms it when the expected
    number is among its margin candidates) must cover at least half of the span between
    the first and last confirming page. Inside that span a confirmed page is `margin`;
    a page with no margin number gets its number by sequence (`sequence`, as for
    full-page figures and chapter openings); a page showing other numbers but not the
    expected one is flagged. Before the span the same rule finds lower-case Roman front
    matter. Outside the spans a page with no margin number whose expected arabic number
    is 1 or more (an opening page, a page whose folio the text layer lost, back matter),
    or that sits just before the Roman span, is accepted only when the PDF's own label is
    the expected one (`embedded_label`), else flagged. Only a page the arabic count does
    not reach (expected number below 1) with a text layer and no margin number is
    `unprinted`, and only when the document has a readable arabic span at all. A page
    with no text layer, or with unexplained numbers, is flagged.
    Flagged pages keep status `pending` with a `suggested_label`, so `load_plan` refuses
    the plan until someone reviews them.
    """
    reader = check_pdf(pdf)
    if digest(pdf) != plan["document_sha256"] or len(reader.pages) != len(plan["pages"]):
        raise ValueError("Printed folio plan does not match the source PDF hash and page count")
    rows = plan["pages"]
    arabic = lambda row: [int(c) for c in row["margin_candidates"] if c.isascii() and c.isdecimal()]
    offset, confirmed = _best_offset(rows, arabic)
    body = _run(rows, offset, confirmed, 2)
    front_rows = [row for row in rows if body is None or row["pdf_page"] < body[0]]
    romans = lambda row: [v for c in row["margin_candidates"] if c.islower() and (v := roman_value(c))]
    roman_offset, roman_confirmed = _best_offset(front_rows, romans)
    front = _run(front_rows, roman_offset, roman_confirmed, 2)
    pending = []
    for row, page in zip(rows, reader.pages, strict=True):
        number = row["pdf_page"]
        candidates = row["margin_candidates"]
        has_text = bool((page.extract_text() or "").strip())
        if body and body[0] <= number <= body[1]:
            expected = str(number + offset)
            method = "margin" if expected in candidates else (None if candidates else "sequence")
        elif front and front[0] <= number <= front[1]:
            expected = roman(number + roman_offset)
            method = "roman_margin" if expected in candidates else (None if candidates else "roman_sequence")
        elif not candidates and (expected := _outside_label(number, body, offset, front, roman_offset)):
            method = "embedded_label" if row["embedded_label"] == expected else None
        else:
            expected = None
            method = "no_margin_folio" if body and has_text and not candidates else None
        row.pop("suggested_label", None)
        row["method"] = method or "needs_review"
        if method in ("no_margin_folio",):
            row["status"], row["printed_page_label"] = "unprinted", None
        elif method:
            row["status"], row["printed_page_label"] = "verified", expected
        else:
            row["status"], row["printed_page_label"] = "pending", None
            row["suggested_label"] = expected
            pending.append(number)
    embedded = [row["embedded_label"] for row in rows]
    labels = [row["printed_page_label"] or "" for row in rows if row["status"] != "pending"]
    agree = sum(row["embedded_label"] == (row["printed_page_label"] or "")
                for row in rows if row["status"] != "pending")
    plan["auto_review"] = {
        "rule_version": AUTO_REVIEW_VERSION, "arabic_offset": offset if body else None,
        "arabic_span": list(body) if body else None,
        "arabic_confirmed": sum(row["method"] == "margin" for row in rows),
        "roman_offset": roman_offset if front else None, "roman_span": list(front) if front else None,
        "sequence_pages": [row["pdf_page"] for row in rows if row["method"] in ("sequence", "roman_sequence")],
        "unprinted_pages": [row["pdf_page"] for row in rows if row["status"] == "unprinted"],
        "pending_pages": pending,
        "embedded_labels_agree": None if not any(embedded) else f"{agree}/{len(labels)}",
        "accepted": not pending,
    }
    return plan


def page_ranges(pages):
    """``[1, 2, 3, 7]`` as ``"1-3, 7"``."""
    spans = []
    for page in pages:
        if spans and page == spans[-1][1] + 1:
            spans[-1][1] = page
        else:
            spans.append([page, page])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans)


def auto_plan(pdf, name, folder):
    """Propose and auto-review the folio plan of one PDF, kept as ``folder/<name>.folios.json``.

    Runs before ingest so labelling needs no separate step (D-066). A plan already there for
    the same PDF is reused, so pages reviewed by hand in it stay reviewed. Returns the plan's
    path and its pending PDF pages; with none pending the plan can be used as it is.
    """
    pdf, path = Path(pdf), Path(folder) / f"{name}.folios.json"
    if path.exists():
        plan = json.loads(path.read_bytes().decode("utf-8-sig"))
        if not isinstance(plan, dict) or plan.get("document_sha256") != digest(pdf):
            raise ValueError(f"{path} is a folio plan for a different PDF; move it aside")
    else:
        plan = auto_review(propose(pdf), pdf)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
    return path, [row.get("pdf_page") for row in plan.get("pages", []) if row.get("status") == "pending"]


def review_needed(pending):
    """The message for plans that still have pending pages: ``{name: (path, pages)}``."""
    listing = "; ".join(f"{name}: PDF pages {page_ranges(pages)} in {path}" for name, (path, pages) in pending.items())
    return ("Printed folios need review before ingest. " + listing + ". In each plan, set those pages to "
            "\"verified\" with their printed_page_label (suggested_label is the guess) or to \"unprinted\", "
            "then run the same command again.")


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
    derived = copy_plan_path(output)
    with derived.open("x", encoding="utf-8") as sidecar:
        json.dump({"schema_version": 1, "document_sha256": digest(output),
                   "derived_from": {"document_sha256": plan.document, "plan_revision": plan.revision},
                   "pages": [{"pdf_page": page, "printed_page_label": label,
                              "status": "unprinted" if label is None else "verified"}
                             for page, label in enumerate(plan.labels, 1)]},
                  sidecar, ensure_ascii=False, indent=2)
    return {"pages": len(labels), "unprinted": labels.count(""), "folio_plan": str(derived)}


def labelled_target(pdf, folder):
    """Where a labelled copy goes: a `labelled` folder, keeping the file name Zotero shows."""
    return Path(folder).resolve() / "labelled" / Path(pdf).name


def copy_plan_path(output):
    """The reviewed folio plan of a labelled copy: same labels, keyed to the copy's own hash."""
    return output.with_name(output.stem + ".folios.json")


def labelled_source(pdf, plan_path, output, make=True):
    """A PDF whose page labels are the reviewed folios, with the folio plan that matches it.

    Returns the source itself when its labels already match, else the labelled copy at
    `output`, made now or reused when an earlier copy was made from this same plan.
    With make=False a copy that does not exist yet is not written: (None, None).
    """
    pdf, output = Path(pdf), Path(output)
    plan = load_plan(Path(plan_path))
    reader = check_pdf(pdf)
    verify_input(plan, pdf, len(reader.pages))
    if page_map.explicit_labels(reader) == [label or "" for label in plan.labels]:
        return pdf, Path(plan_path)
    derived = copy_plan_path(output)
    if output.exists():
        record = json.loads(derived.read_text(encoding="utf-8"))
        made = load_plan(derived)
        if (record.get("derived_from") != {"document_sha256": plan.document, "plan_revision": plan.revision}
                or made.labels != plan.labels):
            raise ValueError(f"{output} was labelled from a different folio plan; move it aside")
        verify_input(made, output, len(reader.pages))
        return output, derived
    if not make:
        return None, None
    output.parent.mkdir(parents=True, exist_ok=True)
    render_copy(pdf, plan, output)
    return output, derived


def add_commands(subparsers):
    prepare = subparsers.add_parser("plan-folios", help="Propose printed folios from PDF margins")
    prepare.add_argument("pdf", type=Path)
    prepare.add_argument("--out", type=Path, required=True)
    prepare.add_argument("--no-auto-review", action="store_true",
                         help="Leave every page pending instead of accepting margin-confirmed folios")
    copy = subparsers.add_parser("label-pdf-copy", help="Create a PDF copy with reviewed navigation labels")
    copy.add_argument("pdf", type=Path)
    copy.add_argument("--folio-plan", type=Path, required=True)
    copy.add_argument("--out", type=Path, required=True)


def run_command(args):
    page_map.check_private_path(args.out)
    if args.command == "plan-folios":
        plan = propose(args.pdf)
        if not args.no_auto_review:
            auto_review(plan, args.pdf)
        page_map.private_json(args.out, plan)
        return {"pages": len(plan["pages"]), "candidates": sum(bool(p["margin_candidates"]) for p in plan["pages"]),
                **({"pending_pages": plan["auto_review"]["pending_pages"],
                    "accepted": plan["auto_review"]["accepted"]} if "auto_review" in plan else {})}
    return render_copy(args.pdf, load_plan(args.folio_plan), args.out)
