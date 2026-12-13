"""Installed Docling dependency closure used as extraction provenance.

Keep the traversal and canonical encoding aligned with corpus.convert.
"""

from __future__ import annotations

from hashlib import sha256
import importlib.metadata
import json
import re


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_versions(root: str = "docling") -> dict[str, str]:
    """Installed versions of ``root`` and everything it requires, extras included, for this platform."""
    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    environment = default_environment()
    found, extras_done, todo = {}, set(), [(root, frozenset())]
    while todo:
        name, extras = todo.pop()
        key = _key(name)
        if (key, extras) in extras_done:
            continue
        extras_done.add((key, extras))
        try:
            distribution = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        found[key] = distribution.version
        for text in distribution.requires or []:
            requirement = Requirement(text)
            if requirement.marker and not any(requirement.marker.evaluate({**environment, "extra": extra})
                                              for extra in ("", *extras)):
                continue
            todo.append((requirement.name, frozenset(requirement.extras)))
    return dict(sorted(found.items()))


def canonical_versions(versions: dict[str, str]) -> str:
    return json.dumps(versions, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def versions_sha256(versions: dict[str, str]) -> str:
    return sha256(canonical_versions(versions).encode("utf-8")).hexdigest()
