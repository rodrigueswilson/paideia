"""Retrieval evaluation (D-061): graded qrels, recall@k, nDCG@k, MRR and paired bootstrap.

Qrels are ``{query_id: {unit_id: grade}}`` with grade 2 (answers the query),
1 (related) or 0 (not relevant). Unjudged units count as 0, so every compared
system must be pooled and judged to the same depth. No dependency.
"""

from __future__ import annotations

import math
import random


def ndcg(ranked: list[str], grades: dict, k: int = 10) -> float:
    gain = sum((2 ** grades.get(u, 0) - 1) / math.log2(i + 2) for i, u in enumerate(ranked[:k]))
    ideal = sorted(grades.values(), reverse=True)[:k]
    best = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return gain / best if best else 0.0


def recall(ranked: list[str], grades: dict, k: int = 10, minimum: int = 1) -> float:
    relevant = {u for u, g in grades.items() if g >= minimum}
    return len(relevant & set(ranked[:k])) / len(relevant) if relevant else 0.0


def mrr(ranked: list[str], grades: dict, minimum: int = 2) -> float:
    for i, u in enumerate(ranked):
        if grades.get(u, 0) >= minimum:
            return 1.0 / (i + 1)
    return 0.0


def per_query(run: dict, qrels: dict, k: int = 10) -> dict:
    out = {}
    for qid, grades in qrels.items():
        ranked = run.get(qid, [])
        out[qid] = {"ndcg@10": ndcg(ranked, grades, k), "recall@10": recall(ranked, grades, k),
                    "strict_recall@10": recall(ranked, grades, k, minimum=2), "mrr": mrr(ranked, grades),
                    "zero_relevant": int(not any(grades.get(u, 0) >= 1 for u in ranked[:k]))}
    return out


def summarize(scores: dict) -> dict:
    if not scores:
        return {}
    names = next(iter(scores.values())).keys()
    return {name: round(sum(s[name] for s in scores.values()) / len(scores), 4) for name in names}


def paired_bootstrap(a: dict, b: dict, metric: str = "ndcg@10", samples: int = 10000, seed: int = 13) -> dict:
    """Mean difference b - a over shared queries with a 95% percentile interval."""
    shared = sorted(set(a) & set(b))
    diffs = [b[q][metric] - a[q][metric] for q in shared]
    if not diffs:
        return {}
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(samples))
    return {"metric": metric, "queries": len(diffs), "mean_diff": round(sum(diffs) / len(diffs), 4),
            "ci95": [round(means[int(0.025 * samples)], 4), round(means[int(0.975 * samples)], 4)]}
