"""Make a private study packet from explicitly reviewed chapter claims."""

import argparse
import html
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

from pypdf import PdfReader

from .pipeline import digest
from source_ingest.page_map import explicit_labels, printed_value, reviewed_ordinals, stored_coordinates


def normalized(text):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("’‘–—", "''--"))
    text = re.sub(r"(?<=\w)-[ \t]*\r?\n\s*(?=\w)", "", text)
    return " ".join(text.casefold().split())


def build(args):
    data_root = Path(__file__).resolve().parents[1] / "data"
    if not all(p.resolve().is_relative_to(data_root) for p in (args.review, args.out, args.book, args.intake)):
        raise ValueError("Keep reviewed claims and evidence under ignored data")
    output = args.out.resolve()
    html_path = output.with_suffix(".html")
    if output.exists() or html_path.exists() or output.suffix != ".json":
        raise ValueError("Choose a new .json output path")
    book = json.loads(args.book.read_text(encoding="utf-8"))
    intake = json.loads(args.intake.read_text(encoding="utf-8"))
    if not intake.get("approved_local_only") or len(intake["sources"]) != 1:
        raise ValueError("An approved individual chapter intake is required")
    source = intake["sources"][0]
    pdf_path = Path(book["source_pdf"]).resolve(strict=True)
    if (digest(pdf_path) != book["source_sha256"]
            or digest(Path(source["source_pdf"])) != source["source_sha256"]
            or source["original_book_item_key"] != book["zotero_book_key"]):
        raise ValueError("PDF identity does not match the reviewed manifests")
    pdf = PdfReader(pdf_path)
    labels = explicit_labels(pdf)
    review = json.loads(args.review.read_text(encoding="utf-8"))
    pages = {}
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT 1 FROM extractions WHERE extraction_id=? AND document_id=? AND status='complete'",
                      (args.extraction, source["source_sha256"])).fetchone() is None:
            raise ValueError("No matching completed extraction")
        identity = source["zotero_library_id"], source["zotero_item_key"], source["source_sha256"]
        indexed = stored_coordinates(db, *identity)
        reviewed_folios = reviewed_ordinals(db, *identity)
        for element, page, content in db.execute(
                "SELECT element_id, local_page, content FROM elements WHERE extraction_id=? AND kind='text'",
                (args.extraction,)):
            if content:
                pages.setdefault(page, []).append((element, normalized(content)))

    def locator(parent_page, phrase):
        local_page = parent_page - source["original_pdf_start"] + 1
        if local_page not in pages or not 1 <= parent_page <= len(pdf.pages):
            raise ValueError(f"Invalid page mapping at original PDF page {parent_page}")
        printed = printed_value(labels[parent_page - 1]) if labels is not None else None
        if labels is None and source.get("printed_page_start") is not None:
            printed = source["printed_page_start"] + local_page - 1
        if local_page in reviewed_folios:
            printed = indexed[local_page]["printed_page"]
        if indexed and indexed.get(local_page) != {"chapter_pdf_page": local_page,
                                                   "book_pdf_page": parent_page, "printed_page": printed}:
            raise ValueError(f"Stored page map differs at original PDF page {parent_page}")
        # Extract the page again only from the verified parent PDF.
        raw_page = pdf.pages[parent_page - 1].extract_text() or ""
        anchor = normalized(phrase)
        matches = [element for element, text in pages[local_page] if anchor in text]
        if not anchor or anchor not in normalized(raw_page) or len(matches) != 1:
            raise ValueError(f"Evidence phrase has no unique locator on original PDF page {parent_page}: {phrase}")
        return {"book_pdf_page": parent_page, "chapter_pdf_page": local_page, "printed_page": printed,
                "element": matches[0], "anchor": phrase}

    claims, ids = [], set()
    for claim in review["claims"]:
        if (claim["id"] in ids or not all(claim[key].strip() for key in ("claim", "topic", "kind", "review_note"))
                or not claim["anchors"]):
            raise ValueError("Claims require distinct IDs, wording, a topic, a decision rationale, and evidence")
        ids.add(claim["id"])
        entry = {key: value for key, value in claim.items() if key != "anchors"}
        entry["status"] = "supported_by_original_chapter"
        entry["evidence"] = [locator(page, phrase) for page, phrase in claim["anchors"]]
        evidence_pages = {ref["book_pdf_page"] for ref in entry["evidence"]}
        for citation in claim.get("references", []):
            if not any(normalized(citation) in normalized(pdf.pages[p - 1].extract_text() or "") for p in evidence_pages):
                raise ValueError(f"Named reference missing on the checked pages: {citation}")
        claims.append(entry)
    prompts = review["recall"]
    if any(not set(prompt["claims"]) <= ids or not prompt["claims"] for prompt in prompts):
        raise ValueError("Recall questions must refer to reviewed claims")
    result = {"schema_version": 1, "title": review["title"], "source_sha256": book["source_sha256"],
              "chapter_sha256": source["source_sha256"], "zotero_item_key": source["zotero_item_key"],
              "extraction_id": args.extraction, "coverage": review["coverage"], "claims": claims, "recall": prompts}
    esc = html.escape
    lookup = {c["id"]: c for c in claims}
    cards = []
    for claim in claims:
        evidence = "".join(
            f'<li><a href="{esc(pdf_path.as_uri())}#page={ref["book_pdf_page"]}">Printed p. {ref["printed_page"]}'
            f' · book PDF p. {ref["book_pdf_page"]}</a> <span>– {esc(ref["anchor"])}</span></li>'
            for ref in claim["evidence"])
        refs = "; ".join(claim["references"]) or "Chapter authors"
        cards.append(f'<article id="{esc(claim["id"])}"><h3>{esc(claim["topic"])}</h3>'
                     f'<p>{esc(claim["claim"])}</p><small>{esc(claim["kind"])} · {esc(refs)}</small>'
                     f'<details><summary>Evidence and review</summary><ul>{evidence}</ul>'
                     f'<p>{esc(claim["review_note"])}</p></details></article>')
    questions = []
    for prompt in prompts:
        linked = "".join(f'<li><a href="#{esc(id)}">{esc(lookup[id]["claim"])}</a></li>' for id in prompt["claims"])
        questions.append(f'<details><summary>{esc(prompt["question"])}</summary><ul>{linked}</ul></details>')
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
    with html_path.open("x", encoding="utf-8") as stream:
        stream.write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(review["title"])}</title>
<style>*{{box-sizing:border-box}}body{{background:#f4f6f4;color:#172624;font:16px/1.6 system-ui;margin:0}}
main{{max-width:880px;padding:2rem 1rem;margin:auto}}article{{background:#fff;border:1px solid #ccd8d4;
border-radius:.6rem;margin:.8rem 0;padding:1rem}}h3,p{{margin:.3rem 0 .65rem}}summary{{cursor:pointer}}a{{color:#085e58}}
details{{margin:.55rem 0}}:focus-visible{{outline:2px solid #085e58;outline-offset:3px}}</style></head>
<body><main><h1>{esc(review["title"])}</h1><p>{len(claims)} reviewed claims · {len(prompts)} recall questions</p>
<p>{esc(review["coverage"])}</p><h2>Recall practice</h2>{"".join(questions)}<h2>Reviewed claims</h2>
{"".join(cards)}</main></body></html>""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("db", "review", "book", "intake", "out"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--extraction", required=True)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
