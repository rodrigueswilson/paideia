"""Project existing post and graph responses into one feed without new claims."""

from __future__ import annotations

from collections import defaultdict

from .corrections import apply_corrections


def project_feed(posts_payload: dict, graph: dict) -> dict:
    posts = posts_payload.get("posts")
    nodes = graph.get("nodes")
    edges = graph.get("edges")
    if not isinstance(posts, list) or not isinstance(nodes, list) or not isinstance(edges, list):
        raise ValueError("Frameworks feed or graph has an invalid shape")

    by_id = {node.get("id"): node for node in nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}

    def pdf_source(node_id: str) -> dict | None:
        node = by_id.get(node_id)
        if not node or node.get("kind") != "pdf":
            return None
        return {
            "label": node.get("label", ""), "authors": node.get("authors", []),
            "year": node.get("year"), "page": node.get("page"),
            "book_pdf_page": node.get("book_pdf_page"),
            "printed_page": node.get("printed_page"), "pdf_id": node_id,
        }
    concepts_for_claim = defaultdict(list)
    sources_for_claim = defaultdict(list)
    claims_for_concept = defaultdict(list)
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        from_id, to_id, relation = edge.get("from"), edge.get("to"), edge.get("relation")
        source = by_id.get(from_id)
        target = by_id.get(to_id)
        if not source or not target:
            continue
        if relation == "ABOUT" and source.get("kind") == "claim" and target.get("kind") == "concept":
            concepts_for_claim[from_id].append({"id": to_id, "label": target.get("label", "")})
            claims_for_concept[to_id].append(from_id)
        elif relation in {"SUPPORTED_BY", "REVIEWED_AGAINST"} and source.get("kind") == "claim" and target.get("kind") == "pdf":
            sources_for_claim[from_id].append(pdf_source(to_id))

    result_posts = []
    for post in posts:
        if not isinstance(post, dict) or not isinstance(post.get("id"), str):
            continue
        result_posts.append({
            "type": "post", "id": post["id"], "title": post.get("title", ""),
            "objective": post.get("objective", ""), "prompt": post.get("prompt", ""),
            "claims": post.get("claims", []), "concepts": post.get("concepts", []),
        })

    result_claims = []
    result_concepts = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        kind = node.get("kind")
        if kind == "claim" and node.get("status") in {"supported", "qualified"}:
            claim_id = node.get("id")
            if not isinstance(claim_id, str):
                continue
            result_claims.append({
                "type": "claim", "id": claim_id, "text": node.get("label", ""),
                "status": node["status"], "concepts": concepts_for_claim[claim_id],
                "sources": sources_for_claim[claim_id],
            })
        elif kind == "concept":
            concept_id = node.get("id")
            if not isinstance(concept_id, str):
                continue
            profile = node.get("profile")
            if isinstance(profile, dict):
                example = profile.get("example")
                profile = {
                    "definition": profile.get("definition", ""),
                    "sources": [item for source_id in (profile.get("sources") or [])
                                if (item := pdf_source(source_id)) is not None],
                    "example": ({
                        "kind": example.get("kind"), "text": example.get("text", ""),
                        "interpretation": example.get("interpretation", ""),
                        "sources": [item for source_id in (example.get("sources") or [])
                                    if (item := pdf_source(source_id)) is not None],
                    } if isinstance(example, dict) else None),
                    "practice": profile.get("practice", ""),
                }
            else:
                profile = None
            result_concepts.append({
                "type": "concept", "id": concept_id, "title": node.get("label", ""),
                "profile": profile, "claim_count": len(set(claims_for_concept[concept_id])),
            })

    apply_corrections(result_posts, result_claims, result_concepts)
    result_claims.sort(key=lambda row: row["text"].casefold())
    result_concepts.sort(key=lambda row: (row["profile"] is None, row["title"].casefold()))
    stream = []
    for index in range(max(len(result_posts), len(result_claims), len(result_concepts), 0)):
        for group in (result_posts, result_claims, result_concepts):
            if index < len(group):
                stream.append(group[index])
    return {
        "counts": {"post": len(result_posts), "claim": len(result_claims), "concept": len(result_concepts)},
        "items": stream,
        "ordering": "Approved posts, reviewed claims and current concepts interleaved in source order or alphabetical order; no personalization or mastery inference.",
    }
