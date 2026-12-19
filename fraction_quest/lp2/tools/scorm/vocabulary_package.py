"""Paideia stand-in for LP2's `tools/scorm/vocabulary_package.py` (not copied: it builds vocabulary SCORM packages
and reads LP2's curriculum database, which Fraction Quest does not need).

It gives the copied `math_steps_package.py` only the names that its page rendering uses. `_keystream` and
`encode_words` are copied unchanged from LP2 commit 833bc061 (see ../../PROVENANCE.md), because the page's decoder
must match them byte for byte. The SCORM validation helpers are not provided: Paideia builds a cmi5 package with
its own manifest and checks (fraction_quest/build_cmi5.py).
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"
ZIP_TIME = (2026, 1, 1, 0, 0, 0)
ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/rodrigueswilson/lesson-plan-browser-lp2/scorm")
# Kept so the copied module imports; Paideia's cmi5 build does not use these SCORM write lists.
ALLOWED_CMI_WRITES = frozenset({"cmi.completion_status", "cmi.session_time", "cmi.exit", "cmi.success_status",
                                "cmi.score.raw", "cmi.score.min", "cmi.score.max", "cmi.score.scaled"})
EXIT_TICKET_CMI_WRITES = ALLOWED_CMI_WRITES | {f"cmi.interactions.n.{field}" for field in (
    "id", "type", "description", "weighting", "learner_response", "result", "timestamp", "correct_responses.0.pattern")}


def _keystream(seed: int, n: int) -> bytes:
    """The page's keystream (`decodeWords` in practice.html.j2): a 31-bit linear congruential generator."""
    out, state = bytearray(n), seed & 0x7FFFFFFF
    for i in range(n):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        out[i] = (state >> 16) & 0xFF
    return bytes(out)


def encode_words(data: dict) -> dict:
    """The page's data, unreadable at a glance in the browser's inspector (obfuscation, not encryption)."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    seed = int.from_bytes(hashlib.sha256(data["unit_id"].encode("utf-8")).digest()[:4], "big") & 0x7FFFFFFF
    body = bytes(a ^ b for a, b in zip(raw, _keystream(seed, len(raw))))
    return {"seed": seed, "body": base64.b64encode(body).decode("ascii")}


def _scorm_only(*_args, **_kwargs):
    raise NotImplementedError("SCORM packaging stays in LP2; Paideia builds cmi5 (fraction_quest/build_cmi5.py)")


validate_package = cmi_writes = schema_files = _scorm_only
