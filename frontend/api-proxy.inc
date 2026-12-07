proxy_pass http://api:8000;
proxy_set_header Host $host;
# Overwrite, never append: the API trusts this header for per-client rate limits.
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_read_timeout 600s;
