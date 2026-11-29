"""A small stage runner: record every stage in ``runs`` and skip unchanged work.

A stage is skipped when the latest completed run for the same stage and
subject has the same input hash and method hash, and (when the stage can
report it) the rows it wrote are still the rows in the store. The method hash covers the stage name, its
declared version, its parameters and the source of the module that
implements it, so editing the code invalidates earlier runs automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import inspect
import json
import time
import traceback
from typing import Callable

from .store import canonical, hash_value, now, stable_id


@dataclass(frozen=True)
class Stage:
    name: str
    version: str
    function: Callable  # function(db, subject, params) -> summary dict (must include output_hash)
    params: dict
    output_check: Callable | None = None  # output_check(db, subject) -> hash of the stage's current rows
    model_id: str | None = None  # recorded in runs.model_id; part of the method hash

    def method_hash(self) -> str:
        module = inspect.getmodule(self.function)
        source = inspect.getsource(module) if module else inspect.getsource(self.function)
        value = {"stage": self.name, "version": self.version, "params": self.params,
                 "source_sha256": sha256(source.encode()).hexdigest()}
        if self.model_id is not None:  # keeps phase 1 method hashes unchanged
            value["model_id"] = self.model_id
        return hash_value(value)


def latest_complete(db, stage: str, subject: str):
    return db.execute("""SELECT * FROM runs WHERE stage=? AND subject=? AND status='complete'
                         ORDER BY finished_at DESC, rowid DESC LIMIT 1""", (stage, subject)).fetchone()


def reusable(db, stage: "Stage", subject: str, input_hash: str, method_hash: str):
    previous = latest_complete(db, stage.name, subject)
    if previous is None or previous["input_hash"] != input_hash or previous["method_hash"] != method_hash:
        return None
    if stage.output_check is not None and stage.output_check(db, subject) != previous["output_hash"]:
        return None
    return previous


def run_stage(db, stage: Stage, subject: str, input_hash: str, *, force: bool = False) -> dict:
    """Run one stage in its own transaction, or return the earlier run it matches."""
    method = stage.method_hash()
    previous = None if force else reusable(db, stage, subject, input_hash, method)
    if previous is not None:
        return {"stage": stage.name, "status": "skipped", "run_id": previous["run_id"],
                "output_hash": previous["output_hash"], "summary": json.loads(previous["summary_json"] or "{}")}
    started = now()
    run_id = stable_id("run", stage.name, subject, input_hash, method, started)
    with db:
        db.execute("""INSERT INTO runs (run_id, stage, subject, input_hash, method_hash, model_id, params_json,
                      status, started_at) VALUES (?,?,?,?,?,?,?,'running',?)""",
                   (run_id, stage.name, subject, input_hash, method, stage.model_id, canonical(stage.params), started))
    clock = time.perf_counter()
    try:
        with db:
            summary = stage.function(db, subject, {**stage.params, "_run_id": run_id})
            output_hash = summary.pop("output_hash")
            db.execute("""UPDATE runs SET status='complete', finished_at=?, duration_ms=?, output_hash=?,
                          summary_json=? WHERE run_id=?""",
                       (now(), round((time.perf_counter() - clock) * 1000), output_hash, canonical(summary), run_id))
    except Exception as error:
        with db:
            db.execute("""UPDATE runs SET status='failed', finished_at=?, duration_ms=?, error=? WHERE run_id=?""",
                       (now(), round((time.perf_counter() - clock) * 1000),
                        "".join(traceback.format_exception_only(type(error), error)).strip(), run_id))
        raise
    return {"stage": stage.name, "status": "ran", "run_id": run_id, "output_hash": output_hash, "summary": summary}


def history(db, subject: str | None = None) -> list[dict]:
    sql = "SELECT * FROM runs"
    args = ()
    if subject:
        sql += " WHERE subject=?"
        args = (subject,)
    sql += " ORDER BY started_at"
    return [dict(row) for row in db.execute(sql, args)]
