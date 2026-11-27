"""Project the private Frameworks graph from current editorial and review records."""

from contextlib import closing
from hashlib import sha256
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
                or (example["kind"] == "illustrative" and example.get("sources"))):
            raise ValueError("Examples need a source reference or an illustrative label")
    return concepts, assignments, profiles


def project_graph(feed):
    """Return the public-to-local-browser projection plus server-only PDF locators."""
    concepts, assignments, profiles = feed.topics
    posts = feed.queue.feed()
    nodes, edges, originals = {}, set(), {}
    post_claims, page_ids = {}, {}

    def add(kind, key, **fields):
        identifier = f"{kind}:{key}"
        nodes.setdefault(identifier, {"id": identifier, "kind": kind, **fields})
        return identifier

    store = feed.queue.evidence.store
    with closing(store.connect()) as db:
        active = {row[0]: row[1:] for row in db.execute("""
            SELECT a.claim_id,c.fingerprint,c.note_id,c.card_id,c.question,c.answer,
                   (SELECT d.rationale FROM dispositions d WHERE d.claim_id=a.claim_id
                    ORDER BY d.decided_at DESC,d.rowid DESC LIMIT 1)
            FROM claims a JOIN cards c ON c.note_id=a.note_id AND c.fingerprint=a.card_fingerprint
            WHERE a.atomic=1 AND a.status='supported'
            ORDER BY c.note_id,a.rowid
        """)}
    by_claim = {}
    for post in posts:
        for claim in post["claims"]:
            by_claim[claim["claim_id"]] = claim
            post_claims.setdefault(claim["claim_id"], []).append(post)

    unassigned = 0
    for claim_id, (fingerprint, note_id, card_id, question, answer, rationale) in active.items():
        claim = by_claim.get(claim_id)
        if claim is None:
            try:
                [claim] = feed.queue.material([claim_id])
            except (ValueError, OSError):
                continue
        if claim["card_fingerprint"] != fingerprint:
            continue
        tags = assignments.get(claim_id, [])
        if not tags:
            unassigned += 1
        target = add("claim", claim_id, label=claim["text"], status="supported", reasoning=rationale)
        for tag in tags:
            concept = add("concept", tag, label=concepts[tag])
            edges.add((target, "ABOUT", concept))
        card = add("anki", card_id, label=question, answer=answer, note_id=str(note_id), card_id=str(card_id))
        edges.add((target, "PRACTICED_BY", card))
        for post in post_claims.get(claim_id, ()):
            revision = post["revision"]
            article = add("post", revision, label=post["title"], revision=revision)
            edges.add((target, "TAUGHT_IN", article))
        for cite in claim["citations"]:
            item, document, page = cite["zotero_item_key"], cite["document_sha256"], cite["pdf_page"]
            key = sha256(f"{item}:{document}:{page}".encode()).hexdigest()
            metadata = feed.bibliography.get((item, document), {})
            source = add("pdf", key, label=cite["title"], page=page, **metadata)
            edges.add((target, "SUPPORTED_BY", source))
            page_ids[claim_id, item, page] = source
            originals.setdefault(key, (claim_id, cite))

    def resolve(refs):
        ids = [page_ids.get((ref["claim_id"], ref["item"], ref["page"])) for ref in refs]
        return list(dict.fromkeys(ids)) if all(ids) else None

    for concept, profile in profiles.items():
        node = nodes.get(f"concept:{concept}")
        if node is None:
            continue
        sources = resolve(profile["definition_sources"])
        if sources is None:
            continue
        example = profile["example"]
        example_sources = resolve(example.get("sources", []))
        node["profile"] = {"definition": profile["definition"], "sources": sources,
                           "practice": profile["practice"], "example": None}
        if example_sources is not None:
            node["profile"]["example"] = {"kind": example["kind"], "text": example["text"],
                                          "sources": example_sources}
    counts = {kind: sum(node["kind"] == kind for node in nodes.values())
              for kind in ("concept", "claim", "pdf", "post", "anki")}
    return {"nodes": list(nodes.values()),
            "edges": [{"from": start, "relation": predicate, "to": end}
                      for start, predicate, end in sorted(edges)],
            "counts": counts, "unassigned": unassigned}, originals


def original_pdf(feed, key):
    """Resolve a current graph page to the verified local attachment."""
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        return None
    _, originals = project_graph(feed)
    row = originals.get(key)
    if row is None:
        return None
    claim, cite = row
    evidence = feed.queue.evidence
    locator = cite["locators"][0]
    with closing(evidence.store.connect()) as db:
        candidate = db.execute("""
            SELECT candidate_id FROM candidates
            WHERE claim_id=? AND zotero_item_key=? AND document_id=? AND local_page=?
            AND extraction_id=? AND element_id=?
        """, (claim, cite["zotero_item_key"], cite["document_sha256"], cite["pdf_page"],
              locator["extraction_id"], locator["element_id"])).fetchone()
    if not candidate:
        return None
    path, _, _, _, _ = evidence.original(claim, candidate[0])
    return path, cite["document_sha256"]
