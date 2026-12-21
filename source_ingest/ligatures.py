"""Check, and repair, a PDF text layer that drops ligature letters (D-072).

Some fonts draw "Th", "fi", "ffi" and so on as one ligature glyph and name it by the Adobe convention (``T_h``,
``f_i``, ``f_f_i``, or the older ``fi``, ``ffi``), but their ``ToUnicode`` map gives the glyph only its last
letter. Every reader of the text layer then gets "he" for "The" and "diicult" for "difficult".

The check reads each simple font's encoding (``/Differences``) and ``ToUnicode`` map. For every glyph whose name is
a ligature of letters it reports one of:

- ``ok``: the map gives all its letters (or the Unicode ligature character for them);
- ``unmapped``: the map has no entry, so readers fall back to the glyph name, which is right;
- ``wrong``: the map gives only the last letter. This is the defect, and the repair fixes it;
- ``other``: the map gives something else. It is reported and never changed.

The repair writes a copy of the PDF in which each ``wrong`` glyph maps to all its letters. It changes only the
fonts' ``ToUnicode`` streams, using nothing but the glyph names in the font's own encoding. Drawing, widths and
page geometry stay as they were, and so do the original file's bytes.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

LEGACY = {"fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl"}  # Adobe's older ligature names


def letters(glyph: str) -> str | None:
    """The letters a ligature glyph name stands for (``T_h`` -> ``Th``, ``ffi`` -> ``ffi``), else None."""
    if glyph in LEGACY:
        return LEGACY[glyph]
    parts = glyph.split("_")
    if len(parts) > 1 and all(len(p) == 1 and p.isalpha() for p in parts):
        return "".join(parts)
    return None


def _hex_text(hex_digits: str) -> str:
    data = bytes.fromhex(hex_digits)
    return data.decode("utf-16-be", errors="replace") if data else ""


def tounicode(cmap: str) -> dict[int, str]:
    """Code -> text of a ``ToUnicode`` CMap (``bfchar`` and both forms of ``bfrange``)."""
    out: dict[int, str] = {}
    for block in re.findall(r"beginbfrange(.*?)endbfrange", cmap, re.S):
        for lo, hi, rest in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block):
            lo, hi = int(lo, 16), int(hi, 16)
            if rest.startswith("["):
                for i, item in enumerate(re.findall(r"<([0-9A-Fa-f]*)>", rest)):
                    out[lo + i] = _hex_text(item)
            else:
                first = _hex_text(rest[1:-1])
                for i in range(hi - lo + 1):
                    out[lo + i] = first[:-1] + chr(ord(first[-1]) + i) if first else ""
    for block in re.findall(r"beginbfchar(.*?)endbfchar", cmap, re.S):
        for code, text in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            out[int(code, 16)] = _hex_text(text)
    return out


def _encoding_names(font) -> dict[int, str]:
    enc = font.get("/Encoding")
    enc = enc.get_object() if enc is not None and hasattr(enc, "get_object") else enc
    names, code = {}, None
    if not hasattr(enc, "get"):
        return names
    for item in enc.get("/Differences") or []:
        if isinstance(item, int):
            code = item
        elif code is not None:
            names[code] = str(item)[1:]
            code += 1
    return names


def _fonts(pdf) -> list:
    """Every font object the pages use, directly or through form XObjects, each once."""
    found, seen = [], set()

    def visit(resources, depth=0):
        resources = resources.get_object() if hasattr(resources, "get_object") else resources
        if not hasattr(resources, "get") or depth > 8:
            return
        fonts = resources.get("/Font")
        fonts = fonts.get_object() if hasattr(fonts, "get_object") else fonts
        for ref in (fonts or {}).values():
            key = getattr(ref, "idnum", None) or id(ref.get_object())
            if key not in seen:
                seen.add(key)
                found.append(ref.get_object())
        xobjects = resources.get("/XObject")
        xobjects = xobjects.get_object() if hasattr(xobjects, "get_object") else xobjects
        for ref in (xobjects or {}).values():
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Form" and obj.get("/Resources") is not None:
                visit(obj["/Resources"], depth + 1)

    for page in pdf.pages:
        if page.get("/Resources") is not None:
            visit(page["/Resources"])
    return found


def _font_rows(font) -> list[dict]:
    names = _encoding_names(font)
    stream = font.get("/ToUnicode")
    mapped = tounicode(stream.get_object().get_data().decode("latin-1")) if stream is not None else {}
    rows = []
    for code, glyph in sorted(names.items()):
        want = letters(glyph)
        if want is None:
            continue
        got = mapped.get(code)
        if got is None:
            status = "unmapped"
        elif unicodedata.normalize("NFKC", got) == want:
            status = "ok"
        elif got == want[-1]:
            status = "wrong"
        else:
            status = "other"
        rows.append({"font": str(font.get("/BaseFont")), "code": code, "glyph": glyph, "letters": want,
                     "mapped": got, "status": status})
    return rows


def scan(path) -> list[dict]:
    """Every ligature glyph of the PDF's fonts and its status (see the module docstring)."""
    return [row for font in _fonts(PdfReader(str(path))) for row in _font_rows(font)]


