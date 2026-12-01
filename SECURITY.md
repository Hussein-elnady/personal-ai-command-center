# Security Policy & Architecture

**Personal AI Intelligence & Content Command Center** is designed as a **local-first, single-user** application.

## Built-In Security Protections
1. **Localhost-Only Binding**: `scripts/serve_dashboard.py` binds strictly to `127.0.0.1:8765` and is never exposed to the public internet or LAN.
2. **CSRF / Cross-Origin Protection**: All state-mutating `POST /api/*` endpoints verify the HTTP `Origin` / `Referer` header and reject cross-site requests from other browser tabs.
3. **SSRF Protection**: URL fetching endpoints (`/api/ai/summarize_url` and `/api/academic/download_pdf`) resolve target hostnames and block `localhost`, loopback (`127.0.0.0/8`), private LAN ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), and cloud metadata IPs (`169.254.169.254`).
4. **Path Traversal Protection**: File read/write/delete operations validate resolved paths strictly inside their designated workspace folders (`drafts/`, `inbox/`, `skill-proposals/`, `skills/`) and enforce strict slug regex validation for skill names.
5. **Secrets & Personal Data Isolation**: `.gitignore` strictly excludes `state/` (including `state/settings.json` API keys and Telegram tokens), `inbox/`, `drafts/`, `digests/`, `papers/`, `dashboard/index.html`, and personal `config/*.json` files.
6. **Human-in-the-Loop & Prompt Injection Defense**: Social scraping is strictly read-only; no posts, comments, or DMs are ever sent automatically, and skill proposals require explicit user approval before installation.

## Reporting a Vulnerability
If you discover a security issue, please open a private security advisory on GitHub rather than posting exploit details publicly.
