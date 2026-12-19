"""A math problem solved one step at a time, as a SCORM 2004 4th Edition package (prototype, user request 2026-12-16).

The problem is a JSON file in `math_problems/` (schema `lp2.math_steps.v1`): the problem text in English and pt-BR,
then steps, each with check questions. A question is one of:

- `choice`: options, the right option's index, and a hint for each wrong option (`hints` keyed by index);
- `number`: the answer as a whole number or fraction ("15", "2/5"); hints keyed by the wrong value, written the way
  the page compares it (a reduced fraction or a whole number: "60", "3/5");
- `cut`: cut the tape diagram into equal parts (the answer is the number of parts);
- `shade`: shade parts of the tape (the answer is how many);
- `fill`: write the value of every part (hints `shaded_only`, `zero`, `empty`).

Every question has a general `hint` (and may have `hint2`, used from the second wrong try) and a `done` line shown
once it is right. The page never shows an answer the student has not given, and never sends the student to the
teacher (user request 2026-12-16: a call for help can become a way to disrupt the class). It asks the student to keep
thinking (`persist`), and from the third wrong try on to slow down and start again (`persist_more`); the teacher sees
the tries per question in the LMS.

The page (`math_templates/math_steps.html.j2`) includes the shared stylesheet, so it looks like the vocabulary and
exit-ticket packages. It writes what the exit tickets write (ADR-033/ADR-036 and ADR-037's interactions) plus suspend
data for the student's place. That reporting is this prototype's choice and has no ADR yet.

    python -m tools.scorm.math_steps_package build --problem g6_u4_finding_whole_p1 --out output/scorm/x.zip
    python -m tools.scorm.math_steps_package validate output/scorm/x.zip
"""

from __future__ import annotations

import argparse
import copy
import html as _html
import io
import json
import re
import sys
import uuid
import zipfile
from fractions import Fraction
from pathlib import Path

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, StrictUndefined, select_autoescape

from tools.scorm import vocabulary_package as vp

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "math_templates"
PROBLEMS = ROOT / "math_problems"
SEED = "mathsteps"
SCHEMA = "lp2.math_steps.v1"
SET_SCHEMA = "lp2.math_set.v1"
MAX_PARTS = 16
TYPES = ("choice", "number", "cut", "shade", "fill")
MATH_CMI_WRITES = vp.EXIT_TICKET_CMI_WRITES | {"cmi.suspend_data"}
ANSWER_FIELDS = re.compile(r"""["'](?:answer|hints|hint)["']\s*:|\bdata-(?:answer|accept|correct)""")


class ProblemError(ValueError):
    """The problem file or the package does not meet the contract."""


# ---------------------------------------------------------------------------------------------------- the problem

def value_key(text: str) -> str:
    """A number as the page compares it: whole numbers plain, fractions reduced ("6/2" -> "3", "4/10" -> "2/5")."""
    t = str(text).strip()
    m = re.fullmatch(r"(\d+) (\d+)/(\d+)", t)
    f = Fraction(int(m[1])) + Fraction(int(m[2]), int(m[3])) if m else Fraction(t)
    return str(f.numerator) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


def _text(t, where: str) -> None:
    if not isinstance(t, dict) or not (t.get("en") or "").strip() or not (t.get("pt") or "").strip():
        raise ProblemError(f"{where}: needs English and Portuguese text")


