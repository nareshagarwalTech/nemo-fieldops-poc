"""Precision@4 on the 8 retrieval-only golden questions, with and without the Nemotron reranker.

Run from the repo root (needs NVIDIA_API_KEY and a built index):
  backend/.venv/bin/python eval/precision_at_4.py
  backend/.venv/bin/python eval/precision_at_4.py --keyword   (no key, no index: keyword search only)
Writes eval/results/precision_at_4.json, or precision_keyword.json with --keyword. Also reports recall@4 and MRR, because some questions have
only one relevant chunk and their precision@4 cannot exceed 0.25.
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from core.models import EMBED_MODEL, RERANK_MODEL  # noqa: E402
from packs.fieldops.retrieval import TOP_K, Retriever  # noqa: E402


def score(retrieved: list[str], relevant: set[str]) -> dict[str, float]:
    hits = [c in relevant for c in retrieved[:TOP_K]]
    first = next((i + 1 for i, h in enumerate(hits) if h), None)
    return {
        "precision_at_4": sum(hits) / TOP_K,
        "recall_at_4": sum(hits) / len(relevant),
        "mrr": 1.0 / first if first else 0.0,
    }


def evaluate(retriever: Retriever, questions: list[dict]) -> dict:
    per_question, modes = [], {}
    for rerank in (False, True):
        rows = []
        for q in questions:
            res = retriever.search(q["question"], rerank=rerank)
            got = [p.chunk_id for p in res.passages]
            rows.append(
                {
                    "id": q["id"],
                    "question": q["question"],
                    "rerank": rerank,
                    "retrieved": got,
                    "relevant": q["expected_citations"],
                    **score(got, set(q["expected_citations"])),
                }
            )
        per_question.extend(rows)
        modes["rerank_on" if rerank else "embed_only"] = {
            k: round(statistics.fmean(r[k] for r in rows), 4) for k in ("precision_at_4", "recall_at_4", "mrr")
        }
    modes["delta_precision_at_4"] = round(
        modes["rerank_on"]["precision_at_4"] - modes["embed_only"]["precision_at_4"], 4
    )
    return {"summary": modes, "per_question": per_question}


def evaluate_keyword(retriever: Retriever, questions: list[dict]) -> dict:
    rows = []
    for q in questions:
        got = [p.chunk_id for p in retriever.search(q["question"], rerank=False, method="keyword").passages]
        relevant = q["expected_citations"]
        rows.append(
            {"id": q["id"], "question": q["question"], "retrieved": got, "relevant": relevant}
            | score(got, set(relevant))
        )
    means = {k: round(statistics.fmean(r[k] for r in rows), 4) for k in ("precision_at_4", "recall_at_4", "mrr")}
    # Questions have 1 to 4 relevant passages, so even a perfect search cannot reach 1.0 on precision.
    means["best_possible_precision_at_4"] = round(statistics.fmean(len(r["relevant"]) for r in rows) / TOP_K, 4)
    return {"summary": {"keyword": means}, "per_question": rows}


def main() -> None:
    keyword = "--keyword" in sys.argv
    golden = json.loads((ROOT / "data" / "golden_set.json").read_text())["questions"]
    questions = [q for q in golden if q["category"] == "retrieval"]
    result = evaluate_keyword(Retriever(), questions) if keyword else evaluate(Retriever(), questions)
    result["meta"] = {
        "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **({} if keyword else {"embed_model": EMBED_MODEL, "rerank_model": RERANK_MODEL}),
        "questions": len(questions),
        "candidates": 10,
        "top_k": TOP_K,
    }
    out = ROOT / "eval" / "results" / ("precision_keyword.json" if keyword else "precision_at_4.json")
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
