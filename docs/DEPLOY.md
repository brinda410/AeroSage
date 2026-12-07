# Deploying for free: Render + Neon

AEROSAGE runs as **one Docker web service on Render's free plan**, with **Postgres on Neon's free plan**. The API serves the web app, runs the ingestion worker in a background thread, and stores the original PDFs in Postgres, because free Render services have no persistent disk. Neither service needs a card.

| Piece | Where | Free-plan limits that matter |
|---|---|---|
| Web app + API + worker | Render web service (`deploy/Dockerfile`) | Sleeps after 15 minutes idle, and the first request then takes about a minute. 750 instance hours a month. Local disk is wiped on restart, which is why files live in Postgres. |
| Postgres + pgvector | Neon | 1 GB per project, and it scales to zero when idle. The 20-document corpus fits comfortably. |
| Answers | Groq (free key), with Gemini as the backup | Groq answers first because its free tier allows far more requests per day. If Groq refuses or is down, Gemini answers. |
| Embeddings | Google Gemini API (free key) | Daily and per-minute quotas. If Gemini refuses (quota, bad key, outage), uploads still finish and are searchable by full text and identifier; the vectors are added when Gemini accepts requests again. |
| Backup embeddings | Cohere trial key (free, no card) | A second vector for every passage, from a different company, so vector search keeps working when Gemini's daily quota is used up. The trial key allows 1,000 calls a month, resetting monthly, Each call embeds up to 96 passages, so the 20-document corpus takes about 40 calls, and each search uses one more. The local bge-small model is in the image too, but it does not fit in 512 MB next to PDF parsing. |

Render's own free Postgres is deleted after 30 days, which is why the database is on Neon instead.

## Steps

1. **Push the repository to GitHub.** See the GitHub steps in the project notes, and run the secret scan in [SECURITY.md](SECURITY.md) first.
2. **Create the database.**
   1. Go to [neon.com](https://neon.com), sign up, and click **New project**. Pick the region closest to you, and use Postgres 16 or 17.
   2. On the dashboard, click **Connect**. Turn **Connection pooling off** and copy the connection string. It looks like `postgresql://user:pass@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`.
   3. The app's first start runs the migrations, which also enable `pgvector`. You don't need to set anything up in Neon.
3. **Create the Render service** (a plain Web Service, not a Blueprint).
   1. If an older AEROSAGE service or Blueprint exists in Render, delete it first (service → **Settings** → **Delete Web Service**; Blueprints → **Delete**), so two services don't share one database.
   2. Click **New → Web Service**, connect GitHub, and pick the repository.
   3. Set **Language** to **Docker**, **Branch** to `main`, **Dockerfile Path** to `./deploy/Dockerfile`, **Docker Build Context Directory** to `.`, and **Instance Type** to **Free**.
   4. Under **Advanced**, set **Health Check Path** to `/api/health/live`.
   5. Under **Environment Variables**, add these (**Add from .env** accepts them pasted as `KEY=value` lines):

      | Key | Value |
      |---|---|
      | `AEROSAGE_ENV` | `production` |
      | `AEROSAGE_JWT_SECRET` | a long random string (press **Generate**) |
      | `AEROSAGE_DATABASE_URL` | the Neon string from step 2 |
      | `AEROSAGE_CORS_ORIGINS` | `["https://<your-service>.onrender.com"]` |
      | `AEROSAGE_LLM_PROVIDER` | `openai` |
      | `AEROSAGE_LLM_MODEL` | `openai/gpt-oss-20b` |
      | `AEROSAGE_LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
      | `AEROSAGE_LLM_API_KEY` | your Groq key |
      | `AEROSAGE_LLM_FALLBACK_PROVIDER` | `openai` |
      | `AEROSAGE_LLM_FALLBACK_MODEL` | `gemini-3.5-flash-lite` |
      | `AEROSAGE_LLM_FALLBACK_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` |
      | `AEROSAGE_LLM_FALLBACK_API_KEY` | your Gemini key |
      | `AEROSAGE_EMBEDDING_PROVIDER` | `openai` |
      | `AEROSAGE_EMBEDDING_MODEL` | `gemini-embedding-001` |
      | `AEROSAGE_EMBEDDING_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` |
      | `AEROSAGE_EMBEDDING_API_KEY` | your Gemini key |
      | `AEROSAGE_EMBEDDING_INPUTS_PER_MINUTE` | `90` |
      | `AEROSAGE_BACKUP_EMBEDDING` | `openai` |
      | `AEROSAGE_BACKUP_EMBEDDING_MODEL` | `embed-v4.0` |
      | `AEROSAGE_BACKUP_EMBEDDING_BASE_URL` | `https://api.cohere.ai/compatibility/v1` |
      | `AEROSAGE_BACKUP_EMBEDDING_API_KEY` | your Cohere trial key from [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) |
      | `AEROSAGE_BACKUP_EMBEDDING_INPUTS_PER_MINUTE` | `300` |
      | `AEROSAGE_RERANK_PROVIDER` | `cohere` |
      | `AEROSAGE_RERANK_MODEL` | `rerank-v3.5` |
      | `AEROSAGE_RERANK_API_KEY` | the same Cohere trial key |
      | `AEROSAGE_RERANK_CALLS_PER_MINUTE` | `10` |

      Paste keys with no spaces or quotes around them. Never put them in the repository.
   6. Click **Deploy Web Service**. The first build takes a few minutes.
4. **Check it.**
   1. Open `https://<your-service>.onrender.com/api/health/ready`. It should return `{"status":"ok","database":"ok"}`.
   2. Open the site, create an account, and upload a PDF.
5. **Load the evaluation corpus from GitHub Actions**, so nothing runs on your laptop:
   1. Create an account on the site that you only use for evaluation.
   2. In the GitHub repository, go to **Settings → Secrets and variables → Actions** and add `EVAL_EMAIL` and `EVAL_PASSWORD` for that account.
   3. Go to **Actions → evals → Run workflow**, choose `load-corpus`, and run it.

   - It skips documents that are already uploaded and spaces out the uploads, so it's safe to run again.
   - Ingestion runs on the server and is throttled to the Gemini free quota, so 20 documents take a while. If the daily embedding quota runs out, the rest fail with a rate-limit message; press Retry on them the next day.
   - Once every document shows READY, run the workflow again with `evaluate`. The summary table appears on the run's page and the full results are attached as `eval-results`.

   The same scripts run locally too: `python -m evals.fetch_corpus --api https://<your-service>.onrender.com --email ... --password ...` from `backend/`.

## Notes

- **HTTPS:** Render serves HTTPS, so the session cookies (Secure, HttpOnly, SameSite=Strict) and HSTS work as intended.
- **Why one service:** the web app and API share one origin, so no cross-site cookie or CORS exceptions are needed.
- **Updating:** every push to `main` redeploys (Auto-Deploy is on by default). Migrations run on start.
- **Running your laptop and Render together:** they use separate databases, so an account or document on your laptop does not exist on the live site. Create the account on the live site and upload there (or run the `load-corpus` workflow). Never point your local `.env` at the Neon database you demo from.
- **Free-tier sleep:** when the service sleeps, the background worker stops too. Uploads that are still queued continue on the next visit.
