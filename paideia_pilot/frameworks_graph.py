"""Project the private Frameworks graph from current editorial and review records."""

from contextlib import closing
from hashlib import sha256
import re

from anki_evidence.workbench import read_only


def evidence_content(reviews, source, claim_id, citation):
    notes, passages = [], []
    for locator in citation["locators"]:
        extraction, element = locator["extraction_id"], locator["element_id"]
        matching = reviews.execute("""
            SELECT r.rationale FROM reviews r JOIN candidates k USING(candidate_id)
            WHERE r.claim_id=? AND r.stance='supports' AND k.zotero_item_key=?
              AND k.document_id=? AND k.local_page=? AND k.extraction_id=? AND k.element_id=?
            ORDER BY r.reviewed_at,r.review_id
        """, (claim_id, citation["zotero_item_key"], citation["document_sha256"],
              citation["pdf_page"], extraction, element)).fetchall()
        if not matching:
            continue
        for (note,) in matching:
            note = " ".join(note.split())
            if note and note not in notes:
                notes.append(note)
        row = source.execute("""
            SELECT content FROM elements WHERE extraction_id=? AND element_id=? AND local_page=? AND kind='text'
        """, (extraction, element, citation["pdf_page"])).fetchone()
        passage = " ".join(row[0].split()) if row and row[0] else ""
        if passage and passage not in passages:
            passages.append(passage)
    return {"page_notes": notes, "passages": passages}


def project_graph(feed, *, include_evidence=True):
    """Return the public-to-local-browser projection plus server-only PDF locators."""
    concepts, assignments, profiles = feed.graph_topics
    graph = feed.graph_queue
    posts = feed.study_posts()
    nodes, edges, originals = {}, set(), {}
    post_claims, post_topics, page_ids = {}, {}, {}
    cited_evidence = []

    def add(kind, key, **fields):
        identifier = f"{kind}:{key}"
        nodes.setdefault(identifier, {"id": identifier, "kind": kind, **fields})
        return identifier

    store = graph.evidence.store
    with closing(store.connect()) as db:
        active = {row[0]: row[1:] for row in db.execute("""
            SELECT a.claim_id,c.fingerprint,c.note_id,c.card_id,c.question,c.answer,
                   (SELECT d.rationale FROM dispositions d WHERE d.claim_id=a.claim_id
                    ORDER BY d.decided_at DESC,d.rowid DESC LIMIT 1)
            FROM claims a JOIN cards c ON c.note_id=a.note_id AND c.fingerprint=a.card_fingerprint
            WHERE a.atomic=1 AND a.status='supported'
            ORDER BY c.note_id,a.rowid
        """)}
        qualifications = {}
        for claim_id, note_id, rationale in db.execute("""
            SELECT a.claim_id,a.note_id,d.rationale
            FROM claims a JOIN cards c ON c.note_id=a.note_id AND c.fingerprint=a.card_fingerprint
            JOIN dispositions d ON d.disposition_id=(SELECT latest.disposition_id FROM dispositions latest
                WHERE latest.claim_id=a.claim_id ORDER BY latest.decided_at DESC,latest.rowid DESC LIMIT 1)
            WHERE a.atomic=1 AND a.status='qualified' AND d.status='qualified'
            ORDER BY a.note_id,a.rowid
        """):
            if store.effective_status(graph.evidence.source_db, db, claim_id, "qualified") == "qualified":
                qualifications.setdefault(note_id, []).append(rationale)
    by_claim = {}
    for post in posts:
        for profile in post.get("concepts", ()):
            post_topics.setdefault(profile["id"], []).append(post)
        for claim in post["claims"]:
            by_claim[claim["claim_id"]] = claim
            post_claims.setdefault(claim["claim_id"], []).append(post)

    unassigned = 0
    for claim_id, (fingerprint, note_id, card_id, question, answer, rationale) in active.items():
        claim = by_claim.get(claim_id) if graph is feed.queue else None
        if claim is None:
            try:
                [claim] = graph.material([claim_id])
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
        if note_id in feed.proposed_notes:
            card = add("anki_proposal", sha256(str(note_id).encode()).hexdigest(), label=question, answer=answer)
            edges.add((target, "PROPOSED_PRACTICE", card))
        else:
            card = add("anki", card_id, label=question, answer=answer, note_id=str(note_id), card_id=str(card_id),
                       qualifications=qualifications.get(note_id, []))
            edges.add((target, "PRACTICED_BY", card))
        direct_posts = post_claims.get(claim_id)
        related_posts = post_topics.get(tags[0], ()) if tags and not direct_posts else ()
        for post in direct_posts or related_posts:
            revision = post["revision"]
            article = add("post", revision, label=post["title"], revision=revision)
            edges.add((target, "TAUGHT_IN" if direct_posts else "RELATED_POST", article))
        for cite in claim["citations"]:
            item, document, page = cite["zotero_item_key"], cite["document_sha256"], cite["pdf_page"]
            key = sha256(f"{item}:{document}:{page}".encode()).hexdigest()
            metadata = feed.bibliography.get((item, document), {})
            source = add("pdf", key, label=cite["title"], page=page, **metadata)
            edges.add((target, "SUPPORTED_BY", source))
            page_ids[claim_id, item, page] = source
            originals.setdefault(key, (claim_id, cite))
            if include_evidence:
                cited_evidence.append((target, source, claim_id, cite))

    if cited_evidence:
        with closing(store.connect()) as reviews, closing(read_only(graph.evidence.source_db)) as source_db:
            for target, source, claim_id, cite in cited_evidence:
                nodes[target].setdefault("evidence", {})[source] = evidence_content(reviews, source_db, claim_id, cite)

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
                                          **({"interpretation": example["interpretation"]} if "interpretation" in example else {}),
                                          "sources": example_sources}
    counts = {kind: sum(node["kind"] == kind for node in nodes.values())
              for kind in ("concept", "claim", "pdf", "post", "anki")}
    return {"nodes": list(nodes.values()),
            "edges": [{"from": start, "relation": predicate, "to": end}
                      for start, predicate, end in sorted(edges)],
            "counts": counts, "unassigned": unassigned,
            "proposed_anki": sum(node["kind"] == "anki_proposal" for node in nodes.values())}, originals


def original_pdf(feed, key):
    """Resolve a current graph page to the verified local attachment."""
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        return None
    _, originals = project_graph(feed, include_evidence=False)
    row = originals.get(key)
    if row is None:
        return None
    claim, cite = row
    evidence = feed.graph_queue.evidence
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