def check_problem(problem: dict) -> dict:
    """The problem with its number hints keyed as the page compares them; raises ProblemError on any gap."""
    if problem.get("schema") != SCHEMA:
        raise ProblemError(f"schema must be {SCHEMA}")
    for field in ("unit_id", "id", "eyebrow"):
        if not problem.get(field):
            raise ProblemError(f"missing {field}")
    for field in ("title", "problem", "finish", "persist", "persist_more", "not_whole"):
        _text(problem.get(field), field)
    if any(step.get("tape") for step in problem.get("steps") or []):
        for field in ("read", "whole", "whole_unknown"):
            _text((problem.get("tape") or {}).get(field), f"tape.{field}")
    ids = set()
    for si, step in enumerate(problem.get("steps") or []):
        _text(step.get("title"), f"step {si + 1} title")
        for field in ("transfer", "intro"):
            if step.get(field):
                _text(step[field], f"step {si + 1} {field}")
        if not step.get("questions"):
            raise ProblemError(f"step {si + 1} has no questions")
        for q in step["questions"]:
            where = f"step {si + 1} {q.get('id')}"
            if not q.get("id") or q["id"] in ids:
                raise ProblemError(f"{where}: missing or repeated id")
            ids.add(q["id"])
            if q.get("type") not in TYPES:
                raise ProblemError(f"{where}: type must be one of {TYPES}")
            if q["type"] in ("cut", "shade", "fill") and not step.get("tape"):
                raise ProblemError(f"{where}: a {q['type']} question needs a step with the tape")
            for field in ("text", "hint", "done"):
                _text(q.get(field), f"{where} {field}")
            if "board" in q and not (isinstance(q["board"], str) and q["board"].strip()):
                raise ProblemError(f"{where}: board must be a line of text")
            if q.get("hint2"):
                _text(q["hint2"], f"{where} hint2")
            hints = q.get("hints")
            if not isinstance(hints, dict):
                raise ProblemError(f"{where}: hints must be an object")
            for k, h in hints.items():
                _text(h, f"{where} hint {k}")
            if q["type"] == "choice":
                opts = q.get("options") or []
                for k, o in enumerate(opts):
                    _text(o, f"{where} option {k}")
                if not isinstance(q.get("answer"), int) or not 0 <= q["answer"] < len(opts) or len(opts) < 2:
                    raise ProblemError(f"{where}: answer must index one of at least two options")
                if str(q["answer"]) in hints or any(not k.isdigit() or int(k) >= len(opts) for k in hints):
                    raise ProblemError(f"{where}: hints must key wrong options by index")
            elif q["type"] in ("number", "fill"):
                right = value_key(q["answer"])
                if q["type"] == "number":
                    q["hints"] = {value_key(k): h for k, h in hints.items()}
                    if right in q["hints"]:
                        raise ProblemError(f"{where}: a hint is keyed by the right answer")
                elif not {"shaded_only", "zero", "empty"} <= set(hints):
                    raise ProblemError(f"{where}: a fill question needs hints shaded_only, zero and empty")
                if q.get("unit"):
                    _text(q["unit"], f"{where} unit")
            else:
                if not isinstance(q.get("answer"), int) or not 1 <= q["answer"] <= MAX_PARTS:
                    raise ProblemError(f"{where}: answer must be a whole number from 1 to {MAX_PARTS}")
                if str(q["answer"]) in hints:
                    raise ProblemError(f"{where}: a hint is keyed by the right answer")
    if not ids:
        raise ProblemError("the problem has no steps")
    named = [problem["finish"]["en"], problem["finish"]["pt"]] + [q["board"] for s in problem["steps"] for q in s["questions"] if q.get("board")]
    if problem.get("tape"):
        named += [problem["tape"]["whole"]["en"], problem["tape"]["whole"]["pt"]]
    for t in named:
        for name in re.findall(r"\{(\w+)\}", t):
            if name not in ids:
                raise ProblemError(f"{{{name}}} names no question")
    return problem


SHARED = ("persist", "persist_more", "not_whole")


