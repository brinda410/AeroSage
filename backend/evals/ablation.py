"""Retrieval ablation: run every question under several search configurations and print a table.

  python -m evals.ablation --email you@example.com --password ...

Uses dataset.jsonl from resolve_pages. Only answerable, resolved questions are scored.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import requests

from evals.run_eval import retrieval_metrics

HERE = Path(__file__).parent
ALL = ["fulltext", "vector", "identifier"]
CONFIGS: list[tuple[str, dict]] = [
    ("full-text only", {"channel": ["fulltext"]}),
    ("vector only", {"channel": ["vector"]}),
    ("backup vector only", {"channel": ["vector_local"]}),
    ("full-text + vector", {"channel": ["fulltext", "vector"]}),
    ("full-text + identifier", {"channel": ["fulltext", "identifier"]}),
    ("full-text + backup vector + identifier", {"channel": ["fulltext", "vector_local", "identifier"]}),
    ("all channels (default)", {}),
    ("all, identifier weight 2", {"identifier_weight": 2.0}),
    ("all, RRF k=20", {"rrf_k": 20}),
    ("all, 80 candidates", {"candidates": 80}),
    ("all, no reranker", {"rerank": "false"}),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8080")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--dataset", type=Path, default=HERE / "dataset.jsonl")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--out", type=Path, default=HERE / "results")
    args = ap.parse_args()

    token = requests.post(f"{args.api}/api/auth/token", json={"email": args.email, "password": args.password}, timeout=30)
    token.raise_for_status()
    h = {"Authorization": f"Bearer {token.json()['access_token']}"}
    items = [json.loads(line) for line in args.dataset.open(encoding="utf-8") if line.strip()]
    items = [i for i in items if i.get("answerable", True) and i.get("expected") and not i.get("unresolved")]
    if not items:
        raise SystemExit("no resolved answerable questions; run evals.resolve_pages first")

    rows = []
    reranker_seen = False
    for name, params in CONFIGS:
        scores, multi, ms = [], [], []
        for it in items:
            t0 = time.perf_counter()
            res = requests.get(f"{args.api}/api/documents/search", headers=h, timeout=120,
                               params={"q": it["question"], "k": args.k, **params}).json()
            if "passages" not in res:  # count a failed search as a miss rather than stopping the run
                print(f"  {it['id']}: search failed: {str(res)[:160]}")
                res = {"passages": []}
            ms.append((time.perf_counter() - t0) * 1000)
            reranker_seen |= "rerank" in res.get("timings_ms", {})
            m = retrieval_metrics(res["passages"], it["expected"], args.k)
            scores.append(m)
            if it["type"] == "multi_doc":
                multi.append(m["recall"])
        rows.append({
            "config": name,
            "recall": statistics.mean(s["recall"] for s in scores),
            "precision": statistics.mean(s["precision"] for s in scores),
            "mrr": statistics.mean(s["mrr"] for s in scores),
            "multi_doc_recall": statistics.mean(multi) if multi else None,
            "p50_ms": statistics.median(ms),
        })
        print(f"done: {name}")

    if not reranker_seen:
        rows = [r for r in rows if r["config"] != "all, no reranker"]

    def f(v):
        return "n/a" if v is None else f"{v:.3f}"

    lines = [f"Retrieval ablation, {len(items)} questions, k={args.k}"
             + ("" if reranker_seen else " (no reranker configured on the server)"), "",
             f"| Configuration | Recall@{args.k} | Precision@{args.k} | MRR | Multi-doc recall | p50 ms |",
             "|---|---|---|---|---|---|"]
    lines += [f"| {r['config']} | {f(r['recall'])} | {f(r['precision'])} | {f(r['mrr'])} | {f(r['multi_doc_recall'])} | {r['p50_ms']:.0f} |"
              for r in rows]
    table = "\n".join(lines)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"ablation-{time.strftime('%Y%m%d-%H%M%S')}.md"
    path.write_text(table + "\n", encoding="utf-8")
    print("\n" + table + f"\n\nSaved to {path}")


if __name__ == "__main__":
    main()
