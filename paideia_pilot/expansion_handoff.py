"""Link a source expansion to verified live Anki additions and their approved posts."""

import argparse
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from anki_evidence.concepts import load_topics
from anki_evidence.edit_workflow import backup, load, write_json
from anki_evidence.expansion import applied_bindings, record_source_reviews, verified_additions
from anki_evidence.posts import PostQueue
from anki_evidence.queue import ReviewQueue
from anki_evidence.source_claims import Registry
from anki_evidence.workbench import ReviewStore, digest

from .frameworks_graph import project_graph
from .private_feed import open_private_feed, reader_posts


def reviewed_material(path):
    data = load(path)
    if isinstance(data.get("claims"), dict):
        return data["claims"]
    if "concepts" not in data:
        return data  # Chapter staging exports one review per exact statement.
    reviews = {}
    for concept in data["concepts"]:
        for field in ("definition", "example"):
            if field == "example" and not concept.get("example_refs"):
                continue  # An illustrative example is not a reviewable claim.
            text = concept[field]
            if text in reviews:
                raise ValueError("Source expansion statements must be distinct")
            refs = concept[f"{field}_refs"]
            if not refs:
                raise ValueError("Each live statement needs a checked original PDF page")
            reviews[text] = {"rationale": "Original PDF support transferred from the exact reviewed preview. "
                             + refs[0]["note"], "evidence": refs}
    return reviews


def scoped_proposals(feed, cards):
    """Match a rehearsal to currently configured proposals by fields and exact claim set."""
    stored = {}
    with closing(feed.graph_queue.evidence.store.connect()) as db:
        for note, fingerprint, claim, statement in db.execute("""
            SELECT c.note_id,c.fingerprint,a.claim_id,a.statement FROM cards c JOIN claims a
            ON a.note_id=c.note_id AND a.card_fingerprint=c.fingerprint
            WHERE a.atomic=1 AND a.kind='paraphrase'"""):
            if note in feed.proposed_notes:
                stored.setdefault((note, fingerprint), {})[statement] = claim
    notes, claims = set(), {}
    for card in cards:
        fingerprint = digest("\x1f".join(card["fields"]))
        statements = set(card["revised_claims"])
        matches = [(note, mapped) for (note, hashed), mapped in stored.items()
                   if hashed == fingerprint and mapped.keys() == statements]
        if len(matches) != 1 or matches[0][0] in notes or statements & claims.keys():
            raise ValueError("Approved batch does not match a unique configured proposal by wording and claims")
        note, mapped = matches[0]
        notes.add(note)
        claims.update(mapped)
    if not notes:
        raise ValueError("No proposals are in scope")
    return notes, claims


def handoff_readiness(config_path, preview_run, material_path):
    feed = open_private_feed(config_path)
    _, cards = verified_additions(preview_run)
    notes, claims = scoped_proposals(feed, cards)
    reviews = reviewed_material(material_path)
    if claims.keys() != reviews.keys() or any(not row["rationale"].strip() or not row["evidence"]
                                              for row in reviews.values()):
        raise ValueError("The batch requires exactly one reviewed material record per claim")
    verify_review_scope(feed, claims, reviews)
    reader_posts(feed)
    return {"ready": True, "batch_proposals": len(notes), "unrelated_proposals": len(feed.proposed_notes - notes)}


def verify_review_scope(feed, claims, reviews):
    materials = feed.graph_queue.material(claims.values())
    for claim in materials:
        expected = {(cite["zotero_item_key"], cite["document_sha256"], cite["pdf_page"],
                     loc["extraction_id"], loc["element_id"])
                    for cite in claim["citations"] for loc in cite["locators"]}
        supplied = {(ref["item"], ref["document"], ref["page"], ref["extraction"], ref["element"])
                    for ref in reviews[claim["text"]]["evidence"]}
        if expected != supplied:
            raise ValueError("The batch must preserve each exact approved source evidence locator")
    return {claim["claim_id"]: claim for claim in materials}