def check_set(math_set: dict) -> dict:
    """A set of lessons (one problem solved one way each), checked one by one as problems; every question id is
    prefixed with its lesson's id, so ids are unique in the package, and placeholders follow."""
    if math_set.get("schema") != SET_SCHEMA:
        raise ProblemError(f"schema must be {SET_SCHEMA}")
    for field in ("unit_id", "id", "eyebrow"):
        if not math_set.get(field):
            raise ProblemError(f"missing {field}")
    for field in ("title",) + SHARED:
        _text(math_set.get(field), field)
    if "game" in math_set:  # an optional title screen: a game name and a tagline
        for field in ("name", "tagline"):
            _text((math_set["game"] or {}).get(field), f"game {field}")
    lids = set()
    for lesson in math_set.get("lessons") or []:
        lid = lesson.get("id")
        if not lid or lid in lids or not re.fullmatch(r"[A-Za-z0-9]+", lid):
            raise ProblemError(f"lesson id {lid!r} is missing, repeated or not letters and digits")
        lids.add(lid)
        for field in ("text", "finish", "way_title"):
            _text(lesson.get(field), f"{lid} {field}")
        as_problem = {"schema": SCHEMA, "unit_id": math_set["unit_id"], "id": lid, "eyebrow": math_set["eyebrow"],
                      "title": math_set["title"], "problem": lesson["text"], "finish": lesson["finish"],
                      "steps": lesson["steps"], **{k: math_set[k] for k in SHARED}}
        if lesson.get("tape"):
            as_problem["tape"] = lesson["tape"]
        try:
            check_problem(as_problem)
        except ProblemError as exc:
            raise ProblemError(f"{lid}: {exc}") from None
        _prefix(lesson, lid)
    if not lids:
        raise ProblemError("the set has no lessons")
    return math_set


def _prefix(lesson: dict, lid: str) -> None:
    ids = {q["id"] for s in lesson["steps"] for q in s["questions"]}
    if all(i.startswith(lid + "_") for i in ids):
        return  # already done
    def sub(t: str) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: "{" + (f"{lid}_{m[1]}" if m[1] in ids else m[1]) + "}", t)
    for s in lesson["steps"]:
        for q in s["questions"]:
            q["id"] = f"{lid}_{q['id']}"
            if q.get("board"):
                q["board"] = sub(q["board"])
    for t in [lesson["finish"]] + ([lesson["tape"]["whole"]] if lesson.get("tape") else []):
        t["en"], t["pt"] = sub(t["en"]), sub(t["pt"])


def as_set(problem: dict) -> dict:
    """One problem as a set of one lesson, so the page has one way to run."""
    if problem.get("schema") == SET_SCHEMA:
        return problem
    lesson = {"id": "p1", "problem": 1, "way": 1, "way_title": problem["title"], "text": problem["problem"],
              "finish": copy.deepcopy(problem["finish"]), "steps": copy.deepcopy(problem["steps"]), "single": True}
    if problem.get("tape"):
        lesson["tape"] = copy.deepcopy(problem["tape"])
    out = {"schema": SET_SCHEMA, "unit_id": problem["unit_id"], "id": problem["id"], "eyebrow": problem["eyebrow"],
           "title": problem["title"], "lessons": [lesson], **{k: problem[k] for k in SHARED}}
    return check_set(out)


