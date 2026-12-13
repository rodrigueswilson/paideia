"""Build a standalone private review packet for a chapter candidate run."""

import argparse
import html
import json
from pathlib import Path

from .pipeline import digest


STYLE = """
*{box-sizing:border-box} body{font:16px/1.55 system-ui;margin:0;color:#172624;background:#f4f6f4}
main{max-width:1150px;margin:auto;padding:2rem 1rem} h1,h2,h3,p{margin-top:0}
header{margin-bottom:1.5rem} article{background:#fff;border:1px solid #ccd8d4;border-radius:10px;
padding:1.2rem;margin:0 0 1rem;scroll-margin:1rem} .grid{display:grid;grid-template-columns:1fr 1fr;gap:1.25rem}
a{color:#085e58} small,.muted{color:#455d57} blockquote{margin:0 0 .7rem;padding:.75rem 1rem;
border-left:3px solid #6b9a88;background:#f3f7f4} .picked{background:#edf7ed}
label{display:block;margin:.55rem 0} textarea,select,button{font:inherit} textarea{width:100%;min-height:4.5rem}
button{padding:.45rem .8rem;border:1px solid #085e58;border-radius:6px;background:#085e58;color:white;cursor:pointer}
nav{display:flex;flex-wrap:wrap;gap:.4rem .7rem;margin:0 0 1rem} :focus-visible{outline:2px solid #085e58;outline-offset:3px}
@media(max-width:720px){.grid{grid-template-columns:1fr}}
"""
SCRIPT = """
document.querySelector('#export').addEventListener('click', () => {
  const decisions = [...document.querySelectorAll('article')].map(card => ({
    candidate: card.id, decision: card.querySelector('select').value,
    corrected_claim: card.querySelector('textarea').value.trim(),
    citations: [...card.querySelectorAll('input:checked')].map(item => item.value)
  })).filter(row => row.decision);
  const output = {candidate_sha256: document.body.dataset.run, decisions};
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(output, null, 2)], {type: 'application/json'}));
  link.download = 'chapter-claim-review-decisions.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
"""


def build(candidate_path, citation_path, manifest_path, output_path):
    data_root = Path(__file__).resolve().parents[1] / "data"
    if not all(path.resolve().is_relative_to(data_root)
               for path in (candidate_path, citation_path, manifest_path, output_path)):
        raise ValueError("Keep private review packets inside ignored data")
    candidates = json.loads(candidate_path.read_text(encoding="utf-8"))["candidates"]
    pass_data = json.loads(citation_path.read_text(encoding="utf-8"))
    picks = {row["id"]: row for row in pass_data["results"]}
    runs = {row["element"]: row["sentences"] for row in pass_data["runs"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pdf = Path(manifest["source_pdf"]).resolve(strict=True)
    if digest(pdf) != manifest["source_sha256"]:
        raise ValueError("Original book PDF changed")
    esc = html.escape
    cards, links = [], []
    for candidate in candidates:
        cid = candidate["id"]
        picked = picks[cid]
        if picked["claim"] != candidate["claim"]:
            raise ValueError(f"Claim wording differs for {cid}")
        page = candidate["book_pdf_page"]
        anchors = runs[candidate["element"]]
        links.append(f'<a href="#{esc(cid)}">{esc(cid)}</a>')
        evidence = []
        for unit in anchors.values():
            options = []
            selected = set(picked["selected_ids"])
            for key, cite in unit["citations"].items():
                suggestion = " · suggested" if key in selected else ""
                options.append(f'<label><input type="checkbox" value="{esc(cite)}"> {esc(cite + suggestion)}</label>')
            evidence.append(f'<blockquote class="{"picked" if selected.intersection(unit["citations"]) else ""}">'
                            f'{esc(unit["text"])}{"".join(options)}</blockquote>')
        cards.append(f'''<article id="{esc(cid)}">
<h2>{esc(cid)} <small>{esc(candidate["section"])}</small></h2><div class="grid">
<section><h3>Proposed claim</h3><p>{esc(candidate["claim"])}</p>
<p class="muted">Initial attribution: {esc(candidate["attribution"])}</p>
<label>Review decision <select><option value="">Pending</option><option>Supported</option>
<option>Qualify</option><option>Reject</option><option>Needs evidence</option></select></label>
<label>Revised wording or rationale <textarea></textarea></label></section>
<section><h3>Evidence and citation choices</h3><p><a href="{esc(pdf.as_uri())}#page={page}">
Original PDF page {page}</a> · printed page {esc(str(candidate["printed_page"]))} · chapter PDF page {candidate["chapter_pdf_page"]}</p>
<p class="muted">Sentence pass: {esc(picked["status"].replace("_", " "))}</p>{"".join(evidence)}</section>
</div></article>''')
    with output_path.open("x", encoding="utf-8") as stream:
        stream.write(f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Chapter claim review</title>
<style>{STYLE}</style></head><body data-run="{digest(candidate_path)}"><main>
<header><h1>Chapter claim review</h1><p>Choose supporting citations and record a decision for each candidate.
Export to save your decisions as a private JSON file.</p><button id="export">Export decisions</button></header>
<nav aria-label="Candidates">{"".join(links)}</nav>{"".join(cards)}</main><script>{SCRIPT}</script></body></html>''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("candidates", "citations", "manifest", "out"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    build(args.candidates, args.citations, args.manifest, args.out)


if __name__ == "__main__":
    main()
