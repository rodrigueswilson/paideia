"""Read the editorial handoff for the local study reader."""

import json
from pathlib import Path

from anki_evidence.posts import PostQueue
from anki_evidence.queue import ReviewQueue
from anki_evidence.workbench import ReviewStore


def open_private_feed(config_path: Path) -> PostQueue:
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
    evidence = ReviewQueue(
        ReviewStore(file(config.get("review_db")), readonly=True),
        file(config.get("source_db")), [file(path) for path in manifests],
    )
    return PostQueue(file(config.get("editorial_db")), evidence, readonly=True)


def reader_posts(queue):
    """Project the approved handoff into text and citations consumed by the reader."""
    return [{
        "id": post["revision"], "title": post["title"], "objective": post["objective"],
        "prompt": post["prompt"], "claims": [{
            "text": claim["text"], "citations": [
                {"title": cite["title"], "page": cite["pdf_page"]} for cite in claim["citations"]
            ],
        } for claim in post["claims"]],
    } for post in queue.feed()]
