"""Retrieval and answer evaluation against a running AEROSAGE API.

Dataset: JSONL, one question per line (see evals/README.md):
  {"id": "q01", "type": "single_doc", "question": "...", "answerable": true,
   "expected": [{"document": "AD 2020-24-12", "pages": [2]}]}

`document` matches a document's identifier or title (case-insensitive substring).
A retrieved passage is relevant when its document matches and its page is in `pages`.

Usage:
  python -m evals.run_eval --api http://localhost:8000 --email you@example.com --password ... \
      --dataset evals/dataset.jsonl [--answers]
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

import requests


def matches(passage_doc: str, page: int, expected: list[dict]) -> bool:
    doc = passage_doc.lower()
    return any(e["document"].lower() in doc and page in e["pages"] for e in expected)


def retrieval_metrics(passages: list[dict], expected: list[dict], k: int) -> dict:
    labels = [matches(f"{p['document_identifier'] or ''} {p['document_title']}", p["page_number"], expected) for p in passages[:k]]
    needed = {(e["document"].lower(), pg) for e in expected for pg in e["pages"]}
    found = {(e["document"].lower(), p["page_number"]) for p in passages[:k] for e in expected
             if e["document"].lower() in f"{p['document_identifier'] or ''} {p['document_title']}".lower()
             and p["page_number"] in e["pages"]}
    first = next((i for i, hit in enumerate(labels, 1) if hit), None)
    return {
        "recall": len(found) / len(needed) if needed else 0.0,
        "precision": sum(labels) / len(labels) if labels else 0.0,
        "mrr": 1 / first if first else 0.0,
    }


def summary_markdown(summary: dict) -> str:
    """The summary as a Markdown table, ready to paste into the README without retyping numbers."""
    fmt = lambda v: "–" if v is None else f"{v:.3f}"  # noqa: E731
    cols = ("recall", "mrr", "citation_page_accuracy", "abstention_correct")
    lines = [f"Questions: {summary['n']}, k = {summary['k']}, search p50 {summary['search_ms_p50']} ms"
             + (f", answer p50 {summary['answer_ms_p50']} ms" if summary.get("answer_ms_p50") else ""), "",
             "| type | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|",
             "| **overall** | " + " | ".join(fmt(summary["overall"].get(c)) for c in cols) + " |"]
    lines += [f"| {t} | " + " | ".join(fmt(v.get(c)) for c in cols) + " |" for t, v in sorted(summary["by_type"].items())]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8080")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--dataset", type=Path, default=Path("evals/dataset.jsonl"))
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--answers", action="store_true", help="also generate answers (needs a configured LLM)")
    ap.add_argument("--out", type=Path, default=Path("evals/results"))
    args = ap.parse_args()

    token = requests.post(f"{args.api}/api/auth/token", json={"email": args.email, "password": args.password},
                          timeout=30).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    items = [json.loads(line) for line in args.dataset.open(encoding="utf-8") if line.strip()]
    skipped = [it["id"] for it in items if it.get("unresolved")]
    items = [it for it in items if not it.get("unresolved")]
    if skipped:
        print(f"skipping {len(skipped)} unresolved questions: {', '.join(skipped)}")

    rows, by_type = [], defaultdict(list)
    for it in items:
        t0 = time.perf_counter()
        res = requests.get(f"{args.api}/api/documents/search", headers=h, params={"q": it["question"], "k": args.k}, timeout=120).json()
        row = {"id": it["id"], "type": it["type"], "search_ms": (time.perf_counter() - t0) * 1000}
        if it.get("answerable", True) and it.get("expected"):
            row.update(retrieval_metrics(res["passages"], it["expected"], args.k))

        if args.answers:
            conv = requests.post(f"{args.api}/api/conversations", headers=h, timeout=30).json()["id"]
            t1 = time.perf_counter()
            msg = requests.post(f"{args.api}/api/conversations/{conv}/messages", headers=h,
                                json={"content": it["question"]}, timeout=600).json()["payload"]
            row["answer_ms"] = (time.perf_counter() - t1) * 1000
            cites = [c for st in msg["statements"] for c in st["citations"]]
            row["abstained"] = msg["insufficient_evidence"]
            row["abstention_correct"] = msg["insufficient_evidence"] == (not it.get("answerable", True))
            row["citations"] = len(cites)
            row["statements_removed"] = msg["verification"]["statements_removed"]
            if it.get("expected"):
                ok = [matches(f"{c['document_identifier'] or ''} {c['document_title']}", c["page_number"], it["expected"]) for c in cites]
                row["citation_page_accuracy"] = sum(ok) / len(ok) if ok else None
        rows.append(row)
        by_type[it["type"]].append(row)
        print(json.dumps(row))

    def mean(key, rs):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return round(statistics.mean(vals), 3) if vals else None

    summary = {
        "n": len(rows), "k": args.k,
        "overall": {m: mean(m, rows) for m in ("recall", "precision", "mrr", "citation_page_accuracy",
                                               "abstention_correct", "statements_removed")},
        "search_ms_p50": round(statistics.median(r["search_ms"] for r in rows), 1),
        "answer_ms_p50": round(statistics.median(r["answer_ms"] for r in rows), 1) if args.answers else None,
        "by_type": {t: {m: mean(m, rs) for m in ("recall", "mrr", "citation_page_accuracy", "abstention_correct")}
                    for t, rs in by_type.items()},
    }
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (args.out / f"{stamp}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    (args.out / f"{stamp}-summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / f"{stamp}-summary.md").write_text(summary_markdown(summary))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
