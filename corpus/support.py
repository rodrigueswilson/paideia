"""Phase 2 independent support check (proposal section 4.4).

A fact-checking model from a different family than the drafter scores whether
each aligned candidate claim follows from its own supporting sentences. The
default checker is MiniCheck-Flan-T5-Large (Tang, Laban and Durrett, EMNLP
2024), run locally through the installed ``transformers``. Its input format and
scoring follow the authors' ``minicheck/inference.py``: ``"predict: " + document
+ eos + claim``, one decoder step, and a softmax over the two label tokens (ids
3 = unsupported, 209 = supported); a long document is scored in sentence
chunks and the best chunk counts.

Scores are stored in ``candidate_checks`` and only sort the review queue
(``corpus.candidates.queue``). They never approve or reject anything.
"""

from __future__ import annotations

from typing import Callable, Protocol

from . import candidates as candidate_stage
from .runner import Stage, latest_complete, run_stage
from .store import canonical, hash_value

STAGE = "support"
VERSION = "1"
CHECK = "support"
MINICHECK_REPO = "lytang/MiniCheck-Flan-T5-Large"


class SupportChecker(Protocol):
    model_id: str
    family: str

    def score(self, premise: str, claim: str) -> float: ...


def family_of(model_id: str) -> str:
    """Coarse model family from a model ID, for the independence rule."""
    value = model_id.casefold()
    for family in ("qwen", "mistral", "phi", "gemma", "llama", "t5", "deepseek", "granite", "olmo"):
        if family in value:
            return family
    return value.split(":")[0]


class ScriptedChecker:
    """Deterministic offline checker for tests."""

    def __init__(self, function: Callable[[str, str], float], model_id: str = "scripted-checker:t5-test",
                 family: str = "t5"):
        self.function, self.model_id, self.family = function, model_id, family

    def score(self, premise: str, claim: str) -> float:
        return float(self.function(premise, claim))


class MiniCheck:
    """MiniCheck-Flan-T5-Large from the local Hugging Face cache (no network)."""

    family = "t5"

    def __init__(self, repo: str = MINICHECK_REPO, *, revision: str | None = None, device: str | None = None,
                 max_length: int = 2048, chunk_words: int = 400):
        import os
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        path = snapshot_download(repo, revision=revision, local_files_only=True)
        self.revision = os.path.basename(path)
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(path, local_files_only=True)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model.to(self.device).eval()
        self.torch, self.max_length, self.chunk_words = torch, max_length, chunk_words
        self.model_id = f"hf:{repo}@{self.revision[:12]}"

    def _chunks(self, premise: str) -> list[str]:
        words = premise.split()
        return [" ".join(words[at:at + self.chunk_words]) for at in range(0, len(words), self.chunk_words)] or [""]

    def score(self, premise: str, claim: str) -> float:
        texts = ["predict: " + self.tokenizer.eos_token.join([chunk, claim]) for chunk in self._chunks(premise)]
        batch = self.tokenizer(texts, max_length=self.max_length, truncation=True, padding=True,
                               return_tensors="pt").to(self.device)
        decoder = self.torch.zeros((len(texts), 1), dtype=self.torch.long, device=self.device)
        with self.torch.no_grad():
            logits = self.model(**batch, decoder_input_ids=decoder).logits[:, 0, :]
        probs = self.torch.softmax(logits[:, [3, 209]].float(), dim=-1)[:, 1]
        return round(float(probs.max().cpu()), 6)


def premise_for(db, sentence_ids: list[str]) -> str:
    texts = {row[0]: row[1] for row in db.execute(
        f"SELECT sentence_id, text FROM sentences WHERE sentence_id IN ({','.join('?' * len(sentence_ids))})",
        sentence_ids)}
    return " ".join(texts[sentence_id] for sentence_id in sentence_ids if sentence_id in texts)


def _rows(db, run_id):
    return [[row[0], row[1]] for row in db.execute(
        "SELECT candidate_id, score FROM candidate_checks WHERE run_id=? ORDER BY candidate_id", (run_id,))]


def run(db, checker, candidates_run: str, *, force: bool = False) -> dict:
    """Score every aligned candidate of one candidates run."""
    drafted = db.execute("SELECT model_id FROM runs WHERE run_id=? AND stage=?",
                         (candidates_run, candidate_stage.STAGE)).fetchone()
    if drafted is None:
        raise LookupError("No candidates run with that ID")
    if family_of(drafted["model_id"] or "") == checker.family:
        raise ValueError("The support checker must come from a different model family than the drafter")
    rows = candidate_stage.load(db, candidates_run)
    inputs = [(row["candidate_id"], premise_for(db, row["sentence_ids"]), row["claim"]) for row in rows]
    sentence_counts = {row["candidate_id"]: len(row["sentence_ids"]) for row in rows}
    subject = hash_value({"candidates_run": candidates_run, "checker": checker.model_id})

    def function(db_, _subject, params):
        scored = [(candidate_id, checker.score(premise, claim)) for candidate_id, premise, claim in inputs]
        for candidate_id, value in scored:  # scores first, rows after
            db_.execute("INSERT OR REPLACE INTO candidate_checks VALUES (?,?,?,?,?,?)",
                        (candidate_id, CHECK, params["_run_id"], checker.model_id, value,
                         canonical({"premise_sentences": sentence_counts[candidate_id]})))
        values = [value for _id, value in scored]
        return {"scored": len(scored), "mean": round(sum(values) / len(values), 4) if values else None,
                "at_least_0_5": sum(value >= 0.5 for value in values),
                "output_hash": hash_value(_rows(db_, params["_run_id"]))}

    def output_check(db_, subject_):
        previous = latest_complete(db_, STAGE, subject_)
        return hash_value(_rows(db_, previous["run_id"])) if previous else None

    stage = Stage(STAGE, VERSION, function, {"candidates_run": candidates_run, "check": CHECK},
                  output_check=output_check, model_id=checker.model_id)
    return run_stage(db, stage, subject, hash_value(inputs), force=force)


__all__ = ["MiniCheck", "ScriptedChecker", "run", "family_of", "premise_for"]
