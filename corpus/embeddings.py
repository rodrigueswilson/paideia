"""R2 (D-059): local embeddings, dense search, reciprocal rank fusion and reranking.

Models run through the installed ``transformers`` and ``torch``, offline, at
pinned revisions. Vectors are derived data keyed by ``model_key`` (a hash of
the model repository, revision and encoding settings), so a model change adds
rows instead of replacing them. Nothing here sends text anywhere.
"""

from __future__ import annotations

import os

import numpy as np

from .store import canonical, hash_value, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS embedding_models (
    model_key TEXT PRIMARY KEY, repo TEXT NOT NULL, revision TEXT NOT NULL,
    settings_json TEXT NOT NULL, dimensions INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embeddings (
    unit_id TEXT NOT NULL REFERENCES units(unit_id),
    model_key TEXT NOT NULL REFERENCES embedding_models(model_key),
    vector BLOB NOT NULL,                        -- float32, L2-normalized
    PRIMARY KEY(unit_id, model_key)
);
"""

QUERY_TASK = "Given a question or topic about second-language learning, retrieve passages from research papers that answer it"
MODELS = {
    "qwen3-0.6b": {"repo": "Qwen/Qwen3-Embedding-0.6B", "revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
                   "pooling": "last_token", "padding_side": "left", "max_length": 1024,
                   "query_template": "Instruct: " + QUERY_TASK + "\nQuery: {query}"},
    "bge-m3": {"repo": "BAAI/bge-m3", "revision": "5617a9f61b028005a4858fdac845db406aefb181",
               "pooling": "cls", "padding_side": "right", "max_length": 1024, "query_template": "{query}"},
}
RERANKERS = {
    "bge-reranker-v2-m3": {"repo": "BAAI/bge-reranker-v2-m3", "revision": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
                           "max_length": 1024},
}


def ensure_schema(db) -> None:
    with db:
        db.executescript(SCHEMA)


def model_key(name: str) -> str:
    spec = MODELS[name]
    return hash_value({"repo": spec["repo"], "revision": spec["revision"], "pooling": spec["pooling"],
                       "max_length": spec["max_length"], "query_template": spec["query_template"],
                       "normalized": True})[:16]


def _device():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


class Encoder:
    def __init__(self, name: str):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.name, self.spec = name, MODELS[name]
        self.key = model_key(name)
        kwargs = {"revision": self.spec["revision"], "local_files_only": True}
        self.tokenizer = AutoTokenizer.from_pretrained(self.spec["repo"], padding_side=self.spec["padding_side"], **kwargs)
        self.model = AutoModel.from_pretrained(self.spec["repo"], dtype=torch.float16 if _device() == "cuda" else torch.float32, **kwargs).to(_device()).eval()
        self.torch = torch

    def encode(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        out = []
        with self.torch.inference_mode():
            for i in range(0, len(texts), batch_size):
                batch = self.tokenizer(texts[i:i + batch_size], padding=True, truncation=True,
                                       max_length=self.spec["max_length"], return_tensors="pt").to(self.model.device)
                hidden = self.model(**batch).last_hidden_state
                if self.spec["pooling"] == "cls":
                    pooled = hidden[:, 0]
                else:  # last token; padding is on the left, so it is the final position
                    pooled = hidden[:, -1]
                pooled = self.torch.nn.functional.normalize(pooled.float(), dim=-1)
                out.append(pooled.cpu().numpy())
        return np.concatenate(out).astype(np.float32) if out else np.zeros((0, 0), np.float32)

    def encode_query(self, query: str) -> np.ndarray:
        return self.encode([self.spec["query_template"].format(query=query)])[0]


def embed_units(db, encoder: Encoder, *, batch_size: int = 16) -> dict:
    """Embed every unit without a vector for this model; returns counts."""
    ensure_schema(db)
    with db:
        db.execute("INSERT OR IGNORE INTO embedding_models VALUES (?,?,?,?,?,?)",
                   (encoder.key, encoder.spec["repo"], encoder.spec["revision"], canonical(encoder.spec),
                    encoder.model.config.hidden_size, now()))
    todo = db.execute("""SELECT unit_id, search_text FROM units WHERE unit_id NOT IN
                         (SELECT unit_id FROM embeddings WHERE model_key=?) ORDER BY length(search_text)""",
                      (encoder.key,)).fetchall()
    for i in range(0, len(todo), 256):
        part = todo[i:i + 256]
        vectors = encoder.encode([row[1] for row in part], batch_size=batch_size)
        with db:
            db.executemany("INSERT INTO embeddings VALUES (?,?,?)",
                           [(row[0], encoder.key, vec.tobytes()) for row, vec in zip(part, vectors)])
    return {"model_key": encoder.key, "embedded": len(todo)}


class DenseIndex:
    """Exact cosine search over stored vectors (brute force; ample at this scale)."""

    def __init__(self, db, key: str):
        rows = db.execute("SELECT unit_id, vector FROM embeddings WHERE model_key=?", (key,)).fetchall()
        self.ids = [row[0] for row in rows]
        self.matrix = np.stack([np.frombuffer(row[1], dtype=np.float32) for row in rows]) if rows else None

    def search(self, query_vector: np.ndarray, *, allowed: set | None = None, limit: int = 100) -> list[tuple[str, float]]:
        scores = self.matrix @ query_vector
        order = np.argsort(-scores)
        hits = []
        for index in order:
            unit_id = self.ids[index]
            if allowed is None or unit_id in allowed:
                hits.append((unit_id, float(scores[index])))
                if len(hits) == limit:
                    break
        return hits


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: score = sum over lists of 1 / (k + rank)."""
    scores = {}
    for ranking in rankings:
        for rank, unit_id in enumerate(ranking, start=1):
            scores[unit_id] = scores.get(unit_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


class Reranker:
    def __init__(self, name: str = "bge-reranker-v2-m3"):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.spec = RERANKERS[name]
        kwargs = {"revision": self.spec["revision"], "local_files_only": True}
        self.tokenizer = AutoTokenizer.from_pretrained(self.spec["repo"], **kwargs)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.spec["repo"], dtype=torch.float16 if _device() == "cuda" else torch.float32, **kwargs).to(_device()).eval()
        self.torch = torch

    def score(self, query: str, texts: list[str], batch_size: int = 16) -> list[float]:
        scores = []
        with self.torch.inference_mode():
            for i in range(0, len(texts), batch_size):
                batch = self.tokenizer([[query, t] for t in texts[i:i + batch_size]], padding=True, truncation=True,
                                       max_length=self.spec["max_length"], return_tensors="pt").to(self.model.device)
                scores.extend(self.model(**batch).logits.view(-1).float().cpu().tolist())
        return scores


def allowed_units(db, *, zones=None, kinds=("chunk", "table_row"), batch=None) -> set:
    from .retrieval import DEFAULT_ZONES
    zones = zones or DEFAULT_ZONES
    sql = f"""SELECT u.unit_id FROM units u JOIN extractions e USING(extraction_id)
              LEFT JOIN source_meta m ON m.document_id = e.document_id
              WHERE u.zone IN ({','.join('?' * len(zones))}) AND u.kind IN ({','.join('?' * len(kinds))})"""
    args = [*zones, *kinds]
    if batch:
        sql += " AND m.batch = ?"
        args.append(batch)
    return {row[0] for row in db.execute(sql, args)}


def source_of(db) -> dict:
    return {row[0]: row[1] for row in db.execute(
        """SELECT u.unit_id, m.zotero_item_key FROM units u JOIN extractions e USING(extraction_id)
           LEFT JOIN source_meta m ON m.document_id = e.document_id""")}


def hybrid(db, query: str, *, encoder=None, index=None, reranker=None, allowed=None, depth: int = 100,
           rerank_depth: int = 100, rrf_k: int = 60, k: int = 10, per_source: int | None = None,
           sources: dict | None = None, lexical_filters: dict | None = None, return_scores: bool = False) -> dict:
    """Ranked unit IDs from each stage: bm25, dense, fused, reranked; all diversified to ``k``.

    ``lexical_filters`` are passed to BM25 so a narrow filter still sees its own top ``depth``;
    with ``return_scores`` the result also holds ``scores = {"rerank": {unit_id: score}}``.
    """
    from .retrieval import bm25, diversify
    sources = sources or source_of(db)
    lexical = [row["unit_id"] for row in bm25(db, query, limit=depth, **(lexical_filters or {}))
               if allowed is None or row["unit_id"] in allowed]
    stages, rerank_scores = {"bm25": lexical}, {}
    if encoder is not None and index is not None:
        dense = [u for u, _ in index.search(encoder.encode_query(query), allowed=allowed, limit=depth)]
        fused = [u for u, _ in rrf([lexical, dense], k=rrf_k)]
        stages.update(dense=dense, hybrid=fused)
        if reranker is not None:
            head = fused[:rerank_depth]
            texts = [db.execute("SELECT search_text FROM units WHERE unit_id=?", (u,)).fetchone()[0] for u in head]
            scores = reranker.score(query, texts)
            rerank_scores = dict(zip(head, scores))
            stages["rerank"] = [u for _, u in sorted(zip(scores, head), key=lambda x: -x[0])] + fused[rerank_depth:]
    shaped = lambda ranking: [r["unit_id"] for r in diversify(
        [{"unit_id": u, "zotero_item_key": sources.get(u), "extraction_id": u} for u in ranking], k, per_source)]
    result = {name: shaped(ranking) for name, ranking in stages.items()}
    if return_scores:
        result["scores"] = {"rerank": rerank_scores}
    return result
