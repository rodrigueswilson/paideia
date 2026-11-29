"""Structure stage: Docling hierarchy to ``nodes`` rows, in reading order.

Unlike ``source_ingest.pipeline.extracted_rows`` (flat elements, first
provenance page only, order by rowid), this keeps parent links, an explicit
reading-order ordinal, the heading path, furniture flags and every provenance
entry with its page, box and character span.
"""

from __future__ import annotations

import json
import re

from .store import stable_id

STAGE = "structure"
VERSION = "1"
DEFAULT_PARAMS = {"numbered_heading_levels": True, "traverse_pictures": True}

HEADING_LABELS = {"title", "section_header"}
FURNITURE_LABELS = {"page_header", "page_footer"}
KINDS = {"texts": "text", "tables": "table", "pictures": "picture", "groups": "group",
         "key_value_items": "key_value", "form_items": "form"}
ROOTS = {"#/body", "#/furniture"}
NUMBERED = re.compile(r"^\s*(?:(?P<word>chapter|part)\s+[\w.]+|(?P<num>\d+(?:\.\d+)*)\.?(?=\s|$))", re.IGNORECASE)


def _value(value):
    return getattr(value, "value", value)


def _kind(ref: str) -> str:
    parts = ref.split("/")
    return KINDS.get(parts[1], parts[1]) if len(parts) > 2 else "root"


def heading_level(label: str, text: str, docling_level, numbered: bool) -> tuple[int, str]:
    if label == "title":
        return 0, "title"
    if numbered:
        match = NUMBERED.match(text)
        if match and match.group("word"):
            return 1, "numbering"
        if match and match.group("num"):
            return 1 + match.group("num").count("."), "numbering"
    return int(docling_level or 1), "docling"


def _provenance(item) -> list[dict]:
    entries = []
    for prov in getattr(item, "prov", None) or []:
        bbox = prov.bbox.model_dump(mode="json") if hasattr(prov.bbox, "model_dump") else prov.bbox
        charspan = list(prov.charspan) if getattr(prov, "charspan", None) is not None else None
        entries.append({"page": prov.page_no, "bbox": bbox, "charspan": charspan})
    return entries


def _detail(item, kind: str) -> dict:
    detail = {}
    if kind == "table" and getattr(item, "data", None) is not None:
        detail["num_rows"] = item.data.num_rows
        detail["num_cols"] = item.data.num_cols
    captions = [ref.cref for ref in getattr(item, "captions", None) or []]
    if captions:
        detail["caption_refs"] = captions
    for name in ("enumerated", "marker"):
        if getattr(item, name, None) not in (None, ""):
            detail[name] = getattr(item, name)
    return detail


def _all_items(document):
    for attribute in KINDS:
        for item in getattr(document, attribute, None) or []:
            yield item


def _layers():
    try:
        from docling_core.types.doc.document import ContentLayer
    except ImportError:  # duck-typed documents in tests without Docling installed
        return None
    return set(ContentLayer)


