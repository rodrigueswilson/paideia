"""Build Fraction Quest as a cmi5 package for Paideia (decision D-058).

The game's engine, content and look come unchanged from LP2 (`fraction_quest/lp2/`, see PROVENANCE.md): this
script renders LP2's page with LP2's own code, then replaces one block, the SCORM 2004 runtime, with Paideia's cmi5
runtime (`cmi5_runtime.js`). A layout patch (`paideia_patch.css` and `.js`) keeps the word problem in view while the learner
answers (owner request 2026-12-19). Nothing else in the page changes; the build fails if LP2's block is not the one
it was written for.

It builds two packages (D-060):

- the whole game (36 stages in one AU), listed in Paideia's Games section;
- the stages (one AU per problem solved one way, each page rendered by LP2's own single-stage mode), listed one at a
  time as posts in Paideia's feed.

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
STAGES_COURSE_ID = COURSE_ID + "-stages"
ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def lp2_modules():
    if str(LP2) not in sys.path:
        sys.path.insert(0, str(LP2))
    from tools.scorm import math_finding_whole, math_steps_package
    return math_steps_package, math_finding_whole


def game_set() -> dict:
    msp, fw = lp2_modules()
    return msp.check_set(fw.build_set())


def stage_sets() -> list[dict]:
    """One set per lesson: LP2's engine plays a set of one lesson as a single problem (no stage map)."""
    msp, fw = lp2_modules()
    full = fw.build_set()
    out = []
    for lesson in full["lessons"]:
        n, w = lesson["problem"], lesson["way"]
        one = dict(full, id=f"{full['id']}-{lesson['id']}", lessons=[lesson],
                   game=dict(full["game"], tagline={"en": f"Problem {n} of 12 · Way {w} of 3: {lesson['way_title']['en']}",
                                                    "pt": f"Problema {n} de 12 · Jeito {w} de 3: {lesson['way_title']['pt']}"}))
        out.append(msp.check_set(one))
    return out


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


def render_stage_structure(math_set: dict, stages: list[dict]) -> str:
    title_en, title_pt = escape(math_set["title"]["en"]), escape(math_set["title"]["pt"])
    aus = []
    for st in stages:
        l = st["lessons"][0]
        lid = stage_id(st)
        t_en = escape(f"Problem {l['problem']} · Way {l['way']}: {l['way_title']['en']}")
        t_pt = escape(f"Problema {l['problem']} · Jeito {l['way']}: {l['way_title']['pt']}")
        aus.append(f"""  <au id="{STAGES_COURSE_ID}/stage/{lid}" moveOn="Completed" launchMethod="AnyWindow">
    <title><langstring lang="en-US">{t_en}</langstring><langstring lang="pt-BR">{t_pt}</langstring></title>
    <description><langstring lang="en-US">{escape(l['text']['en'])}</langstring><langstring lang="pt-BR">{escape(l['text']['pt'])}</langstring></description>
    <url>stages/{lid}.html</url>
  </au>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<courseStructure xmlns="https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd">
  <course id="{STAGES_COURSE_ID}">
    <title><langstring lang="en-US">{title_en}: one problem at a time</langstring><langstring lang="pt-BR">{title_pt}: um problema de cada vez</langstring></title>
    <description><langstring lang="en-US">Each problem solved one way, as a post in Paideia's feed.</langstring></description>
  </course>
{chr(10).join(aus)}
</courseStructure>
"""


def stage_id(stage_set: dict) -> str:
    return stage_set["id"].rsplit("-", 1)[-1]


def _zip(entries) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


def build_zip() -> bytes:
    s = game_set()
    return _zip([("cmi5.xml", render_structure(s).encode("utf-8")), ("index.html", render_page(s).encode("utf-8"))])


def build_stages_zip() -> bytes:
    s, stages = game_set(), stage_sets()
    entries = [("cmi5.xml", render_stage_structure(s, stages).encode("utf-8"))]
    entries += [(f"stages/{stage_id(st)}.html", render_page(st).encode("utf-8")) for st in stages]
    return _zip(entries)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=Path("data/cmi5/fraction_quest.zip"),
                    help="the whole game's zip; the stages zip is written beside it as <name>_stages.zip")
    ap.add_argument("--install", action="store_true", help="import the package into Paideia's local cmi5 courses")
    ap.add_argument("--db", type=Path, default=Path("data/learning_records.sqlite"))
    ap.add_argument("--courses", type=Path, default=Path("data/cmi5/courses"))
    args = ap.parse_args(argv)
    data, stages = build_zip(), build_stages_zip()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    stages_out = args.out.with_name(args.out.stem + "_stages.zip")
    stages_out.write_bytes(stages)
    s = game_set()
    out = {"zip": str(args.out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
           "stages_zip": str(stages_out), "stages_bytes": len(stages), "stages_sha256": hashlib.sha256(stages).hexdigest(),
           "stages": len(s["lessons"]), "questions": sum(len(st["questions"]) for l in s["lessons"] for st in l["steps"])}
    if args.install:
        from paideia_pilot.cmi5 import Cmi5
        app = Cmi5(args.db, args.courses)
        out["installed"] = [app.import_package(data, "game"), app.import_package(stages, "feed")]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
