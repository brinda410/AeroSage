"""Turn dataset.draft.jsonl into dataset.jsonl by finding each evidence phrase in the ingested pages.

Page labels therefore come from the PDFs as AEROSAGE extracted them, not from anyone's memory.
Expectations whose phrase is not found are reported and the question is marked unresolved;
run_eval skips unresolved questions.

  python -m evals.resolve_pages --email you@example.com --password ...
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import requests

HERE = Path(__file__).parent
_DASHES = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
                         "‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})


def squash(text: str) -> str:
    text = text.translate(_DASHES).lower()
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # words hyphenated across a line break
    return re.sub(r"\s+", "", text)


def find_pages(pages: dict[int, str], phrase: str) -> list[int]:
    needle = squash(phrase)
    hits = [n for n, text in sorted(pages.items()) if needle in squash(text)]
    if hits:
        return hits
    # a phrase can straddle a page break
    numbers = sorted(pages)
    return [n for n, m in zip(numbers, numbers[1:], strict=False) if needle in squash(pages[n] + " " + pages[m])]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8080")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--draft", type=Path, default=HERE / "dataset.draft.jsonl")
    ap.add_argument("--out", type=Path, default=HERE / "dataset.jsonl")
    args = ap.parse_args()

    token = requests.post(f"{args.api}/api/auth/token", json={"email": args.email, "password": args.password}, timeout=30)
    token.raise_for_status()
    h = {"Authorization": f"Bearer {token.json()['access_token']}"}
    docs = requests.get(f"{args.api}/api/documents", headers=h, timeout=30).json()

    cache: dict[str, dict[int, str]] = {}

    def pages_for(key: str) -> dict[int, str] | None:
        if key not in cache:
            found = [d for d in docs if key.lower() in d["title"].lower()]
            if len(found) != 1 or found[0]["versions"][0]["status"] != "ready":
                return None
            pages, start = {}, 1
            while True:
                batch = requests.get(f"{args.api}/api/documents/{found[0]['id']}/pages", headers=h,
                                     params={"start": start, "limit": 100}, timeout=60).json()
                pages.update({p["page_number"]: p["text"] for p in batch})
                if len(batch) < 100:
                    break
                start = batch[-1]["page_number"] + 1
            cache[key] = pages
        return cache[key]

    resolved = unresolved = 0
    out = []
    for item in (json.loads(line) for line in args.draft.open(encoding="utf-8") if line.strip()):
        problems = []
        for exp in item["expected"]:
            pages = pages_for(exp["document"])
            if pages is None:
                problems.append(f"{exp['document']}: document missing, ambiguous or not ready")
                exp["pages"] = []
                continue
            exp["pages"] = find_pages(pages, exp["evidence"])
            if not exp["pages"]:
                problems.append(f"{exp['document']}: phrase not found: {exp['evidence']!r}")
            elif len(exp["pages"]) > 3:
                problems.append(f"{exp['document']}: phrase found on {len(exp['pages'])} pages, choose a more specific one")
        item["unresolved"] = bool(problems)
        resolved += not problems
        unresolved += bool(problems)
        for p in problems:
            print(f"{item['id']}  {p}")
        out.append(item)

    args.out.write_text("".join(json.dumps(i) + "\n" for i in out), encoding="utf-8")
    print(f"\n{resolved} resolved, {unresolved} unresolved -> {args.out}")


if __name__ == "__main__":
    main()
