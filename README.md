# FINORA

**Speak. Track. Understand. Grow.**

FINORA is an AI-powered personal financial operating system. It aims to be your expense tracker, accountant, budgeting assistant and financial analyst in one secure, beautifully designed product.

> **Build status:** all ten phases have a working, tested core: ledger, imports, analytics (31 charts), voice and receipt capture, budgets, goals, subscriptions, debts, calendar, copilot, forecasting, health score, digital twin, insights, agents, rules, reports, document vault, shared expenses and offline capture. Some features are deliberately simpler than the original spec, for example the copilot uses keyword routing and image OCR needs Tesseract. [PROGRESS.md](PROGRESS.md) lists exactly what is done, what is tested and what is simplified.

| | |
|---|---|
| Frontend | Next.js 16 (App Router, Turbopack, Cache Components) · React 19 · TypeScript · Tailwind CSS 4 · Motion · TanStack Query · Zustand · Radix · cmdk · Recharts |
| Backend | Python · FastAPI · PyMongo · Pydantic 2 · Argon2id · PyOTP · cryptography · numpy · reportlab · openpyxl · pdfplumber |
| Data | MongoDB replica set (Atlas or self-hosted) with GridFS for the encrypted vault · Redis (optional) |
| Quality | pytest · Ruff · ESLint · Playwright · axe-core |
| Ops | Docker (multi-arch, ARM64 / Raspberry Pi 5) · Docker Compose · GitHub Actions |

