"""Build Fraction Quest as a cmi5 package for Paideia (decision D-058).

The game's engine, content and look come unchanged from LP2 (`fraction_quest/lp2/`, see PROVENANCE.md): this
script renders LP2's page with LP2's own code, then replaces one block, the SCORM 2004 runtime, with Paideia's cmi5
runtime (`cmi5_runtime.js`). A layout patch (`paideia_patch.css` and `.js`) keeps the word problem in view while the learner
answers (owner request 2026-12-19). Nothing else in the page changes; the build fails if LP2's block is not the one
it was written for.

    python -m fraction_quest.build_cmi5 --out data/cmi5/fraction_quest.zip [--install]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
LP2 = HERE / "lp2"
RUNTIME_START = "  // ---------- SCORM 2004 runtime ----------\n"
RUNTIME_END = "  // ---------- Music and sounds:"
# sha256 of LP2's SCORM block at commit 833bc061 (from RUNTIME_START up to RUNTIME_END).
RUNTIME_SHA256 = "916211b678c54a5c1d184b8d5b4e1544579f5a9cafc3b41aed0f7206591e316b"
COURSE_ID = "https://paideia.local/cmi5/fraction-quest-find-the-whole"
AU_ID = COURSE_ID + "/au/all-stages"
ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def lp2_modules():
    if str(LP2) not in sys.path:
        sys.path.insert(0, str(LP2))
    from tools.scorm import math_finding_whole, math_steps_package
    return math_steps_package, math_finding_whole


def game_set() -> dict:
    msp, fw = lp2_modules()
    return msp.check_set(fw.build_set())


def render_page(math_set: dict) -> str:
    msp, _ = lp2_modules()
    page = msp.render_page(math_set)
    start = page.index(RUNTIME_START)
    end = page.index(RUNTIME_END, start)
    block = page[start:end]
    digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
    if digest != RUNTIME_SHA256:
        raise SystemExit(f"LP2's SCORM runtime block changed (sha256 {digest}); review it before rebuilding")
    runtime = (HERE / "cmi5_runtime.js").read_text(encoding="utf-8") + (HERE / "paideia_patch.js").read_text(encoding="utf-8")
    page = page[:start] + runtime + page[end:]
    patch = (HERE / "paideia_patch.css").read_text(encoding="utf-8")
    page = page.replace("</style>", patch + "</style>", 1)
    for gone in ("API_1484_11", "cmi.suspend_data", "Schoology"):
        if gone in page:
            raise SystemExit(f"the built page still mentions {gone}")
    return page


def render_structure(math_set: dict) -> str:
    title_en, title_pt = escape(math_set["title"]["en"]), escape(math_set["title"]["pt"])
    n = len(math_set["lessons"])
    desc_en = escape(f"{math_set['eyebrow']}. {n} stages: each word problem solved three ways, one step at a time.")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<courseStructure xmlns="https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd">
  <course id="{COURSE_ID}">
    <title><langstring lang="en-US">{title_en}</langstring><langstring lang="pt-BR">{title_pt}</langstring></title>
    <description><langstring lang="en-US">{desc_en}</langstring></description>
  </course>
  <au id="{AU_ID}" moveOn="Completed" launchMethod="AnyWindow">
    <title><langstring lang="en-US">{title_en}</langstring><langstring lang="pt-BR">{title_pt}</langstring></title>
    <description><langstring lang="en-US">{desc_en}</langstring></description>
    <url>index.html</url>
  </au>
</courseStructure>
"""


def build_zip() -> bytes:
    s = game_set()
    entries = [("cmi5.xml", render_structure(s).encode("utf-8")), ("index.html", render_page(s).encode("utf-8"))]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=Path("data/cmi5/fraction_quest.zip"))
    ap.add_argument("--install", action="store_true", help="import the package into Paideia's local cmi5 courses")
    ap.add_argument("--db", type=Path, default=Path("data/learning_records.sqlite"))
    ap.add_argument("--courses", type=Path, default=Path("data/cmi5/courses"))
    args = ap.parse_args(argv)
    data = build_zip()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    s = game_set()
    out = {"zip": str(args.out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
           "stages": len(s["lessons"]), "questions": sum(len(st["questions"]) for l in s["lessons"] for st in l["steps"])}
    if args.install:
        from paideia_pilot.cmi5 import Cmi5
        out["installed"] = Cmi5(args.db, args.courses).import_package(data)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
