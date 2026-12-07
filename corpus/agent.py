"""A drafter that answers through files: an agent session instead of a local runtime (D-035).

The candidates stage asks its model three things per paragraph (select,
disambiguate, decompose), and each answer decides the next question. An agent
session cannot be called like a local server, so the exchange goes through
files, in rounds:

1. ``pending_requests`` walks the selected paragraphs with the cached model.
   A request already answered in ``model_calls`` is replayed; the first
   unanswered request of a paragraph is recorded as pending and that paragraph
   stops there. Nothing is written to the store and no run is recorded.
2. ``write_requests`` saves the pending requests (messages and schema, the same
   prompts and inputs a local model gets) for the agent.
3. ``import_answers`` checks each answer against its request's schema and
   stores it in ``model_calls`` under the same request hash that
   ``corpus.models.CachedModel`` looks up.

Three rounds cover the three steps. When no request is pending, the ordinary
candidates stage runs with ``AgentModel`` and every call is a cache hit, so the
agent's claims are grounded, checked, stored and exported by the same code as
a local model's. If a request is still unanswered, ``AgentModel`` raises
``PendingRequest`` and the stage writes no candidate rows.

The files hold source text and belong under the Git-ignored ``data/``.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import candidates
from .models import CachedModel, SchemaError, request_key, validate
from .store import canonical, now

REQUESTS_SCHEMA = "paideia.corpus.agent-requests/1"
ANSWERS_SCHEMA = "paideia.corpus.agent-answers/1"
STEPS = (("select", candidates.SELECT_SCHEMA), ("disambiguate", candidates.DISAMBIGUATE_SCHEMA),
         ("decompose", candidates.DECOMPOSE_SCHEMA))


class PendingRequest(Exception):
    """A request the agent has not answered yet."""

    def __init__(self, key: str, messages: list[dict], schema: dict):
        super().__init__(f"Request {key[:12]} has no agent answer yet")
        self.key, self.messages, self.schema = key, messages, schema


class AgentModel:
    """A drafter whose answers are imported from an agent session; it never generates anything itself.

    ``model_id`` names the agent and its model version, e.g.
    ``claude-code:claude-opus-5-5``, and is recorded in ``runs.model_id``.
    """

    def __init__(self, model_id: str):
        if not model_id.strip() or ":" not in model_id:
            raise ValueError("An agent model ID names the agent and its model, e.g. claude-code:claude-opus-5-5")
        self.model_id = model_id

    def describe(self) -> dict:
        return {"runtime": "agent-files", "name": self.model_id}

    def generate(self, messages: list[dict], schema: dict) -> dict:
        raise PendingRequest(request_key(self, messages, schema), messages, schema)


def step_of(schema: dict) -> str:
    for name, known in STEPS:
        if canonical(schema) == canonical(known):
            return name
    raise SchemaError("Not a candidates-stage schema")


def pending_requests(db, model: AgentModel, extraction_id: str, node_ids=None, params: dict | None = None) -> dict:
    """The next unanswered request of every selected paragraph, without writing anything."""
    params = {**candidates.DEFAULT_PARAMS, **(params or {})}
    units = candidates.paragraph_units(db, extraction_id, tuple(params["paragraph_labels"]))
    cached = CachedModel(model, db)
    requests, done = [], 0
    for context in candidates.contexts(units, node_ids, params["neighbour_chars"]):
        try:
            candidates.draft(cached, context)
            done += 1
        except PendingRequest as pending:
            requests.append({"key": pending.key, "extraction_id": extraction_id, "node_id": context["node_id"],
                             "step": step_of(pending.schema), "messages": pending.messages, "schema": pending.schema})
    return {"model_id": model.model_id, "paragraphs": done + len(requests), "complete": done,
            "requests": requests, "answered_calls": cached.hits}


def write_requests(path: Path, model: AgentModel, batches: list[dict]) -> dict:
    """Save pending requests from one or more extractions; refuses to overwrite a file."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    requests = [request for batch in batches for request in batch["requests"]]
    data = {"schema": REQUESTS_SCHEMA, "model_id": model.model_id, "describe": model.describe(),
            "created_at": now(), "requests": requests}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    steps: dict[str, int] = {}
    for request in requests:
        steps[request["step"]] = steps.get(request["step"], 0) + 1
    return {"written": len(requests), "steps": steps}


def import_answers(db, requests_path: Path, answers_path: Path) -> dict:
    """Store schema-valid answers in ``model_calls``; report the ones that fail and leave them pending.

    An answer must belong to a request in the given requests file, and the
    request's hash is recomputed from its messages and schema, so an answer
    cannot land under another request's key. An existing different answer is
    never overwritten.
    """
    asked = json.loads(Path(requests_path).read_text(encoding="utf-8"))
    given = json.loads(Path(answers_path).read_text(encoding="utf-8"))
    if asked.get("schema") != REQUESTS_SCHEMA or given.get("schema") != ANSWERS_SCHEMA:
        raise ValueError("Unexpected requests or answers file schema")
    if given.get("model_id") != asked["model_id"]:
        raise ValueError("The answers name another model than the requests")
    model = AgentModel(asked["model_id"])
    by_key = {request["key"]: request for request in asked["requests"]}
    answers = given.get("answers", {})
    durations = given.get("duration_ms", {})
    stored, unchanged, errors = 0, 0, []
    for key, answer in answers.items():
        request = by_key.get(key)
        if request is None:
            errors.append({"key": key, "error": "not a request in this file"})
            continue
        if request_key(model, request["messages"], request["schema"]) != key:
            errors.append({"key": key, "error": "request hash does not match its messages"})
            continue
        try:
            validate(answer, request["schema"])
        except SchemaError as error:
            errors.append({"key": key, "error": str(error)})
            continue
        row = db.execute("SELECT response_json FROM model_calls WHERE request_sha256=?", (key,)).fetchone()
        if row is not None:
            if row[0] != canonical(answer):
                errors.append({"key": key, "error": "a different answer is already stored"})
            else:
                unchanged += 1
            continue
        duration = durations.get(key)
        db.execute("INSERT INTO model_calls VALUES (?,?,?,?,?)",
                   (key, model.model_id, canonical(answer), duration if isinstance(duration, int) else None, now()))
        stored += 1
    db.commit()
    missing = sorted(set(by_key) - set(answers))
    return {"requests": len(by_key), "stored": stored, "unchanged": unchanged, "missing": len(missing),
            "errors": errors}


__all__ = ["AgentModel", "PendingRequest", "pending_requests", "write_requests", "import_answers", "step_of"]
