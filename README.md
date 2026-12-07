# AEROSAGE

A research workstation for aviation safety and maintenance documentation.

AEROSAGE ingests PDFs such as Airworthiness Directives, 14 CFR parts, NTSB reports and maintenance references, and keeps page-level provenance for everything it extracts. Retrieval combines full-text search, vector search and exact matching on aviation identifiers. Answers are built from statements that quote their sources; each quote is checked against the stored page text before it is shown, so every citation opens the page it came from with the passage highlighted. You can ask questions by typing or by voice, and follow-up questions keep the context of the investigation.

**Live demo:** https://aerosage-render.onrender.com (free hosting: the first visit after a quiet spell takes about a minute to wake up).

Answers are research support drawn from the indexed documents. They are not maintenance instructions or regulatory approval.

[![ci](https://github.com/brinda410/AeroSage/actions/workflows/ci.yml/badge.svg)](https://github.com/brinda410/AeroSage/actions/workflows/ci.yml)

## Screenshots

![A cited answer: the quote is checked against page 82 of the NTSB report and highlighted in the evidence panel](docs/screenshots/research.png)

| Repository | Compare | History |
|---|---|---|
| ![Repository with live processing status](docs/screenshots/repository.png) | ![Two airworthiness directives compared on fan blade intervals](docs/screenshots/compare.png) | ![Investigation history with cited documents](docs/screenshots/history.png) |

## What it does

Uploading a PDF validates it (signature, size, scripts or embedded files), extracts the text page by page, classifies it, pulls out identifiers such as AD and CFR numbers, and indexes it in the background. Uploading the same file twice is caught by its hash, and uploading a revised file against an existing document makes a new version. Only the latest version is searched.

A question runs full-text search, vector search and an exact identifier match, then merges the three result lists with reciprocal rank fusion. The model has to answer in statements that each quote a passage. Before an answer is shown, every quote is looked up in the stored page text, and a statement whose quote can't be found is withheld. Each statement is labelled as documented, interpretation or not established.

Document text is treated as untrusted. Tags that could close the context block are neutralized, instruction-like passages are flagged, and a quoted instruction is never accepted as evidence.

On the interface side there's the conversation next to an evidence viewer, a compare view that lines up matching passages from 2 to 4 documents, a repository page with live status (Retry and Delete on every row), a document explorer, a searchable history with Markdown export, voice input and read-aloud, light and dark themes, and keyboard shortcuts.

Accounts use cookie sessions with CSRF tokens, and every query is scoped to the signed-in user. Rate limits, security headers, JSON logs with request ids, health checks, Alembic migrations, Docker Compose and CI are set up. [docs/SECURITY.md](docs/SECURITY.md) lists each control.

## Architecture

```
 Browser (React, TypeScript)
   │  /api  (nginx in Docker, Vite proxy in development)
   ▼
 FastAPI ──────────────► Postgres 16 + pgvector
   │  upload: validate, hash, store, enqueue            users, documents, document_versions,
   │  search: full-text ∪ vector ∪ identifier → RRF       pages, chunks (tsvector, vector, identifiers),
   │  ask: rewrite → retrieve → answer → verify           conversations, messages
   ▼                                                    ▲
 LLM provider (Ollama | OpenAI | Anthropic)             │
                                                        │
 Ingestion worker ── claims versions with FOR UPDATE SKIP LOCKED,
                     extracts pages, classifies, chunks, embeds, indexes
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for data model, retrieval design, verification, security and trade-offs.

## Running it

### Docker (recommended)

Requires Docker Desktop. Answers need an LLM: either [Ollama](https://ollama.com) with `ollama pull llama3.1:8b`, or a hosted provider set in `.env` (`AEROSAGE_LLM_PROVIDER`, `AEROSAGE_LLM_MODEL` and the provider's API key).

```bash
cp .env.example .env
# set AEROSAGE_JWT_SECRET and POSTGRES_PASSWORD in .env:
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build
```

Open http://localhost:8080 and create an account. With the default local embeddings the first build downloads PyTorch (CPU) and the embedding model; set `AEROSAGE_EMBEDDING_PROVIDER=openai` and `AEROSAGE_LOCAL_MODELS=0` to skip that.

### Development

Backend (Python 3.11+, Postgres 16 with pgvector):

```bash
docker compose up db -d                         # or a local Postgres with pgvector
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,local-models]"
export AEROSAGE_DATABASE_URL=postgresql+psycopg://aerosage:<your POSTGRES_PASSWORD>@localhost:5432/aerosage
export AEROSAGE_ENV=development                     # otherwise production rules apply (JWT secret required)
alembic upgrade head
uvicorn app.main:app --reload                    # API on :8000, docs at /api/docs
python -m app.ingestion.worker                   # second terminal
```

The Compose file does not publish the database port; add `ports: ["5432:5432"]` to the `db` service for local development.

Frontend (Node 22):

```bash
cd frontend
npm install
npm run dev                                      # http://localhost:5173, proxies /api to :8000
```

### Tests

```bash
cd backend && pytest -q          # needs Postgres with pgvector; set AEROSAGE_DATABASE_URL to a test database
cd frontend && npm test
```

Backend tests run against a real Postgres with migrations applied. The LLM is replaced by an extractive stand-in that quotes retrieved text, so citation verification runs for real.

## Evaluation

The evaluation set uses 20 public FAA and NTSB documents and 44 questions in six types (see [backend/evals/README.md](backend/evals/README.md)). Page labels are not typed in by hand: each question names an evidence phrase, and a script finds that phrase in the ingested PDFs.

```bash
cd backend
python -m evals.fetch_corpus  --email you@example.com --password '...'   # download and upload the corpus
python -m evals.resolve_pages --email you@example.com --password '...'   # label pages from the PDFs
python -m evals.run_eval      --email you@example.com --password '...'   # retrieval metrics (add --answers for answers)
python -m evals.ablation      --email you@example.com --password '...'   # channel and fusion comparison table
```

Against the deployed site, the same steps run from GitHub Actions (**Actions → evals → Run workflow**; see [docs/DEPLOY.md](docs/DEPLOY.md)). `run_eval` also writes `evals/results/<timestamp>-summary.md`, a table to paste below as produced. For a hands-on check, see [docs/TESTING.md](docs/TESTING.md).

### Measured results

Run on 7 December 2026 against a local Docker install with the 20 corpus documents ingested (3,743 passages), k = 8. Retrieval fused full text, identifier lookup and one vector channel with RRF. Answers came from the LLM set in the local `.env` (Gemini, with Groq as the fallback). Gemini's embedding quota was used up that day, so the Gemini vector channel did not run. Each run changes one thing from the one before; nothing was tuned on these 44 questions.

| | 1. bge-small vectors (local) | 2. Cohere embed-v4.0 vectors | 3. + Cohere rerank-v3.5 (top 30) |
|---|---|---|---|
| Recall@8 | 0.419 | 0.526 | **0.744** |
| Precision@8 | 0.115 | 0.141 | **0.208** |
| MRR | 0.290 | 0.284 | **0.503** |
| Citation page accuracy | 0.361 | 0.426 | **0.554** |
| Correct abstention | 0.773 | 0.864 | **0.977** |
| Search time, median (client) | 2.2 s | 0.76 s | 1.39 s |
| Answer time, median | 4.6 s | 5.9 s | 7.0 s |
| Failed answer requests | 0 | 0 | 0 |

Precision@8 has a low ceiling here: most questions have one or two correct pages, so a perfect ranking scores 0.125 to 0.25.

By question type, with Cohere vectors and reranking (run 3):

| Question type | n | Recall@8 | MRR | Citation page accuracy | Correct abstention |
|---|---|---|---|---|---|
| Single document | 8 | 0.938 | 0.740 | 0.850 | 1.00 |
| Terminology | 7 | 0.714 | 0.469 | 0.383 | 1.00 |
| Regulatory reference | 8 | 1.000 | 0.529 | 0.643 | 0.875 |
| Multi-document | 10 | 0.350 | 0.389 | 0.208 | 1.00 |
| Not answerable from the corpus | 5 | – | – | – | 1.00 |
| Misleading premise | 6 | 0.833 | 0.381 | 0.833 | 1.00 |
| **All** | **44** | **0.744** | **0.503** | **0.554** | **0.977** |

Server-side medians in run 3: full text 54 ms, the Cohere vector query 603 ms and the rerank call about 650 ms, most of it network time to Cohere. The trial key allows 10 rerank calls a minute, so a few searches waited their turn (up to 11 s). Run 1's 2.2 s client time was mostly the Windows client resolving `localhost`; the eval scripts now call `127.0.0.1`.

What the numbers say: reranking did most of the work, lifting MRR from 0.28 to 0.50, so the right page now usually sits near the top. Abstention is close to perfect (43 of 44). The clear weak spot is multi-document questions: recall 0.35, because the top 8 tends to fill up from one document. Citation page accuracy (0.55) also trails retrieval, so the answer step sometimes cites a neighbouring page. Per-document diversity in the top results and the Gemini vectors are the next things to measure.

## Deployment

A free setup on Render (one Docker service) and Neon (Postgres with pgvector) is described in [docs/DEPLOY.md](docs/DEPLOY.md). Security controls and the pre-push secret scan are in [docs/SECURITY.md](docs/SECURITY.md).

## Configuration

All settings are environment variables prefixed `AEROSAGE_` (see `.env.example` and `backend/app/core/config.py`). Notable ones:

| Variable | Default | Purpose |
|---|---|---|
| `AEROSAGE_EMBEDDING_PROVIDER` | `local` | `local` (bge-small-en-v1.5), `openai`, or `hashing` (offline lexical baseline) |
| `AEROSAGE_LOCAL_MODELS` | `1` | `0` builds the Docker image without PyTorch (use with hosted or hashing embeddings) |
| `AEROSAGE_RERANK_MODEL` | unset | cross-encoder for reranking, e.g. `BAAI/bge-reranker-base` |
| `AEROSAGE_RERANK_PROVIDER` | `local` | `cohere` sends the top `AEROSAGE_RERANK_CANDIDATES` (30) to Cohere's hosted reranker instead (`AEROSAGE_RERANK_MODEL=rerank-v3.5`, key in `AEROSAGE_RERANK_API_KEY`). If Cohere refuses, search keeps the fused order |
| `AEROSAGE_STORAGE_BACKEND` | `disk` | `database` keeps original PDFs in Postgres, for hosts without a persistent disk |
| `AEROSAGE_EMBEDDED_WORKER` | `false` | `true` runs ingestion inside the API process (single-service hosting) |
| `AEROSAGE_STATIC_DIR` | unset | folder of the built web app for the API to serve (single-service hosting) |
| `AEROSAGE_LLM_PROVIDER` / `AEROSAGE_LLM_MODEL` | `ollama` / `llama3.1:8b` | answer generation |
| `AEROSAGE_BACKUP_EMBEDDING` | `none` | `fastembed` gives every passage a second vector from a local model (`AEROSAGE_BACKUP_EMBEDDING_MODEL`, default BAAI/bge-small-en-v1.5 on ONNX Runtime). Uploads then finish and stay searchable when the hosted embedding quota is used up, and hosted vectors are filled in later by the worker. `openai` uses a second hosted service instead (any OpenAI-compatible `/embeddings` endpoint, e.g. Cohere), set with `AEROSAGE_BACKUP_EMBEDDING_BASE_URL` and `AEROSAGE_BACKUP_EMBEDDING_API_KEY`, for hosts with too little memory for the local model |
| `AEROSAGE_LLM_FALLBACK_*` | unset | backup LLM (provider, model, base URL, key) used automatically when the main one is rate-limited, out of quota or down; e.g. Groq's free tier |
| `AEROSAGE_LLM_BASE_URL`, `AEROSAGE_EMBEDDING_BASE_URL` | unset | point the `openai` provider at any OpenAI-compatible API (Gemini, Groq); see `.env.example` |
| `AEROSAGE_MAX_UPLOAD_MB` | `40` | upload limit |
| `AEROSAGE_ASKS_PER_MINUTE` | `20` | per-user question rate limit |

## Troubleshooting

- `exec format error` from the `db` container usually means a damaged or wrong-architecture image, often after a pull was interrupted on a full disk. Run `docker compose down`, `docker image rm pgvector/pgvector:pg16`, free space with `docker system prune`, then `docker compose up --build` again.
- Low disk space: set `AEROSAGE_LOCAL_MODELS=0` and use hosted embeddings, which removes PyTorch from the image.

## Notes from building it

- Plenty of FAA and NTSB PDFs are "encrypted" with an owner password and an empty user password, just to set permissions. My first validator rejected all of them. It now tries an empty password and only rejects files that really need one.
- The Gemini free tier ran out of daily embedding quota partway through loading the corpus. Instead of making uploads wait a day, every passage also gets a vector from a small local model (bge-small on ONNX Runtime). Search uses that until the hosted vectors are filled in later. Answers fall back from Gemini to Groq the same way.
- A 299-page PDF got stuck in "processing" after I restarted the worker a few times. Jobs now send a heartbeat while they run. A job with no heartbeat is picked up again, and once it runs out of attempts it is marked failed so it can be retried or deleted.

## Known limitations

- Scanned PDFs without a text layer are rejected; OCR is not implemented.
- The original PDF opens in the browser's viewer at the cited page; the passage highlight is shown on the extracted page text, not drawn on the PDF.
- Voice uses the browser's speech services. Recognition works in Chrome, Edge and Safari, not Firefox, and Chrome sends audio to its speech service.
- Classification is rule-based on the first pages and can be overridden at upload.
- Rate limiting is in-process; a multi-instance deployment needs a shared store such as Redis.
- The quality of answers depends on the configured LLM; small local models follow the quoting rules less reliably, which shows up as withheld statements rather than wrong citations.

## License

MIT. See [LICENSE](LICENSE).
