"""Render an offline original-passage review worksheet without executing model text."""

import argparse
from hashlib import sha256
from html import escape
from pathlib import Path

from .passage_review import context_for, load, passage_menu, verify_draft


def render(groups, rows):
    sections = []
    for group in groups:
        key = group["id"]
        row = rows[key]
        status = row["status"]
        title = escape(group["heading"])
        body = [f"<p>Extraction outcome: <strong>{escape(status.replace('_', ' '))}</strong></p>"]
        menu = passage_menu(group)
        selected = row.get("selected")
        if row.get("draft"):
            draft = verify_draft(row["draft"], row["draft_sha256"])
            audit = row["verification"]
            if audit["draft_sha256"] != row["draft_sha256"] or selected != draft["passage_id"]:
                raise ValueError(f"Draft and evidence audit disagree for {key}")
            attribution = audit["attribution"]
            body.append(f"<h3>Frozen draft</h3><p>{escape(draft['claim'])}</p>")
            body.append(f"<p>Qualifier screen: {escape(audit['qualifier_screen'])}. Editorial review pending.</p>")
            body.append(f"<h3>Attribution proposal</h3><p>{escape(attribution['role'].replace('_', ' '))}</p>")
            if "sentence" in attribution:
                refs = ", ".join(attribution["references"])
                body.append(f"<p>{escape(refs)} · Printed page {escape(str(attribution['printed_page']))}</p>"
                            f"<blockquote>{escape(attribution['sentence'])}</blockquote>")
        elif row.get("unlocated_claim"):
            body.append(f"<h3>Draft without a supporting selection</h3><p>{escape(row['unlocated_claim'])}</p>")
        if extraction := row.get("qualifier_extraction"):
            outcome = escape(extraction["status"].replace("_", " "))
            body.append(f"<h3>Source qualifier extraction</h3><p>{outcome}</p>")
            if extraction["spans"]:
                copied = {item["text"] for item in (row.get("verification") or {}).get(
                    "literal_qualifier_check", []) if item["copied"]}
                items = [f"<li>{escape(span['text'])}" +
                         (" · copied in draft" if span["text"] in copied else "") + "</li>"
                         for span in extraction["spans"]]
                body.append("<ul>" + "".join(items) + "</ul>")
        body.append("<h3>Original-page context</h3>")
        context = context_for(menu, selected) if selected is not None else menu.values()
        previous_page = None
        for unit in context:
            page = unit["book_pdf_page"]
            if page != previous_page:
                body.append(f"<h4>Printed page {escape(str(unit['printed_page']))} · Original PDF page {page}</h4>")
                previous_page = page
            marker = " · Selected passage" if unit["number"] == selected else ""
            body.append(f"<p><strong>Passage {unit['number']}{marker}</strong></p>"
                        f"<blockquote>{escape(unit['excerpt'])}</blockquote>")
        anchor = escape(key.replace(".", "-").replace("/", "-"), quote=True)
        sections.append(f"<article id='{anchor}'><h2>{escape(key)} · {title}</h2>{''.join(body)}</article>")

    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Original-passage claim review</title>
<style>
body { margin: auto; max-width: 70rem; padding: 1.5rem; color: #202125; background: #f5f6f9;
       font: 1rem/1.55 system-ui, sans-serif; }
article { padding: 1.25rem; margin: 1.25rem 0; background: white; border: 1px solid #cbd2dd; }
blockquote { margin: 0.5rem 0 1rem; border-left: 3px solid #62789b; padding-left: 1rem; }
h4 { border-top: 1px solid #cbd2dd; padding-top: 0.6rem; }
</style>
</head>
<body>
<h1>Original-passage claim review</h1>
<p>Check the frozen wording, source scope, and exact attribution before admission.</p>
""" + "\n".join(sections) + "</body></html>\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "data"
    if not all(p.resolve().is_relative_to(root) for p in (args.groups, args.run, args.out)):
        parser.error("Keep the review worksheet inside ignored data")
    meta = load(args.run / "run.json")
    if meta["input_sha256"] != sha256(args.groups.read_bytes()).hexdigest():
        parser.error("The supplied groups differ from the run input")
    groups, rows = load(args.groups), load(args.run / "results.json")
    if list(rows) != meta["group_ids"] or any("verification" not in v for v in rows.values()):
        parser.error("Complete the ordered evaluation before rendering")
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(render(groups, rows))


if __name__ == "__main__":
    main()