def load(problem_id: str, folder: Path = PROBLEMS) -> dict:
    path = folder / f"{problem_id}.json"
    if not path.is_file():
        raise ProblemError(f"no problem file {path}")
    return check_problem(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------------------------------- the package

def environment() -> Environment:
    return Environment(loader=ChoiceLoader([FileSystemLoader(TEMPLATES), FileSystemLoader(vp.TEMPLATES)]),
                       autoescape=select_autoescape(["html", "j2"]), trim_blocks=True, lstrip_blocks=True,
                       undefined=StrictUndefined)


def package_title(problem: dict) -> str:
    return f"{problem['eyebrow']} · {problem['title']['en']}"


def render_page(problem: dict) -> str:
    data = as_set(problem)
    return environment().get_template("math_steps.html.j2").render(
        title=package_title(data), eyebrow=data["eyebrow"], heading=data["title"]["en"],
        heading_pt=data["title"]["pt"], game=data.get("game"), encoded=vp.encode_words(data))


def identifiers(problem: dict) -> dict:
    u = uuid.uuid5(vp.ID_NAMESPACE, f"{SEED}:{problem['unit_id']}:{problem['id']}")
    return {"manifest": f"lp2.{SEED}.{u}", "organization": "ORG-1", "item": "ITEM-1", "resource": "RES-1"}


def render_manifest(problem: dict) -> str:
    ids, title = identifiers(problem), _html.escape(package_title(problem), quote=False)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<manifest identifier="{ids['manifest']}" version="1"
          xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"
          xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
          xmlns:adlnav="http://www.adlnet.org/xsd/adlnav_v1p3"
          xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd
                              http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd
                              http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd
                              http://www.adlnet.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd
                              http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>2004 4th Edition</schemaversion>
  </metadata>
  <organizations default="{ids['organization']}">
    <organization identifier="{ids['organization']}" adlseq:objectivesGlobalToSystem="false">
      <title>{title}</title>
      <item identifier="{ids['item']}" identifierref="{ids['resource']}" isvisible="true">
        <title>{title}</title>
        <imsss:sequencing>
          <imsss:deliveryControls completionSetByContent="true" objectiveSetByContent="true"/>
        </imsss:sequencing>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="{ids['resource']}" type="webcontent" adlcp:scormType="sco" href="index.html">
      <file href="index.html"/>
    </resource>
  </resources>
</manifest>
"""


def validate_package(data: bytes) -> list[str]:
    """`vocabulary_package.validate_package`, with this kind's writes (MATH_CMI_WRITES) in place of ADR-033's, and
    a check that the page does not show its answers in its source."""
    problems = [p for p in vp.validate_package(data) if not p.startswith("the page writes ")]
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "index.html" not in zf.namelist():
            return problems
        page = zf.read("index.html").decode("utf-8")
    extra = vp.cmi_writes(page) - MATH_CMI_WRITES
    if extra:
        problems.append(f"the page writes {', '.join(sorted(extra))}, which this kind does not allow")
    if ANSWER_FIELDS.search(page):
        problems.append("the page shows the answers or hints in its source")
    return problems


def build_zip(problem: dict) -> bytes:
    """The package bytes, with fixed dates so the same problem always gives the same bytes."""
    entries = [("imsmanifest.xml", render_manifest(problem).encode("utf-8")),
               ("index.html", render_page(problem).encode("utf-8"))]
    entries += [(p.name, p.read_bytes()) for p in vp.schema_files()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, vp.ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    data = buf.getvalue()
    problems = validate_package(data)
    if problems:
        raise ProblemError(f"{problem['id']}: {'; '.join(problems)}")
    return data


# ---------------------------------------------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="action", required=True)
    b = sub.add_parser("build", help="build one problem's package")
    b.add_argument("--problem", help="a problem file name in tools/scorm/math_problems/, without .json")
    b.add_argument("--set", dest="set_name", choices=["finding_whole"], help="a generated set (all 12 worksheet problems, three ways)")
    b.add_argument("--out", required=True, type=Path, help="the .zip to write")
    v = sub.add_parser("validate", help="check a package")
    v.add_argument("zip", type=Path)
    args = ap.parse_args(argv)
    if args.action == "validate":
        problems = validate_package(args.zip.read_bytes())
        print(json.dumps({"zip": str(args.zip), "valid": not problems, "problems": problems}, indent=1))
        return 0 if not problems else 1
    try:
        if args.set_name:
            from tools.scorm import math_finding_whole
            problem = check_set(math_finding_whole.build_set())
        elif args.problem:
            problem = load(args.problem)
        else:
            raise ProblemError("give --problem or --set")
        data = build_zip(problem)
    except ProblemError as exc:
        print(json.dumps({"valid": False, "problems": [str(exc)]}, indent=1))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    lessons = as_set(problem)["lessons"]
    print(json.dumps({"zip": str(args.out), "bytes": len(data), "problem": problem["id"], "lessons": len(lessons),
                      "steps": sum(len(l["steps"]) for l in lessons),
                      "questions": sum(len(s["questions"]) for l in lessons for s in l["steps"]),
                      "valid": True}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
