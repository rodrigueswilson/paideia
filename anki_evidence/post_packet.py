"""Create a local HTML review packet with one image per original PDF page."""

from base64 import b64encode
from html import escape
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .workbench import file_sha256


STYLE = """
:root{font:16px/1.5 system-ui,sans-serif;color:#182720;background:#eef2ee}
body{max-width:1320px;margin:auto;padding:clamp(1rem,3vw,3rem)}
header{margin-bottom:2rem}h1{margin:.3rem 0 1rem;font-size:clamp(1.8rem,4vw,3rem)}
h2,h3{line-height:1.25}p{max-width:72ch}code{overflow-wrap:anywhere}
.status{color:#2e5947}.refs{font-family:system-ui;overflow-wrap:anywhere}
.page{display:grid;grid-template-columns:minmax(0,3fr) minmax(17rem,2fr);gap:1.5rem;
  border-top:1px solid #c2cec6;padding:1.5rem 0;margin:1.5rem 0;align-items:start}
figure{margin:0}figcaption{margin-bottom:.75rem;font-weight:650}
img{display:block;width:100%;height:auto;background:#fff;border:1px solid #c2cec6}
aside{background:#fff;padding:1.25rem;border-radius:.4rem}aside h3{margin:0}
li+li{margin-top:.85rem}.hash{font-size:.86rem;color:#42574c}
@media(max-width:760px){.page{grid-template-columns:minmax(0,1fr)}}
@media print{body{padding:0}.page{break-before:page}}
"""


def page_groups(payload):
    groups = {}

    def group_for(cite):
        key = cite["document_sha256"], cite["pdf_page"]
        group = groups.setdefault(key, {"title": cite["title"], "items": set(), "claims": {},
                                        "concept_text": {}})
        group["items"].add(cite["zotero_item_key"])
        return group

    for position, claim in enumerate(payload["claims"], 1):
        for cite in claim["citations"]:
            group_for(cite)["claims"][position] = claim["text"]
    for concept in payload.get("concepts", []):
        for cite in concept["citations"]:
            group_for(cite)["concept_text"][f"{concept['title']} · Definition"] = concept["definition"]
        for cite in concept["example"]["citations"]:
            group_for(cite)["concept_text"][f"{concept['title']} · Example from the sources"] = concept["example"]["text"]
    return groups


def render_page(renderer, pdf, page, prefix):
    try:
        result = subprocess.run([
            renderer, "-f", str(page), "-l", str(page), "-singlefile", "-scale-to", "1750",
            "-png", str(pdf), str(prefix),
        ], capture_output=True, timeout=45, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"PDF page {page} took too long to render") from exc
    image = prefix.with_suffix(".png")
    if result.returncode or not image.is_file():
        raise ValueError(f"Could not render original PDF page {page}")
    return image.read_bytes()


def write_packet(queue, revision, output):
    output = Path(output)
    if output.suffix.lower() != ".html":
        raise ValueError("Choose an .html output in a private folder")
    if output.exists():
        raise FileExistsError(output)
    payload, status, *_ = queue.get(revision)
    originals = {}
    queue.check_current(payload, originals)
    groups = page_groups(payload)
    renderer = shutil.which("pdftoppm")
    if not renderer:
        raise ValueError("Editorial packets require Poppler pdftoppm on PATH")
    sections = []
    with TemporaryDirectory(prefix=".editorial-", dir=output.parent) as temp:
        work = Path(temp)
        verified = {}
        for number, ((document, page), group) in enumerate(groups.items(), 1):
            if document not in verified:
                snapshot = work / f"source-{len(verified) + 1}.pdf"
                shutil.copyfile(originals[document, page], snapshot)
                if file_sha256(snapshot) != document:
                    raise ValueError("Original PDF changed before rendering")
                verified[document] = snapshot
            image = b64encode(render_page(renderer, verified[document], page, work / f"page-{number}")).decode()
            title = escape(group["title"])
            items = ", ".join(escape(item) for item in sorted(group["items"]))
            claims = "".join(f'<li value="{index}">{escape(text)}</li>' for index, text in group["claims"].items())
            concept_text = "".join(f"<li><strong>{escape(label)}</strong><br>{escape(text)}</li>"
                                   for label, text in group["concept_text"].items())
            mappings = [queue.evidence.citation_pages(item, document, page) for item in group["items"]]
            if len({tuple(sorted(mapping.items())) if mapping else None for mapping in mappings}) != 1:
                raise ValueError("Conflicting chapter page mappings in editorial packet")
            mapped = mappings[0]
            page_label = (f"Chapter PDF page {page}; book PDF page {mapped['book_pdf_page']} "
                          f"(printed page {mapped['printed_page']})") if mapped else f"Original PDF page {page}"
            sections.append(
                f'<section class="page" aria-label="{page_label}">'
                f"<figure><figcaption>{title} · {page_label}</figcaption>"
                f'<img src="data:image/png;base64,{image}" alt="{title}, {page_label}"></figure>'
                f"<aside><h3>Material linked to this page</h3>"
                + (f"<ol>{claims}</ol>" if claims else "")
                + (f"<ul>{concept_text}</ul>" if concept_text else "")
                +
                f'<p class="refs">Zotero {items}</p><p class="hash">Verified PDF SHA-256<br>'
                f"<code>{escape(document)}</code></p></aside></section>"
            )
    title = escape(payload["title"])
    supplements = []
    for concept in payload.get("concepts", []):
        example = concept["example"]
        text = (f"<p><strong>{escape(concept['title'])} · Bilingual classroom suggestion</strong><br>"
                f"{escape(concept['practice'])}</p>")
        if example["kind"] == "illustrative":
            text += f"<p><strong>Illustrative example</strong><br>{escape(example['text'])}</p>"
        if "interpretation" in example:
            text += f"<p><strong>Interpretation</strong><br>{escape(example['interpretation'])}</p>"
        supplements.append(text)
    header = (
        f'<header><p class="status">Private editorial review · {escape(status)}</p><h1>{title}</h1>'
        f"<p><strong>Study goal</strong><br>{escape(payload['objective'])}</p>"
        f"<p><strong>Recall question</strong><br>{escape(payload['prompt'])}</p>"
        f"<p>Revision <code>{escape(revision)}</code></p>{''.join(supplements)}</header>"
    )
    html = ("<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'\">"
            f"<title>{title} — Editorial packet</title><style>{STYLE}</style><body>"
            + header + "".join(sections) + "</body></html>")
    with output.open("x", encoding="utf-8") as stream:
        stream.write(html)
    return {"revision": revision, "status": status, "output": str(output), "pages": len(groups),
            "verified_documents": len(verified), "claims": len(payload["claims"])}
