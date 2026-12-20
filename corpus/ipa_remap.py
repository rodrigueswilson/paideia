"""Reviewed repair of symbol-font glyphs (D-061, design E4).

Some PDFs set IPA in legacy symbol fonts (for example SIL IPA93), whose glyphs
reach the text layer as Private Use codepoints (U+F0xx). A remap file lists,
per font, the replacement for each codepoint and the evidence it was checked
against a rendered page; and, per source, which font applies. Only checked
entries are applied, and only to search text. Unchecked codepoints stay in the
text and are counted, so they remain visible. File format::

    {"schema": "paideia-glyph-remap/1",
     "fonts": {"SIL-IPA93": {"U+F054": {"to": "θ", "checked": [{"source": "KEY", "page": 2}]}}},
     "sources": {"KEY": "SIL-IPA93"}}
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

SCHEMA = "paideia-glyph-remap/1"
PRIVATE_USE = re.compile(r"[-]")


def load(path) -> dict:
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ValueError("Unsupported glyph remap file")
    for font, entries in data.get("fonts", {}).items():
        for codepoint, entry in entries.items():
            if not re.fullmatch(r"U\+[0-9A-F]{4,5}", codepoint):
                raise ValueError(f"Bad codepoint {codepoint!r} in font {font}")
            if not isinstance(entry.get("to"), str):
                raise ValueError(f"No replacement for {codepoint} in font {font}")
    for source, font in data.get("sources", {}).items():
        if font not in data.get("fonts", {}):
            raise ValueError(f"Source {source} names unknown font {font}")
    return data


def table_for(remap: dict, source_key: str) -> dict[str, str]:
    """Checked replacements for one source: {character: replacement}."""
    font = remap.get("sources", {}).get(source_key)
    if not font:
        return {}
    return {chr(int(codepoint[2:], 16)): entry["to"]
            for codepoint, entry in remap["fonts"][font].items() if entry.get("checked")}


def digest(table: dict) -> str:
    return sha256(json.dumps(sorted(table.items()), ensure_ascii=False).encode()).hexdigest()


def apply(table: dict, text: str) -> tuple[str, dict]:
    """Return the repaired text and {"U+XXXX": (replacement, count)}."""
    if not table:
        return text, {}
    repairs = {}

    def swap(match):
        char = match.group()
        if char not in table:
            return char
        key = f"U+{ord(char):04X}"
        replacement, count = repairs.get(key, (table[char], 0))
        repairs[key] = (replacement, count + 1)
        return table[char]

    return PRIVATE_USE.sub(swap, text), repairs


def unmapped(text: str) -> int:
    return len(PRIVATE_USE.findall(text))