Documentation: [Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [API](docs/API.md) · [Design system](docs/DESIGN_SYSTEM.md)

---

## Quick start (local development, no Docker)

**Requires:** Python 3.11+, Node.js 20.9+ (22 LTS recommended), Git, and a MongoDB **replica set**: either MongoDB Atlas (the free tier works) or a local `mongod`. FINORA uses multi-document transactions, so a plain standalone `mongod` won't work.

A local single-node replica set (Windows example; on Linux/macOS use your normal paths):

```powershell
mongod --dbpath C:\data\finora --port 27017 --replSet rs0 --bind_ip 127.0.0.1
mongosh --eval "rs.initiate()"     # once, in a second terminal
```

Then use `FINORA_MONGODB_URI=mongodb://127.0.0.1:27017/?replicaSet=rs0&directConnection=true`.

### 1. Backend (terminal 1)

**Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m app.cli generate-secrets     # writes backend/.env with fresh keys
# edit backend/.env: set FINORA_MONGODB_URI (Atlas: replace <db_password> with your database user's password)
.\.venv\Scripts\python.exe -m app.cli migrate               # creates indexes (the API also does this at start-up)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Linux / macOS:**

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m app.cli generate-secrets
# edit backend/.env: set FINORA_MONGODB_URI
.venv/bin/python -m app.cli migrate
.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

The API docs are at <http://localhost:8000/api/docs>.

> ⚠️ `generate-secrets` creates `FINORA_ENCRYPTION_KEYS`. Back it up. If you lose it, encrypted fields and vault files can't be recovered.
>
> If `FINORA_MONGODB_URI` still contains `<db_password>`, the API refuses to start and tells you so.

**Try it with sample data:** `python -m app.cli seed-demo` creates a separate demo account (`demo@example.com`) filled with clearly-labelled fictional data and prints its password. The app shows a permanent "Demo account" banner for it. Demo data is never mixed into a real account.

### 2. Frontend (terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. The frontend proxies `/api/*` to `http://127.0.0.1:8000`. To change that, set `FINORA_API_URL`.

---

## Tests

```bash
# Backend: unit, API, security, data isolation, every module (needs a MongoDB replica set)
cd backend
.venv/Scripts/python -m pytest        # Windows: .\.venv\Scripts\python.exe -m pytest
.venv/Scripts/ruff check .

# Frontend: types, lint, production build
cd frontend
npm run typecheck
npm run lint
npm run build

# End-to-end: starts an isolated API (fresh, auto-dropped database) and Next dev server automatically
npx playwright install chromium   # first time only
npm run test:e2e
```

Both suites expect a replica set at `mongodb://127.0.0.1:27018/?replicaSet=rs0&directConnection=true` by default. Override it with `FINORA_TEST_MONGODB_URI` (pytest) or `FINORA_E2E_MONGODB_URI` (Playwright). Each run uses a randomly named database and drops it afterwards. Don't point the tests at a production cluster.

---

## Deploy with Docker

```bash
cp .env.example .env          # then fill in the secrets (commands are in the file)

# Option A: MongoDB Atlas. Set FINORA_MONGODB_URI in .env, then:
docker compose up -d --build

# Option B: bundled local MongoDB replica set + Redis
docker compose --profile local-db up -d --build
```

The app is served on port **5087** (change it with `FINORA_WEB_PORT`). The API isn't published on the host; the web container reaches it internally. The API container creates indexes on start.

### Raspberry Pi 5 on port 5087

Use Raspberry Pi OS **64-bit** and install Docker (`curl -fsSL https://get.docker.com | sh`). Then, in the project folder:

```bash
cp .env.example .env        # fill in FINORA_ENCRYPTION_KEYS, FINORA_SESSION_SECRET and FINORA_MONGODB_URI (or use --profile local-db)
docker compose up -d --build
```

Open `http://<pi-address>:5087` from another device on your network. Find the address with `hostname -I`. The images are multi-arch. The bundled MongoDB image needs an ARMv8.2-A CPU, which a Pi 5 has and a Pi 4 doesn't (use Atlas on a Pi 4).

**HTTP or HTTPS?** In `production` mode FINORA only sends its session cookie over HTTPS, so signing in over plain `http://<pi-address>:5087` won't work.

- **Recommended:** keep `FINORA_ENVIRONMENT=production` and `FINORA_COOKIE_SECURE=true`, and put Cloudflare Tunnel or Caddy (HTTPS) in front of port 5087. Set `FINORA_PUBLIC_ORIGIN` to the HTTPS address, and set `FINORA_TRUSTED_PROXY_COUNT` to the number of proxies in front.
- **Home network only, plain HTTP:** set `FINORA_ENVIRONMENT=development`, `FINORA_COOKIE_SECURE=false` and `FINORA_PUBLIC_ORIGIN=http://<pi-address>:5087`. Traffic, including your password, is then unencrypted on your network, and the API docs page is enabled. Don't expose this setup to the internet.

**Without Docker** (Python 3.11+ and Node 22 on the Pi), run in two terminals:

```bash
cd backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm ci && npm run build && npm start      # serves on 0.0.0.0:5087
```

**Operations:**

```bash
docker compose exec api python -m app.cli purge         # apply retention policies (cron daily)
docker compose exec api python -m app.cli rotate-keys   # after prepending a new key to FINORA_ENCRYPTION_KEYS
docker compose exec api python -m app.cli backup /tmp/finora.jsonl && docker compose cp api:/tmp/finora.jsonl .   # then encrypt the backup
```

---

## External services and costs

Nothing paid is required. Every external provider is optional, off by default, and configured in `backend/.env`:

| Capability | What FINORA does without it | Optional provider | Cost |
|---|---|---|---|
| Database | — | MongoDB Atlas, or self-hosted MongoDB | Atlas free tier available; larger tiers paid |
| Voice | Browser speech recognition (Chrome/Edge; en-IN, hi-IN) or typed text, parsed locally | Server-side speech-to-text is **not implemented yet** | — |
| Receipt OCR | PDF receipts with a text layer work out of the box; for images you type or paste the text | Local Tesseract + `pip install pytesseract` (not bundled) | Free |
| Copilot wording | Answers built from deterministic tools | `FINORA_LLM_PROVIDER=anthropic` (`pip install anthropic`) or `openai_compatible` (e.g. local Ollama) | Anthropic is a **paid API**; a local model is free |
| Exchange rates | Manual rates you enter | ECB reference rates via Frankfurter (`FINORA_FX_PROVIDER_URL`) | Free |
| Rate limiting across instances | In-memory limiter | Redis (`FINORA_REDIS_URL`) | Free (self-hosted) |
| E-mail / bank data | Upload statements (CSV/XLSX/PDF), saved `.eml` alerts, or pasted SMS alerts | None connected. FINORA never asks for bank, e-mail or UPI passwords, PINs, CVVs or OTPs | — |

Financial data is never sent to an external AI provider unless an administrator configures one **and** the user switches on **Settings → AI & privacy**. Even then, only the question and computed aggregates are sent.

## Security at a glance

Argon2id passwords · hashed server-side sessions · CSRF protection · TOTP 2FA with recovery codes · field encryption at rest with key rotation · rate limiting · strict per-user isolation · audit log · data export and account deletion · no banking passwords, PINs, CVVs or OTPs, ever. Full details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#5-security-model).

FINORA provides financial insights, not regulated financial advice. The financial health score is an internal wellness metric, not a credit score.
