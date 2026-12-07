# AEROSAGE

A research workstation for aviation safety and maintenance documentation.

AEROSAGE ingests PDFs such as Airworthiness Directives, 14 CFR parts, NTSB reports and maintenance references, and keeps page-level provenance for everything it extracts. Retrieval combines full-text search, vector search and exact matching on aviation identifiers. Answers are built from statements that quote their sources; each quote is checked against the stored page text before it is shown, so every citation opens the page it came from with the passage highlighted. You can ask questions by typing or by voice, and follow-up questions keep the context of the investigation.

Answers are research support drawn from the indexed documents. They are not maintenance instructions or regulatory approval.

[![ci](https://github.com/YOUR_USERNAME/aerosage/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR_USERNAME/aerosage/actions/workflows/ci.yml)

## Features

- **Ingestion**: PDF validation (signature, size, encryption, embedded scripts), per-page extraction, classification, identifier and revision extraction, duplicate detection, document versions, and a background worker with retries.
- **Retrieval**: page-bounded chunks; full-text, vector (pgvector) and identifier search (AD, CFR, NTSB, ATA, AC) fused with RRF; optional cross-encoder reranking; only the latest version of each document is searched.
- **Research**: follow-up aware conversations; prompt-injection handling for document text (context tags neutralized, instruction-like passages flagged, quoted instructions never accepted as evidence); statements labelled documented, interpretation or not established; every quote checked against the cited page; retrieval diagnostics with each answer.
- **Interface**: conversation and evidence viewer side by side, a compare view that lines up the matching passages of 2 to 4 documents, repository with live processing status, document explorer, searchable investigation history with Markdown export, dark and light themes, keyboard navigation.
- **Voice**: browser speech recognition and synthesis, interruptible playback, text fallback.
- **Platform**: JWT auth, per-user isolation, rate limits, strict CORS, security headers, JSON logs with request ids, health checks, Alembic, Docker Compose, CI.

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

`run_eval` also writes `evals/results/<timestamp>-summary.md`, a table to paste below as produced. For a hands-on check, see [docs/TESTING.md](docs/TESTING.md).

<!-- Paste the latest evals/results/*-summary.md here, with the date, LLM and embedding model used. -->

## Deployment

A free setup on Render (one Docker service) and Neon (Postgres with pgvector) is described in [docs/DEPLOY.md](docs/DEPLOY.md). Security controls and the pre-push secret scan are in [docs/SECURITY.md](docs/SECURITY.md).

## Configuration

All settings are environment variables prefixed `AEROSAGE_` (see `.env.example` and `backend/app/core/config.py`). Notable ones:

| Variable | Default | Purpose |
|---|---|---|
| `AEROSAGE_EMBEDDING_PROVIDER` | `local` | `local` (bge-small-en-v1.5), `openai`, or `hashing` (offline lexical baseline) |
| `AEROSAGE_LOCAL_MODELS` | `1` | `0` builds the Docker image without PyTorch (use with hosted or hashing embeddings) |
| `AEROSAGE_RERANK_MODEL` | unset | cross-encoder for reranking, e.g. `BAAI/bge-reranker-base` |
| `AEROSAGE_STORAGE_BACKEND` | `disk` | `database` keeps original PDFs in Postgres, for hosts without a persistent disk |
| `AEROSAGE_EMBEDDED_WORKER` | `false` | `true` runs ingestion inside the API process (single-service hosting) |
| `AEROSAGE_STATIC_DIR` | unset | folder of the built web app for the API to serve (single-service hosting) |
| `AEROSAGE_LLM_PROVIDER` / `AEROSAGE_LLM_MODEL` | `ollama` / `llama3.1:8b` | answer generation |
| `AEROSAGE_LLM_BASE_URL`, `AEROSAGE_EMBEDDING_BASE_URL` | unset | point the `openai` provider at any OpenAI-compatible API (Gemini, Groq); see `.env.example` |
| `AEROSAGE_MAX_UPLOAD_MB` | `40` | upload limit |
| `AEROSAGE_ASKS_PER_MINUTE` | `20` | per-user question rate limit |

## Troubleshooting

- `exec format error` from the `db` container usually means a damaged or wrong-architecture image, often after a pull was interrupted on a full disk. Run `docker compose down`, `docker image rm pgvector/pgvector:pg16`, free space with `docker system prune`, then `docker compose up --build` again.
- Low disk space: set `AEROSAGE_LOCAL_MODELS=0` and use hosted embeddings, which removes PyTorch from the image.

## Known limitations

- Scanned PDFs without a text layer are rejected; OCR is not implemented.
- The original PDF opens in the browser's viewer at the cited page; the passage highlight is shown on the extracted page text, not drawn on the PDF.
- Voice uses the browser's speech services. Recognition works in Chrome, Edge and Safari, not Firefox, and Chrome sends audio to its speech service.
- Classification is rule-based on the first pages and can be overridden at upload.
- Rate limiting is in-process; a multi-instance deployment needs a shared store such as Redis.
- The quality of answers depends on the configured LLM; small local models follow the quoting rules less reliably, which shows up as withheld statements rather than wrong citations.

## License

MIT. See [LICENSE](LICENSE).