def node_rows(document, extraction_id: str, params: dict | None = None) -> list[dict]:
    """Walk ``document.iterate_items()`` and return one dict per node."""
    params = {**DEFAULT_PARAMS, **(params or {})}
    kwargs = {"with_groups": True, "traverse_pictures": params["traverse_pictures"]}
    layers = _layers()
    if layers is not None:
        kwargs["included_content_layers"] = layers
    ids, rows, stack = {}, [], []

    def add(item, depth, in_order):
        ref = item.self_ref
        if ref in ROOTS or ref in ids:
            return
        node_id = stable_id(extraction_id, "node", ref)
        ids[ref] = node_id
        parent = getattr(item, "parent", None)
        parent_ref = getattr(parent, "cref", None)
        label = str(_value(getattr(item, "label", "")) or "")
        layer = _value(getattr(item, "content_layer", None))
        layer = str(layer) if layer is not None else None
        furniture = layer == "furniture" or label in FURNITURE_LABELS
        kind = _kind(ref)
        text = (getattr(item, "text", "") or "") if kind == "text" else ""
        prov = _provenance(item)
        pages = list(dict.fromkeys(entry["page"] for entry in prov))
        detail = _detail(item, kind)
        level = None
        if in_order and label in HEADING_LABELS and not furniture:
            level, basis = heading_level(label, text, getattr(item, "level", None), params["numbered_heading_levels"])
            detail["heading_level_basis"] = basis
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, " ".join(text.split())))
            path = [entry[1] for entry in stack]
        else:
            path = [entry[1] for entry in stack] if in_order and not furniture else []
        rows.append({
            "node_id": node_id, "extraction_id": extraction_id, "docling_ref": ref,
            "parent_id": None, "_parent_ref": parent_ref,
            "ordinal": len(rows), "depth": depth, "in_reading_order": int(in_order),
            "kind": kind, "label": label, "content_layer": layer, "is_furniture": int(furniture),
            "heading_level": level, "heading_path": json.dumps(path, ensure_ascii=False), "text": text,
            "page_first": min(pages) if pages else None, "page_last": max(pages) if pages else None,
            "pages_json": json.dumps(pages), "boxes_json": json.dumps(prov, ensure_ascii=False),
            "detail_json": json.dumps(detail, sort_keys=True, ensure_ascii=False),
        })

    for item, depth in document.iterate_items(**kwargs):
        add(item, depth, True)
    for item in _all_items(document):  # anything the reading-order walk did not reach
        add(item, 0, False)
    for row in rows:
        parent_ref = row.pop("_parent_ref")
        row["parent_id"] = ids.get(parent_ref) if parent_ref not in ROOTS else None
    return rows


COLUMNS = ("node_id", "extraction_id", "docling_ref", "parent_id", "ordinal", "depth", "in_reading_order",
           "kind", "label", "content_layer", "is_furniture", "heading_level", "heading_path", "text",
           "page_first", "page_last", "pages_json", "boxes_json", "detail_json")


def store_nodes(db, extraction_id: str, rows: list[dict]) -> None:
    """Replace the nodes of one extraction (sentences depending on them go first)."""
    # The FTS index is left alone: the index stage rebuilds it whenever the sentences change.
    db.execute("DELETE FROM sentences WHERE extraction_id=?", (extraction_id,))
    db.execute("DELETE FROM nodes WHERE extraction_id=?", (extraction_id,))
    known = {row["node_id"] for row in rows}
    placeholders = ",".join("?" for _ in COLUMNS)
    # Parents always precede children in iterate_items(); orphans may point anywhere.
    deferred = []
    for row in rows:
        values = dict(row)
        if values["parent_id"] is not None and values["parent_id"] not in known:
            values["parent_id"] = None
        if values["in_reading_order"] == 0 and values["parent_id"] is not None:
            deferred.append((values["node_id"], values["parent_id"]))
            values["parent_id"] = None
        db.execute(f"INSERT INTO nodes ({','.join(COLUMNS)}) VALUES ({placeholders})",
                   tuple(values[column] for column in COLUMNS))
    db.executemany("UPDATE nodes SET parent_id=? WHERE node_id=?", [(parent, node) for node, parent in deferred])


def current_hash(db, extraction_id: str) -> str:
    from .store import hash_value
    return hash_value([list(row) for row in db.execute(
        f"SELECT {','.join(COLUMNS)} FROM nodes WHERE extraction_id=? ORDER BY ordinal", (extraction_id,))])


def stage_function(load_document):
    """Return the structure stage; ``load_document(db, extraction_id)`` yields a DoclingDocument."""

    def run(db, extraction_id, params):
        rows = node_rows(load_document(db, extraction_id), extraction_id, params)
        page_count = db.execute("""SELECT d.page_count FROM extractions e JOIN documents d USING(document_id)
                                   WHERE e.extraction_id=?""", (extraction_id,)).fetchone()[0]
        if any(row["page_last"] is not None and not 1 <= row["page_first"] <= row["page_last"] <= page_count
               for row in rows):
            raise ValueError("A Docling node lies outside the document's page range")
        store_nodes(db, extraction_id, rows)
        return {"nodes": len(rows), "furniture": sum(row["is_furniture"] for row in rows),
                "headings": sum(row["heading_level"] is not None for row in rows),
                "outside_reading_order": sum(not row["in_reading_order"] for row in rows),
                "multi_page": sum((row["page_first"] or 0) != (row["page_last"] or 0) for row in rows),
                "output_hash": current_hash(db, extraction_id)}

    return run
