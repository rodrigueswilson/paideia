"""Read the editorial handoff for the local study reader."""

import json
from pathlib import Path
import re

from anki_evidence.posts import PostQueue
from anki_evidence.concepts import load_topics
from anki_evidence.queue import ReviewQueue
from anki_evidence.source_claims import Registry
from anki_evidence.workbench import ReviewStore


class PrivateFeed:
    def __init__(self, queue, bibliography, topics=None, *, graph_queue=None, graph_topics=None,
                 include_graph_posts=False, proposed_notes=(), retired_notes=(), claim_redirects=None):
        self.queue = queue
        self.bibliography = bibliography
        self.topics = topics
        self.graph_queue = graph_queue or queue
        self.graph_topics = graph_topics or topics
        self.include_graph_posts = include_graph_posts
        self.proposed_notes = frozenset(proposed_notes)
        self.retired_notes = frozenset(retired_notes)
        self.claim_redirects = claim_redirects or {}

    def study_posts(self, *, review_needed=None):
        stale = {}
        posts = self.queue.feed(source_review=stale)
        if self.include_graph_posts and self.graph_queue is not self.queue:
            posts += self.graph_queue.feed(source_review=stale)
        by_revision = {post["revision"]: post for post in posts}
        stale = {revision: entry for revision, entry in stale.items() if revision not in by_revision}
        # A stale replacement in either evidence view must not revive its predecessor.
        approved = list(by_revision.values()) + [post for post, _ in stale.values()]
        superseded = {revision for post in approved for revision in self.previous_revisions(post)}
        if review_needed is not None:
            review_needed.update({revision: reason for revision, (_, reason) in stale.items()
                                  if revision not in superseded})
        return [post for revision, post in by_revision.items() if revision not in superseded]

    def previous_revisions(self, post):
        revisions = []
        while previous := post.get("supersedes"):
            revisions.append(previous)
            post, *_ = self.queue.get(previous)
        return revisions


def load_bibliography(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("Expected a list of verified bibliography entries")
    result = {}
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("Invalid verified bibliography entry")
        item, document = row.get("zotero_item_key"), row.get("document_sha256")
        authors, year = row.get("authors"), row.get("year")
        if (not isinstance(item, str) or not item.strip()
                or not isinstance(document, str) or not re.fullmatch(r"[a-f0-9]{64}", document)
                or not isinstance(authors, list) or not authors
                or not all(isinstance(author, str) and author.strip() for author in authors)
                or type(year) is not int or not 1000 <= year <= 9999
                or (item, document) in result):
            raise ValueError("Each citation needs unique source identity, author names, and publication year")
        result[item, document] = {"authors": [author.strip() for author in authors], "year": year}
    return result


def open_private_feed(config_path: Path) -> PrivateFeed:
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict):
        raise ValueError("Expected a private feed configuration object")
    base = config_path.resolve().parent

    def file(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Expected a file path in the private feed configuration")
        path = (base / value).resolve(strict=True)
        if not path.is_file():
            raise ValueError("Private feed configuration paths must be files")
        return path

    manifests = config.get("manifests")
    if not isinstance(manifests, list) or not manifests:
        raise ValueError("Provide at least one private source manifest")
    manifests = [file(path) for path in manifests]
    evidence = ReviewQueue(
        ReviewStore(file(config.get("review_db")), readonly=True),
        file(config.get("source_db")), manifests,
    )
    topics = load_topics(file(config["graph_topics"])) if "graph_topics" in config else None
    editorial_db = file(config.get("editorial_db"))
    registry_path = file(config["source_claims"]) if "source_claims" in config else None
    registry = Registry(registry_path, evidence) if registry_path else None
    queue = PostQueue(editorial_db, evidence, readonly=True, topics=topics, registry=registry)
    graph_queue = graph_topics = None
    include_graph_posts = config.get("include_graph_posts", False)
    proposed_notes = config.get("proposed_anki_notes", [])
    retired_notes = config.get("retired_proposal_notes", [])
    redirects = config.get("legacy_claim_redirects", {})
    if (type(include_graph_posts) is not bool or not isinstance(proposed_notes, list)
            or not isinstance(retired_notes, list)
            or any(type(note) is not int or note <= 0 for note in proposed_notes + retired_notes)
            or set(proposed_notes) & set(retired_notes)
            or not isinstance(redirects, dict)
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", key)
                   or not re.fullmatch(r"[a-f0-9]{64}", value) for key, value in redirects.items())):
        raise ValueError("Invalid private graph publication settings")
    if "graph_review_db" in config or "graph_claim_topics" in config:
        graph_topics = load_topics(file(config.get("graph_claim_topics")))
        graph_evidence = ReviewQueue(ReviewStore(file(config.get("graph_review_db")), readonly=True),
                                     evidence.source_db, manifests)
        graph_registry = Registry(registry_path, graph_evidence) if registry_path else None
        graph_queue = PostQueue(editorial_db, graph_evidence, readonly=True, topics=graph_topics,
                                registry=graph_registry)
    return PrivateFeed(queue, load_bibliography(file(config.get("bibliography"))), topics,
                       graph_queue=graph_queue, graph_topics=graph_topics, include_graph_posts=include_graph_posts,
                       proposed_notes=proposed_notes, retired_notes=retired_notes, claim_redirects=redirects)


def reader_posts(feed, *, review_needed=None):
    """Project the approved handoff into text and citations consumed by the reader."""
    def group_citations(citations):
        groups = {}
        for cite in citations:
            key = cite["zotero_item_key"], cite["document_sha256"]
            if key not in groups:
                metadata = feed.bibliography.get(key)
                if metadata is None:
                    raise ValueError("Missing verified authors and year for a cited PDF")
                groups[key] = {**metadata, "title": cite["title"], "pages": set()}
            groups[key]["pages"].add(cite["pdf_page"])
        result = []
        for (item, document), cite in groups.items():
            pages = sorted(cite["pages"])
            mapped = [feed.graph_queue.evidence.citation_pages(item, document, page) for page in pages]
            if any(mapped) and not all(mapped):
                raise ValueError("Incomplete chapter page mapping")
            row = {**cite, "pages": pages}
            if all(mapped):
                row.update(chapter_pages=pages, book_pages=[page["book_pdf_page"] for page in mapped],
                           printed_pages=[page["printed_page"] for page in mapped])
            result.append(row)
        return result

    return [{
        "id": post["revision"], "title": post["title"], "objective": post["objective"],
        "prompt": post["prompt"], "supersedes": post.get("supersedes"), "previous_revisions": feed.previous_revisions(post),
        "concepts": [{**concept, "citations": group_citations(concept["citations"]),
                      "example": {**concept["example"],
                                  "citations": group_citations(concept["example"]["citations"])}}
                     for concept in post.get("concepts", [])],
        "claims": [{
            "text": claim["text"], "citations": group_citations(claim["citations"]),
        } for claim in post["claims"]],
    } for post in feed.study_posts(review_needed=review_needed)]
