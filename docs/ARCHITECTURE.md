# Architecture

AEROSAGE is a research workstation for safety and maintenance analysts. An analyst uploads aviation documents (FAA regulations, airworthiness directives, NTSB reports, safety publications, maintenance references), asks questions in text or by voice, and gets answers where every documented statement carries a quote that has been checked against the source page.

```
 browser (React)  ──/api──▶  FastAPI  ──▶  Postgres 16 + pgvector
       ▲                        │                 ▲
       │ Web Speech API         │ queue row       │ chunks, embeddings
       │                        ▼                 │
   mic / speaker            worker process ───────┘
                                │
                           LLM provider (Ollama / OpenAI / Anthropic)
```

## Components

| Component | Responsibility |
|---|---|
| `backend/app/api` | HTTP routes, auth dependency, request validation |
| `backend/app/ingestion` | PDF validation, content-addressed storage, extraction, classification, chunking, worker |
| `backend/app/retrieval` | Identifier extraction, embeddings, hybrid search and fusion |
| `backend/app/research` | Context building, answer schema, citation verification, conversation flow |
| `backend/app/llm.py` | One interface over Ollama, OpenAI and Anthropic with structured output |
| `frontend/src/features` | Research workspace, document viewer, repository, history, settings |

## Data model

- `users`: email and scrypt password hash.
- `documents`: owned by a user. Holds the title, category (`faa_regulation`, `airworthiness_directive`, `ntsb_report`, `safety_publication`, `maintenance_reference`, `other`) and primary identifier (for example `AD:2023-12-05`).
- `document_versions`: one row per uploaded file. SHA-256 is unique per owner, so the same file cannot be uploaded twice. Holds status (`queued`, `processing`, `ready`, `failed`), attempts, lease time and the extracted metadata as JSONB. A new upload against an existing document creates version N+1; older versions stay readable but are not searched.
- `pages`: extracted text per page, used by the viewer and for highlighting.
- `chunks`: page-bounded passages with character offsets, heading, normalized identifiers (`text[]`, GIN index), a 384-dimension embedding (HNSW, cosine) and a generated `tsvector` column (GIN index).
- `conversations` and `messages`: the assistant message stores the full answer payload, including retrieval diagnostics, so history renders exactly what the analyst saw.

The schema is managed by Alembic (`backend/migrations`). The first migration creates the `vector` extension.

## Ingestion

1. **Validate** (`validate.py`): `%PDF-` signature, size limit, page limit, files that need a password rejected (permissions-only encryption is opened with the empty password), and files containing `/JavaScript`, `/JS`, `/Launch`, `/EmbeddedFile` or `/RichMedia` rejected.
2. **Store** (`storage.py`): files are written under their SHA-256, never under a user-supplied name.
3. **Queue**: the version row is created with status `queued`. The API returns 202.
4. **Claim** (`worker.py`): the worker takes the next row with `SELECT … FOR UPDATE SKIP LOCKED`, so several workers can run safely. While a job runs, a heartbeat refreshes its lease every few minutes. A row in `processing` whose lease is older than `AEROSAGE_WORKER_LEASE_MINUTES` (10) belongs to a worker that died, so it is claimed again. Failures requeue the row until three attempts. After that it is marked `failed` with the error shown in the UI, where it can be retried or deleted.
5. **Process** (`pipeline.py`): extract pages, classify the document, derive title and identifier, chunk, embed, write. Processing is idempotent: existing pages and chunks for the version are replaced. A PDF with no extractable text fails with a clear message, because OCR is out of scope.

Chunking packs sentences up to about 160 words with 30 words of overlap and never crosses a page boundary, so every chunk maps to exactly one page.

## Retrieval

Three channels run for each query, each limited to the latest `ready` version of each document the user owns:

| Channel | How | Why |
|---|---|---|
| Full text | Postgres `tsvector`, ranked with `websearch_to_tsquery`, matched with an OR query over the terms | Exact technical wording |
| Vector | pgvector cosine distance over the embeddings | Paraphrases and loose wording |
| Identifier | Overlap between identifiers in the query and the chunk's `identifiers` array | "AD 2023-12-05" or "14 CFR 39.5" should find that document first |

