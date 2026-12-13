"""Small model interface for phase 2: schema-enforced JSON from a local runtime.

A drafting model takes chat messages and a JSON schema and returns a parsed
object that matches the schema. ``OllamaModel`` asks a local Ollama server
(loopback only) to enforce the schema during generation (Ollama structured
outputs, which compile the schema to a llama.cpp grammar), and the result is
validated again here. ``ScriptedModel`` is the deterministic offline stand-in
that the tests use.

Every call can go through ``CachedModel``, which stores the response in the
store's ``model_calls`` table under the SHA-256 of the full request (model ID,
messages, schema and options). Decoding is greedy with a fixed seed, so a
cached response is the response a rerun would get; reruns after an
interruption do not repeat finished calls.
"""

from __future__ import annotations

from hashlib import sha256
import json
import time
from typing import Callable, Protocol
from urllib import request as urlrequest
from urllib.parse import urlparse

from .store import canonical, now

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class SchemaError(ValueError):
    pass


def validate(value, schema: dict, path: str = "$") -> None:
    """Check the JSON-schema subset used by the phase 2 prompts (object, array, string, integer, boolean, enum)."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            raise SchemaError(f"{path}: expected object")
        for key in schema.get("required", []):
            if key not in value:
                raise SchemaError(f"{path}: missing {key}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(properties)
            if extra:
                raise SchemaError(f"{path}: unexpected {sorted(extra)}")
        for key, item in value.items():
            if key in properties:
                validate(item, properties[key], f"{path}.{key}")
    elif kind == "array":
        if not isinstance(value, list):
            raise SchemaError(f"{path}: expected array")
        for index, item in enumerate(value):
            validate(item, schema.get("items", {}), f"{path}[{index}]")
    elif kind == "string":
        if not isinstance(value, str):
            raise SchemaError(f"{path}: expected string")
    elif kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise SchemaError(f"{path}: expected integer")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise SchemaError(f"{path}: expected boolean")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{path}: {value!r} not in {schema['enum']}")


class DraftModel(Protocol):
    model_id: str

    def generate(self, messages: list[dict], schema: dict) -> dict: ...


class OllamaModel:
    """A model served by a local Ollama (``/api/chat`` with ``format`` = JSON schema).

    Only loopback hosts are accepted, so source text cannot leave the machine
    through this class. The model ID records the model's digest, so a changed
    download changes the method hash of every stage that used it.
    """

    def __init__(self, name: str, *, host: str = "http://127.0.0.1:11434", options: dict | None = None,
                 think: bool | None = False, timeout: float = 600.0):
        if urlparse(host).hostname not in LOOPBACK:
            raise ValueError("OllamaModel only talks to a loopback host")
        self.name, self.host, self.timeout, self.think = name, host.rstrip("/"), timeout, think
        self.options = {"temperature": 0, "seed": 0, "num_ctx": 8192, **(options or {})}
        self.digest = self._digest()
        self.model_id = f"ollama:{name}@{self.digest[:12]}"

    def _post(self, path: str, payload: dict) -> dict:
        data = json.dumps(payload).encode()
        call = urlrequest.Request(self.host + path, data=data, headers={"Content-Type": "application/json"})
        with urlrequest.urlopen(call, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def _digest(self) -> str:
        with urlrequest.urlopen(self.host + "/api/tags", timeout=30) as response:
            for model in json.loads(response.read().decode("utf-8")).get("models", []):
                if model.get("name") == self.name or model.get("model") == self.name:
                    return model["digest"]
        raise LookupError(f"Model {self.name} is not available in the local Ollama")

    def describe(self) -> dict:
        return {"runtime": "ollama", "name": self.name, "digest": self.digest, "options": self.options,
                "think": self.think}

    def generate(self, messages: list[dict], schema: dict) -> dict:
        payload = {"model": self.name, "messages": messages, "format": schema, "stream": False,
                   "options": self.options}
        if self.think is not None:
            payload["think"] = self.think
        reply = self._post("/api/chat", payload)
        value = json.loads(reply["message"]["content"])
        validate(value, schema)
        return value


class ScriptedModel:
    """Deterministic offline model for tests: ``responder(messages, schema) -> dict``."""

    def __init__(self, responder: Callable[[list[dict], dict], dict], model_id: str = "scripted:test"):
        self.responder, self.model_id, self.calls = responder, model_id, 0

    def describe(self) -> dict:
        return {"runtime": "scripted", "name": self.model_id}

    def generate(self, messages: list[dict], schema: dict) -> dict:
        self.calls += 1
        value = self.responder(messages, schema)
        validate(value, schema)
        return value


def request_key(model, messages: list[dict], schema: dict) -> str:
    """The ``model_calls`` key of one request: SHA-256 of the model, its description, the messages and the schema."""
    return sha256(canonical({"model": model.model_id, "describe": model.describe(), "messages": messages,
                             "schema": schema}).encode()).hexdigest()


class CachedModel:
    """Wrap a model with the store's ``model_calls`` cache."""

    def __init__(self, model, db):
        self.model, self.db = model, db
        self.model_id = model.model_id
        self.hits = self.misses = 0

    def describe(self) -> dict:
        return self.model.describe()

    def generate(self, messages: list[dict], schema: dict) -> dict:
        key = request_key(self.model, messages, schema)
        row = self.db.execute("SELECT response_json FROM model_calls WHERE request_sha256=?", (key,)).fetchone()
        if row is not None:
            self.hits += 1
            return json.loads(row[0])
        clock = time.perf_counter()
        value = self.model.generate(messages, schema)
        self.misses += 1
        # Committed at once, so an interrupted run keeps its finished calls. Stages that use this
        # cache make all model calls before writing any of their own rows, so the commit never
        # publishes a partial stage.
        self.db.execute("INSERT OR REPLACE INTO model_calls VALUES (?,?,?,?,?)",
                        (key, self.model_id, canonical(value), round((time.perf_counter() - clock) * 1000), now()))
        self.db.commit()
        return value
