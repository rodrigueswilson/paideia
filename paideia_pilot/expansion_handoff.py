"""Link a source expansion to verified live Anki additions and their approved posts."""

import argparse
from pathlib import Path

from anki_evidence.concepts import load_topics
from anki_evidence.edit_workflow import backup, load, write_json
from anki_evidence.expansion import applied_bindings, record_source_reviews
from anki_evidence.posts import PostQueue
from anki_evidence.queue import ReviewQueue
from anki_evidence.workbench import ReviewStore

from .frameworks_graph import project_graph
from .private_feed import open_private_feed, reader_posts


def reviewed_material(path):
    reviews = {}
    for concept in load(path)["concepts"]:
        for field in ("definition", "example"):
            text = concept[field]
            if text in reviews:
                raise ValueError("Source expansion statements must be distinct")
            refs = concept[f"{field}_refs"]
            if not refs:
                raise ValueError("Each live statement needs a checked original PDF page")
            reviews[text] = {"rationale": "Original PDF support transferred from the exact reviewed preview. "
                             + refs[0]["note"], "evidence": refs}
    return reviews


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
    old_cards, live_cards, claims, mapping = applied_bindings(preview_run, live_run, review_db)
    if {card["note_id"] for card in old_cards} != feed.proposed_notes:
        raise ValueError("The configured graph proposals differ from the approved expansion batch")
    original_claims = {claim["claim_id"]: claim for claim in feed.graph_queue.material(mapping)}
    live_evidence = ReviewQueue(ReviewStore(review_db), feed.graph_queue.evidence.source_db, [])
    live_evidence.attachments = feed.graph_queue.evidence.attachments
    record_source_reviews(live_evidence, claims, reviewed_material(material_path), editor)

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
    posts = PostQueue(editorial, live_evidence, topics=load_topics(topic_path))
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
    staged = original | {"editorial_db": str(editorial), "graph_review_db": str(review_db.resolve()),
                         "graph_claim_topics": str(topic_path), "proposed_anki_notes": [], "include_graph_posts": True}
    candidate_config = staged | {key: str(config_path.parent / staged[key])
                                 for key in ("review_db", "source_db", "bibliography", "graph_topics")}
    candidate_config["manifests"] = [str(config_path.parent / path) for path in staged["manifests"]]
    write_json(candidate, candidate_config)
    updated = open_private_feed(candidate)
    graph, _ = project_graph(updated)
    published_posts = {post["id"] for post in reader_posts(updated)}
    if not set(replacements.values()) <= published_posts:
        raise ValueError("The revised posts did not pass the reader handoff")
    prior, _ = project_graph(feed)
    expected_counts = prior["counts"] | {"anki": prior["counts"]["anki"] + len(live_cards)}
    if graph["counts"] != expected_counts or graph["proposed_anki"] != 0:
        raise ValueError("The graph lost approved content or did not replace all proposals")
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
    for option in ("config", "preview-run", "live-run", "review-db", "material"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--editor", required=True)
    parser.add_argument("--activate", action="store_true")
    args = parser.parse_args()
    result = rebind(args.config, args.preview_run, args.live_run, args.review_db, args.material, args.editor,
                    activate=args.activate)
    print(f"Verified {len(result['live_cards'])} live cards, {len(result['claims'])} claims and "
          f"{len(result['revised_posts'])} post revisions.")


if __name__ == "__main__":
    main()
