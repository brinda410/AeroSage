"""Download the public evaluation corpus and upload it to a running AEROSAGE API.

  python -m evals.fetch_corpus --email you@example.com --password ...            # download + upload
  python -m evals.fetch_corpus --download-only

Files are cached in evals/corpus/. A file that fails to download is reported and skipped; save it
there manually as <key>.pdf (spaces and slashes replaced by underscores) and run again.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def filename(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", key) + ".pdf"


def download(entries: list[dict], folder: Path) -> list[tuple[dict, Path]]:
    folder.mkdir(exist_ok=True)
    ok = []
    for e in entries:
        path = folder / filename(e["key"])
        if not path.exists():
            try:
                resp = requests.get(e["url"], headers={"User-Agent": UA}, timeout=120)
                resp.raise_for_status()
                if not resp.content.startswith(b"%PDF-"):
                    raise ValueError("response is not a PDF")
                path.write_bytes(resp.content)
            except (requests.RequestException, ValueError) as err:
                print(f"FAILED  {e['key']}: {err}\n        download manually from {e['url']} to {path}")
                continue
        print(f"ok      {e['key']} ({path.stat().st_size // 1024} KB)")
        ok.append((e, path))
    return ok


def upload(files: list[tuple[dict, Path]], api: str, email: str, password: str, pace: float = 7.0) -> None:
    """Uploads each file once. Safe to rerun: titles already in the repository are skipped, and rate-limited
    uploads are retried with backoff. `pace` spaces uploads to stay under the API's per-user upload limit."""
    token = requests.post(f"{api}/api/auth/token", json={"email": email, "password": password}, timeout=30)
    token.raise_for_status()
    h = {"Authorization": f"Bearer {token.json()['access_token']}"}
    existing = {d["title"] for d in requests.get(f"{api}/api/documents", headers=h, timeout=60).json()}
    for i, (e, path) in enumerate(files):
        if e["title"] in existing:
            print(f"{'already uploaded':<18}{e['key']}")
            continue
        if i:
            time.sleep(pace)
        for attempt in range(6):
            with path.open("rb") as f:
                resp = requests.post(f"{api}/api/documents", headers=h, timeout=300,
                                     files={"file": (path.name, f, "application/pdf")},
                                     data={"title": e["title"], "category": e["category"], "source_url": e["url"]})
            if resp.status_code != 429:
                break
            wait = min(60, 10 * 2**attempt)
            print(f"{'rate limited':<18}{e['key']}: retrying in {wait}s")
            time.sleep(wait)
        status = {202: "queued", 409: "already ingested"}.get(resp.status_code, f"error {resp.status_code}: {resp.text[:200]}")
        print(f"{status:<18}{e['key']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8080")
    ap.add_argument("--email")
    ap.add_argument("--password")
    ap.add_argument("--download-only", action="store_true")
    ap.add_argument("--pace", type=float, default=7.0, help="seconds between uploads (default 7)")
    args = ap.parse_args()

    entries = json.loads((HERE / "corpus.json").read_text())
    files = download(entries, HERE / "corpus")
    if not args.download_only:
        if not (args.email and args.password):
            ap.error("--email and --password are required to upload")
        upload(files, args.api, args.email, args.password, args.pace)


if __name__ == "__main__":
    main()
