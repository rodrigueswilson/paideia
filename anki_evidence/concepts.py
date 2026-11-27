"""Validate private topic assignments and evidence-linked concept profiles."""

import json
import re


def load_topics(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    concepts = data.get("concepts") if isinstance(data, dict) else None
    assignments = data.get("claims") if isinstance(data, dict) else None
    if not isinstance(concepts, dict) or not isinstance(assignments, dict) or not concepts:
        raise ValueError("Expected concepts and claim assignments in the graph configuration")
    if any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key)
           or not isinstance(title, str) or not title.strip() for key, title in concepts.items()):
        raise ValueError("Invalid concept identifier or label")
    for claim, tags in assignments.items():
        if (not re.fullmatch(r"[a-f0-9]{64}", claim) or not isinstance(tags, list) or not tags
                or any(not isinstance(tag, str) or tag not in concepts for tag in tags)
                or len(set(tags)) != len(tags)):
            raise ValueError("Invalid reviewed claim assignment")
    profiles = data.get("profiles", {})
    if not isinstance(profiles, dict):
        raise ValueError("Expected a concept profile collection")

    def check_refs(refs, concept):
        return (isinstance(refs, list) and bool(refs) and all(
            isinstance(ref, dict)
            and isinstance(ref.get("claim_id"), str)
            and concept in assignments.get(ref["claim_id"], [])
            and isinstance(ref.get("item"), str) and bool(ref["item"].strip())
            and type(ref.get("page")) is int and ref["page"] > 0
            for ref in refs
        ))

    def nonempty(record, field):
        return isinstance(record.get(field), str) and bool(record[field].strip())

    for concept, profile in profiles.items():
        if (concept not in concepts or not isinstance(profile, dict)
                or not nonempty(profile, "definition") or not nonempty(profile, "practice")
                or not check_refs(profile.get("definition_sources"), concept)):
            raise ValueError("Each concept profile needs a definition, source pages, and a practice suggestion")
        example = profile.get("example")
        if (not isinstance(example, dict) or not nonempty(example, "text")
                or example.get("kind") not in {"source", "illustrative"}
                or (example["kind"] == "source" and not check_refs(example.get("sources"), concept))
                or (example["kind"] == "illustrative" and example.get("sources"))
                or ("interpretation" in example and (example["kind"] != "source" or not nonempty(example, "interpretation")))):
            raise ValueError("Examples need a source reference or an illustrative label")
    return concepts, assignments, profiles