def summary(rows: list[dict]) -> dict:
    return {status: sum(r["status"] == status for r in rows) for status in ("ok", "unmapped", "wrong", "other")}


def _cmap(mapping: dict[int, str]) -> str:
    entries = [f"<{code:02x}> <{text.encode('utf-16-be').hex()}>" for code, text in sorted(mapping.items())]
    blocks = "".join(f"{len(chunk)} beginbfchar\n" + "\n".join(chunk) + "\nendbfchar\n"
                     for chunk in (entries[i:i + 100] for i in range(0, len(entries), 100)))
    return ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<00> <ff>\nendcodespacerange\n" + blocks +
            "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n")


def digest(path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def repair(path, out) -> dict:
    """Write a copy of the PDF at ``out`` with every ``wrong`` ligature glyph mapped to all its letters.

    Returns the record of what changed: both files' hashes and each fix (font, code, glyph, old and new text).
    Raises ``ValueError`` when there is nothing to repair. Only simple fonts with one-byte codes are changed."""
    path, out = Path(path), Path(out)
    writer = PdfWriter(clone_from=str(path))
    fixes = []
    for font in _fonts(writer):
        rows = [r for r in _font_rows(font) if r["status"] == "wrong"]
        if not rows or font.get("/Subtype") == "/Type0":
            continue
        mapping = tounicode(font["/ToUnicode"].get_object().get_data().decode("latin-1"))
        if any(code > 0xFF for code in mapping):
            continue
        for r in rows:
            mapping[r["code"]] = r["letters"]
            fixes.append({"font": r["font"], "code": r["code"], "glyph": r["glyph"], "was": r["mapped"],
                          "now": r["letters"]})
        stream = DecodedStreamObject()
        stream.set_data(_cmap(mapping).encode("latin-1"))
        font[NameObject("/ToUnicode")] = writer._add_object(stream)
    if not fixes:
        raise ValueError("No ligature glyph maps to its last letter only: nothing to repair")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as handle:
        writer.write(handle)
    fixes.sort(key=lambda f: (f["font"], f["code"]))
    record = {"method": "ligature_tounicode/1", "source_sha256": digest(path), "repaired_sha256": digest(out),
              "fixes": fixes}
    if repaired := [r for r in scan(out) if r["status"] == "wrong"]:
        raise ValueError(f"The repaired copy still has {len(repaired)} wrong ligature maps")
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m source_ingest.ligatures", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Report the ligature glyphs of PDFs and whether their text maps are right")
    check.add_argument("pdfs", nargs="+", type=Path)
    check.add_argument("--all", action="store_true", help="List every ligature glyph, not only the wrong ones")
    fix = sub.add_parser("repair", help="Write a repaired copy of one PDF and print the record")
    fix.add_argument("pdf", type=Path)
    fix.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    if args.command == "check":
        found = False
        for pdf in args.pdfs:
            rows = scan(pdf)
            found |= any(r["status"] == "wrong" for r in rows)
            shown = rows if args.all else [r for r in rows if r["status"] in ("wrong", "other")]
            print(json.dumps({"pdf": str(pdf), **summary(rows), "glyphs": shown}, ensure_ascii=False))
        return 1 if found else 0
    print(json.dumps(repair(args.pdf, args.out), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