def rebind(config_path, preview_run, live_run, review_db, material_path, editor, *, activate=False):
    config_path = config_path.resolve(strict=True)
    output = live_run.resolve(strict=True).parent
    original = load(config_path)
    previous_config = output / "previous-app-config.json"
    if not editor.strip():
        raise ValueError("The editorial decision needs a reviewer")
    if previous_config.exists() and load(previous_config) != original:
        raise ValueError("The preview configuration changed during the handoff")
    feed = open_private_feed(config_path)
    old_cards, live_cards, claims, _ = applied_bindings(preview_run, live_run, review_db)
    approved_notes, old_claims = scoped_proposals(feed, old_cards)
    remaining = feed.proposed_notes - approved_notes
    mapping = {old_claims[text]: new for text, new in claims.items()}
    reviews = reviewed_material(material_path)
    if old_claims.keys() != reviews.keys():
        raise ValueError("Review material must cover exactly the approved batch")
    original_claims = verify_review_scope(feed, old_claims, reviews)
    live_evidence = ReviewQueue(ReviewStore(review_db), feed.graph_queue.evidence.source_db, [])
    live_evidence.attachments = feed.graph_queue.evidence.attachments
    live_evidence.book_pages = feed.graph_queue.evidence.book_pages
    record_source_reviews(live_evidence, claims, reviews, editor)

    topics = load(config_path.parent / original["graph_claim_topics"])
    for old, new in mapping.items():
        if old != new:
            topics["claims"][new] = topics["claims"].pop(old)
    for profile in topics.get("profiles", {}).values():
        for ref in profile["definition_sources"] + profile["example"].get("sources", []):
            ref["claim_id"] = mapping.get(ref["claim_id"], ref["claim_id"])
    topic_path = output / "graph-topics.json"
    write_json(topic_path, topics)
    editorial = output / "editorial.sqlite"
    if not editorial.exists():
        backup(feed.queue.path, editorial)
    registry = Registry(feed.graph_queue.registry.path, live_evidence) if feed.graph_queue.registry else None
    posts = PostQueue(editorial, live_evidence, topics=load_topics(topic_path), registry=registry)
    live_claims = {claim["claim_id"]: claim for claim in posts.material(mapping.values())}
    for old, new in mapping.items():
        expected = original_claims[old] | {"claim_id": new,
                                          "card_fingerprint": live_claims[new]["card_fingerprint"]}
        if live_claims[new] != expected:
            raise ValueError("The wording or exact original evidence changed during the live handoff")

    replacements, covered = {}, set()
    for post in feed.study_posts():
        original_ids = [claim["claim_id"] for claim in post["claims"]]
        affected = set(original_ids) & mapping.keys()
        if not affected:
            continue
        covered.update(affected)
        concepts = [profile["id"] for profile in post.get("concepts", ())]
        revision = posts.enqueue(post["title"], post["objective"], post["prompt"],
                                 [mapping.get(cid, cid) for cid in original_ids], concepts=concepts,
                                 supersedes=post["revision"])
        payload, status, *_ = posts.get(revision)
        if payload.get("concepts") != post.get("concepts"):
            raise ValueError("The approved post's concept wording or source pages changed")
        if status == "pending":
            posts.decide(revision, "approved", editor,
                         "Confirmed identical wording and original PDF citations. Rebound reviewed claim IDs to the verified live Anki cards.")
        posts.verify_feed(revision)
        replacements[post["revision"]] = revision
    if covered != mapping.keys():
        raise ValueError("Some approved expansion claims have no corresponding study post")

    candidate = output / "candidate-app-config.json"
    # File references in the source configuration are relative to the active app config.
    live_notes = {card["note_id"] for card in live_cards}
    if remaining & live_notes:
        raise ValueError("A live note ID conflicts with an unrelated configured proposal")
    redirects = {key: mapping.get(value, value) for key, value in feed.claim_redirects.items()}
    redirects.update({old: new for old, new in mapping.items() if old != new})
    staged = original | {"editorial_db": str(editorial), "graph_review_db": str(review_db.resolve()),
                         "graph_claim_topics": str(topic_path), "proposed_anki_notes": sorted(remaining),
                         "retired_proposal_notes": sorted((feed.retired_notes | approved_notes) - live_notes),
                         "legacy_claim_redirects": redirects, "include_graph_posts": True}
    candidate_config = staged | {key: str(config_path.parent / staged[key])
                                 for key in ("review_db", "source_db", "bibliography", "graph_topics")}
    candidate_config["manifests"] = [str(config_path.parent / path) for path in staged["manifests"]]
    if "source_claims" in staged:
        candidate_config["source_claims"] = str(config_path.parent / staged["source_claims"])
    write_json(candidate, candidate_config)
    updated = open_private_feed(candidate)
    graph, _ = project_graph(updated)
    published_posts = {post["id"] for post in reader_posts(updated)}
    if not set(replacements.values()) <= published_posts:
        raise ValueError("The revised posts did not pass the reader handoff")
    prior, _ = project_graph(feed)
    expected_counts = prior["counts"] | {"anki": prior["counts"]["anki"] + len(live_cards)}
    expected_proposals = {f"anki_proposal:{sha256(str(note).encode()).hexdigest()}" for note in remaining}
    actual_proposals = {node["id"] for node in graph["nodes"] if node["kind"] == "anki_proposal"}
    if graph["counts"] != expected_counts or actual_proposals != expected_proposals:
        raise ValueError("The graph lost approved content or changed proposals outside the batch")
    edges = {(edge["from"], edge["relation"], edge["to"]) for edge in graph["edges"]}
    evidence = {node["id"]: node.get("evidence") for node in graph["nodes"] if node["kind"] == "claim"}
    for card in live_cards:
        for text in card["revised_claims"]:
            claim = f"claim:{claims[text]}"
            if (claim, "PRACTICED_BY", f"anki:{card['card_id']}") not in edges:
                raise ValueError("A claim did not link to its exact live card")
            if not evidence.get(claim):
                raise ValueError("A live claim lost its reviewed PDF evidence")
            if not any((claim, "TAUGHT_IN", f"post:{rev}") in edges for rev in replacements.values()):
                raise ValueError("A live claim did not link to its revised study post")
    if activate:
        if load(config_path) != original:
            raise ValueError("The active app configuration changed during the handoff")
        write_json(previous_config, original)
        write_json(config_path, staged)
    summary = {"live_cards": [{"note_id": card["note_id"], "card_id": card["card_id"]} for card in live_cards],
               "claims": mapping, "revised_posts": replacements, "graph_counts": graph["counts"], "activated": activate}
    write_json(output / "linked.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("config", "preview-run", "material"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--live-run", type=Path)
    parser.add_argument("--review-db", type=Path)
    parser.add_argument("--editor")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--activate", action="store_true")
    args = parser.parse_args()
    if args.check_only:
        if args.activate:
            parser.error("--check-only cannot activate")
        print(handoff_readiness(args.config, args.preview_run, args.material))
        return
    if not all((args.live_run, args.review_db, args.editor)):
        parser.error("A live run, review database and editor are required for handoff")
    result = rebind(args.config, args.preview_run, args.live_run, args.review_db, args.material, args.editor,
                    activate=args.activate)
    print(f"Verified {len(result['live_cards'])} live cards, {len(result['claims'])} claims and "
          f"{len(result['revised_posts'])} post revisions.")


if __name__ == "__main__":
    main()
