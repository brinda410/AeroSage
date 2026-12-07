# Security

This document lists each security control in AEROSAGE: where it lives and which test covers it. The controls are grouped by the [OWASP Top 10:2025](https://owasp.org/Top10/2025/0x00_2025-Introduction/) categories. "Tested" names a test in `backend/tests/` or `frontend/src/__tests__/`.

## Controls

| OWASP 2025 | Control | Where | Tested |
|---|---|---|---|
| A01 Broken Access Control | Every document, page, file, search and conversation query is filtered by owner. Another user's ids return 404, so the API never confirms that an id exists. | `app/api/documents.py` `_own_document`, `app/api/research.py` `_own`, `app/retrieval/search.py` | `test_security.py::test_users_cannot_reach_each_others_data` |
| A01 | The public health probe reveals no stored data. Queue counts are per user and need a sign-in. | `app/api/health.py` | `test_public_health_reveals_no_data` |
| A01 | There are no admin routes and no roles. Every route except `/api/health/*`, register, login and token requires a signed-in user. | `app/api/*` | `test_auth.py::test_protected_routes_require_token` |
| A01 / CSRF | Browser sessions send the session's CSRF token in `X-CSRF-Token` on every change. The token is an HMAC of the session id, so a token from another session fails. | `app/api/deps.py`, `app/core/session.py`, `frontend/src/lib/api.ts` | `test_cookie_requests_that_change_state_need_csrf_token`, `security.test.ts` |
| A01 / CSRF | State-changing requests whose `Origin` is not the app's own, or that are marked `Sec-Fetch-Site: cross-site`, are rejected. | `app/main.py` `_origin_allowed` | `test_cross_site_origin_blocked` |
| A02 Security Misconfiguration | The app is secure by default: `AEROSAGE_ENV` defaults to production. Production refuses to start without a JWT secret of at least 32 characters or with `*` in CORS. API docs and the OpenAPI schema exist only in development. `debug=False`, and uvicorn runs without `--reload`. | `app/core/config.py`, `app/main.py`, `backend/Dockerfile` | `test_production_refuses_weak_config` |
| A02 | Strict CORS: only listed origins, methods and headers are allowed. | `app/main.py`, `AEROSAGE_CORS_ORIGINS` | `test_cors_only_allows_listed_origins` |
| A02 | API responses carry `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, COOP, CORP, `Cache-Control: no-store` and `CSP: default-src 'none'`. HSTS is added when cookies are Secure. | `app/main.py` `SECURITY_HEADERS` | `test_security_headers_on_api_responses` |
| A02 | The web server sends a CSP (`script-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`) and hides its version. It refuses to serve dotfiles, `.map`, `.env`, `.log` or backup files. | `frontend/nginx.conf` | Manual (see "Checking it yourself") |
| A02 | Database: the port is not published, the password is required (Compose refuses to start without it), and the app warns at startup if the password is still the default. The web port is bound to 127.0.0.1. Containers run with `no-new-privileges`, and the API runs as a non-root user. | `docker-compose.yml`, `backend/Dockerfile`, `Settings.weak_settings` | Manual |
| A03 Software Supply Chain | Minimum versions are pinned to current patched releases, and the lockfile is used (`npm ci`). In CI, `pip-audit` and `npm audit` fail the build on known vulnerabilities. | `backend/pyproject.toml`, `frontend/package-lock.json`, `.github/workflows/ci.yml` | CI job `security` |
| A04 Cryptographic Failures | Passwords are hashed with scrypt (N=2^14, r=8, salted per password) and compared in constant time. JWTs are HS256 with `iss`, `aud`, `exp`, `iat` and `jti` all required. | `app/core/security.py` | `test_passwords_are_hashed_with_salt`, `test_jwt_carries_issuer_audience_and_expiry`, `test_tampered_or_foreign_tokens_rejected` |
| A04 | Session cookie: `HttpOnly`, `SameSite=Strict`, `Path=/api`, and `Secure` outside development. The token never appears in the response body or in browser storage. | `app/core/session.py` | `test_login_sets_httponly_strict_cookies_and_no_token_in_body`, `test_cookies_are_secure_outside_development` |
| A05 Injection | SQL: every query goes through SQLAlchemy with bound parameters, and no user input is formatted into SQL. | `app/retrieval/search.py`, `app/api/*` | Covered by the retrieval tests |
| A05 / XSS | React escapes all text. There is no `dangerouslySetInnerHTML`. Stored source URLs are rendered as links only if they are http(s). Uploads accept only http(s) source URLs without credentials. File names are reduced to safe characters. Form text has control characters removed. | `frontend/src/features/documents/DocumentExplorer.tsx` `safeHref`, `app/api/documents.py` `safe_filename`, `clean_text` | `security.test.ts`, `test_upload_rejects_non_pdf_and_cleans_names`, `test_upload_rejects_credentialed_or_script_source_urls` |
| A05 / Prompt injection | Document text cannot open or close prompt blocks. Instruction-like passages are flagged, and a quote that is itself an instruction is rejected as evidence. | `app/research/guard.py`, `context.py`, `answer.py` | `test_injection.py` |
| A06 Insecure Design | Uploads are checked for size, `%PDF-` magic bytes and declared content type. PDFs with JavaScript, launch actions, attachments or rich media are rejected, as are encrypted files and page counts over the limit. Files are stored under their SHA-256, never under the user's file name. Downloads are served with `CSP: sandbox`. | `app/ingestion/validate.py`, `storage.py`, `app/api/documents.py` | `test_ingestion.py`, `test_pdf_download_is_sandboxed` |
| A07 Authentication Failures | Rate limits: 20 logins per minute per IP, 5 per minute per email address, and 10 registrations per minute per IP. nginx adds 10 requests per minute per IP on `/api/auth/`. | `app/api/auth.py`, `frontend/nginx.conf` | `test_login_attempts_limited_per_email` |
| A07 | A login with an unknown email does the same scrypt work as a real one, so timing doesn't reveal which accounts exist. Registration rejects common passwords, passwords with fewer than 4 distinct characters, and passwords that contain the email name. | `app/core/security.py` | `test_weak_passwords_rejected` |
| A07 | Sign-out increments `users.token_version`, which revokes every session and script token issued so far. Sessions expire after 8 hours. | `app/api/auth.py` `logout`, migration `0002` | `test_logout_revokes_cookie_and_existing_tokens` |
| A07 / Rate limiting | Every API route is limited to 300 requests per minute per client IP (health probes are exempt), with per-user limits on uploads and questions. nginx adds 10 requests per second with a burst of 40, and it overwrites `X-Forwarded-For` so clients can't spoof their address. | `app/main.py`, `app/core/ratelimit.py`, `frontend/api-proxy.inc` | `test_global_rate_limit` |
| A08 Integrity Failures | Docker images are built from the lockfile. Secrets are kept out of images through `.dockerignore`. In CI, gitleaks scans the whole git history. | `.dockerignore`, `.github/workflows/ci.yml` | CI job `security` |
| A09 Logging & Alerting | Logs are JSON with request ids. Failed logins and blocked cross-site requests are logged without passwords. The JWT secret, API keys and database password are redacted if they ever appear in a log line. Incoming request ids are reduced to safe characters. | `app/core/logging.py`, `app/api/auth.py`, `app/main.py` | `test_failed_login_is_logged_without_password`, `test_secrets_are_redacted_from_logs`, `test_request_id_is_sanitised` |
| A10 Exceptional Conditions | Unhandled errors return one generic 500 shape with a request id. Stack traces go only to the server log. A provider outage returns 503 without provider details. | `app/main.py`, `app/api/research.py` | `test_research.py` |

**Not used on purpose:**
- **An MCP layer.** AEROSAGE doesn't call tools or let the model act. The model only reads retrieved text and returns JSON that is verified against the pages. Adding an MCP server would add a new way in (tool calls driven by possibly poisoned documents) without protecting anything that exists.
- **Server-side URL fetching.** The app never fetches `source_url`. That rules out SSRF.

## What you need to do yourself

### 1. Keep secrets out of git

Run these from the project folder (`aerosage\aerosage`) in PowerShell or Git Bash before you push.

```bash
git check-ignore -v .env            # must print a .gitignore line; if it prints nothing, .env is NOT ignored
git ls-files | findstr /i ".env"    # PowerShell/cmd; must show only .env.example   (Git Bash: git ls-files | grep -i env)
```

If `.env` was ever committed, remove it from the index now and then clean the history (see step 3):

```bash
git rm --cached .env
git commit -m "Stop tracking .env"
```

### 2. Scan the whole history for secrets

You can use [gitleaks](https://github.com/gitleaks/gitleaks), which is free. The image is about 30 MB.

```bash
docker run --rm -v "${PWD}:/repo" zricethezav/gitleaks:latest git /repo -v
```

You can also search for your key prefixes directly. Gemini keys start with `AIza` and Groq keys with `gsk_`:

```bash
git log -p --all | findstr /r "AIza gsk_ JWT_SECRET= API_KEY="
```

If both scans come back empty, you are done.

### 3. If a secret was ever committed

1. **Rotate it first.** Deleting it from history doesn't help once it has been pushed.
   - Gemini: [aistudio.google.com](https://aistudio.google.com/apikey). Delete the key, then create a new one.
   - Groq: console.groq.com, under API keys.
   - JWT secret: generate a new one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. This signs everyone out.
2. Then remove it from history with [git-filter-repo](https://github.com/newren/git-filter-repo) (`pip install git-filter-repo`):

   ```bash
   git filter-repo --invert-paths --path .env
   git push --force --all
   ```

### 4. Set a strong database password

New installs set `POSTGRES_PASSWORD` in `.env`.

If your database was created with the old default (`aerosage`), change it inside the running database, then in `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(24))"
docker compose exec db psql -U aerosage -c "ALTER USER aerosage PASSWORD 'PASTE_NEW_PASSWORD';"
# put the same value in .env as POSTGRES_PASSWORD=..., then:
docker compose up -d
```

### 5. Production checklist

- `AEROSAGE_ENV=production` and `AEROSAGE_JWT_SECRET` are set, with at least 32 random characters.
- Serve the app over HTTPS when it isn't on localhost. Session cookies are Secure, and HSTS is sent.
- `AEROSAGE_CORS_ORIGINS` lists only your real address.
- Keep the web port bound to `127.0.0.1` unless you mean to share the app.
- Run `pip-audit` and `npm audit` (CI runs both) and rebuild images regularly.

## Checking it yourself

```bash
curl -sI http://localhost:8080/ | findstr /i "content-security x-frame x-content"    # web headers
curl -sI http://localhost:8080/.env                                                  # must be 404
curl -s  http://localhost:8080/api/openapi.json                                      # must be 404 in production
```

## Reporting

Please report security problems privately to the repository owner rather than in a public issue.