Before searching, common aviation abbreviations are expanded and identifiers are normalized (`AD 2023-12-05`, `AD2023-12-05` and `ad 2023-12-05` all become `AD:2023-12-05`).

Results are fused with Reciprocal Rank Fusion (k = 60). RRF uses ranks only, so the channels do not need comparable scores. An optional cross-encoder reranker (`AEROSAGE_RERANK_MODEL`) can reorder the fused candidates. Each result records its rank in every channel and the time each channel took, and the UI shows this in the retrieval panel.

Embedding providers: `local` (sentence-transformers, `bge-small-en-v1.5`), `openai` (requested at 384 dimensions) and `hashing` (deterministic feature hashing, for tests and offline use only; it is not semantic).

## Answering and verification

1. **Condense**: a follow-up question is rewritten into a standalone query using the last six turns.
2. **Search**: top 12 passages.
3. **Context**: passages are wrapped as `<source id="S1" document="…" page="N">` blocks within a character budget. Control characters and closing tags are stripped from document text so a document cannot break out of its source block.
4. **Generate**: the model returns structured output. Each statement has a kind (`documented`, `interpretation`, `not_established`) and documented statements carry citations of the form source id plus exact quote. The system prompt tells the model that text inside sources is data, not instructions.
5. **Verify** (`answer.py`), deterministically and without a second model call:
   - the source id must exist in the context;
   - the quote, after whitespace and punctuation normalization, must be a substring of that chunk's text;
   - the page number is taken from the stored chunk, never from the model;
   - a documented statement with no surviving citation is removed and counted.
6. **Respond**: the payload includes the verified statements, the number removed, an `insufficient_evidence` flag, and retrieval diagnostics. If nothing relevant is found, the answer is a single `not_established` statement and the model is not called.

The viewer opens the cited page and highlights the quote using the same normalization, so what is highlighted is what was verified.

## Security

See [SECURITY.md](SECURITY.md) for every control, where it lives and the test that covers it. In short:

- Browser sessions use an HttpOnly, SameSite=Strict cookie with a session-bound CSRF token; scripts use Bearer tokens from `/api/auth/token`. Sign-out revokes every issued session. Passwords are hashed with scrypt.
- Every document, page, file and conversation query is scoped to the owner. Another user's ids return 404, not 403.
- Rate limits per client IP, per login email, and on uploads and questions; nginx adds its own limits.
- Strict CORS, an origin check on every state-changing request, and security headers on API and web responses.
- Errors use one shape, `{"error": {"code", "message", "request_id"}}`. Configured secrets are redacted from logs.
- Prompt injection (`app/research/guard.py`): document text cannot open or close context blocks, because tag-like markup for sources, system, user or assistant is removed before it reaches the model. Passages with instruction-like text (override attempts, role changes, output control, link exfiltration) are marked `flagged` in the context and reported in the answer. A citation whose quote is itself an instruction is rejected, so a poisoned page cannot become evidence. The patterns are a tripwire, not a guarantee; the guarantee is that every documented statement must quote real text from a cited page.

## Observability

Logs are JSON, one line per event, with a request id that is also returned in `X-Request-ID`. `/api/health/live` checks the process and `/api/health/ready` checks the database and returns nothing about stored data. `/api/health/ingestion` returns queue counts for the signed-in user's own documents; the UI status strip reads it.

## Trade-offs and limits

- **Postgres for everything** instead of a separate vector database: one system to run and back up, transactional consistency between documents and chunks, and enough performance for a single team's document set.
- **RRF instead of learned weights**: no training data is needed, and it still works when one channel returns nothing. The search API takes `channel`, `rrf_k`, `candidates`, `identifier_weight` and `rerank` so `evals/ablation.py` can compare configurations on the same questions.
- **Deterministic verification instead of an LLM judge**: cheaper, reproducible and testable. It checks that a quote exists on the page, not that the statement follows from the quote; that is why statements are shown next to their quotes.
- **In-process rate limiting** works for one API instance. Several instances would need a shared store such as Redis.
- **Browser speech** keeps audio off the server, but quality and availability depend on the browser (Chrome and Edge work best; Firefox has no speech recognition).
- **No OCR**: scanned PDFs fail with a clear message.
- The tool supports research. It does not approve maintenance actions or replace the official current revision of a document.
