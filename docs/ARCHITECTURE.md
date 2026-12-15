# FINORA — System Architecture

> All ten phases have a working, tested core. Where a feature is deliberately simpler than the original spec, this document and [PROGRESS.md](../PROGRESS.md) say so.

## 1. Goals that shape every decision

1. **Financial truth is deterministic.** Every number shown comes from the ledger through tested backend functions. AI may *explain* and *propose*; it never computes or invents figures.
2. **Privacy by default.** Sensitive fields are encrypted at rest. Nothing goes to an external AI provider without explicit, revocable consent.
3. **Runs anywhere.** Windows dev laptop (no Docker; MongoDB Atlas or a local replica set), a Raspberry Pi 5 (ARM64, Docker), or a cloud VM. Every external provider is pluggable and has a local alternative where feasible.
4. **Honest UI.** No fabricated statistics, accuracy scores or integrations. Estimates are labelled as estimates, and unavailable providers are shown as unavailable.

## 2. High-level topology

```mermaid
flowchart LR
  subgraph Client["Browser / installed PWA"]
    UI["Next.js 16 app<br/>React 19 · TanStack Query · Zustand · Motion"]
  end
  subgraph Web["web container (Node)"]
    NX["Next.js server<br/>static shells + proxy.ts<br/>rewrite /api/* → api"]
  end
  subgraph API["api container (Python)"]
    FA["FastAPI<br/>routers → services → models"]
    ENG["Deterministic engines<br/>ledger · analytics · forecasting · simulation · insights"]
    AI["Optional adapters<br/>LLM (consent-gated) · OCR · FX"]
    AG["Agents + rules + scheduler<br/>proposals only"]
  end
  PG[("MongoDB replica set<br/>(Atlas or self-hosted)")]
  RD[("Redis (optional)<br/>distributed rate limits")]
  FS[("GridFS bucket 'vault'<br/>per-file encrypted")]
  UI -- "same-origin HTTPS<br/>HttpOnly session cookie" --> NX
  NX -- "rewrite" --> FA
  FA --> PG
  FA --> RD
  FA --> ENG
  FA --> AI
  AG --> ENG
  AG --> AI
  FA --> FS
```

**Why the rewrite?** The browser only talks to one origin. The session cookie is first-party, HttpOnly, `SameSite=Lax`, and never readable by JavaScript. There is no CORS surface in production.

## 3. Repository layout

```
backend/                      FastAPI service
  app/
    core/        config · crypto · security · money · rate_limit · errors · middleware
    db/          mongo.py (client, UUID ids, transactions) · migrations.py (versioned indexes)
    schemas/     Pydantic request/response models (extra="forbid")
    services/    business logic, one module per domain (ledger, analytics, forecast, simulate,
                 insights, budgets, goals, debts, agents, rules, vault, groups, reports, …)
    api/v1/      thin routers; deps.py = auth + CSRF + RBAC
    cli.py       generate-secrets · migrate · rotate-keys · purge · seed-demo · backup · restore
  tests/         pytest: unit, API, isolation, every module (needs a MongoDB replica set)
frontend/                     Next.js 16 app (App Router, Turbopack, Cache Components)
  src/app/       (marketing) landing · (auth) login/register · (focus) onboarding · (app) 24 module pages
  src/components/ ui primitives · shell · charts (recharts renderers + table view) · finance · landing · security · visuals
  src/lib/       api client · money · finance helpers · offline queue (IndexedDB) · motion tokens · navigation
  src/hooks/     useApi / useApiMutation (TanStack Query) · session · hydration gate
  public/sw.js   service worker: app-shell cache only, never /api
  src/stores/    Zustand UI store (theme, motion mode, sidebar, palette)
  e2e/           Playwright end-to-end + axe accessibility tests
docs/                         this documentation
docker-compose.yml            api · web (+ mongo, redis with --profile local-db)
```

## 4. Backend layering

`router → service → MongoDB` with dependencies flowing one way.

| Layer | Responsibility | Rules |
|---|---|---|
| `api/v1/*` | HTTP shape, status codes, cookies | No business logic; always depends on `Auth` for protected routes |
| `api/deps.py` | Session resolution, **CSRF on every unsafe method**, RBAC | A protected mutation cannot skip CSRF; it is part of authentication |
| `services/*` | Business rules, audit records, transactions | Every query is **scoped by `user_id`** |
| `db/*` | Persistence | Money = integer minor units + ISO currency; UUID string ids; multi-document transactions for ledger writes |
| `core/*` | Cross-cutting primitives | Pure, dependency-light, heavily unit-tested |

Errors use one envelope: `{"error": {"code", "message", "details?"}}`. Validation errors never echo the submitted input, because it may contain passwords.

## 5. Security model

| Concern | Implementation |
|---|---|
| Passwords | Argon2id (m=64 MiB, t=3, p=2). Rehash on login when parameters change. Length-first policy (NIST 800-63B). Dummy-hash verification for unknown emails, so timing doesn't reveal which accounts exist. |
| Sessions | 256-bit opaque token in an HttpOnly cookie. Only an **HMAC-SHA256 (peppered) hash** is stored. Absolute TTL of 14 days, idle timeout of 3 days, server-side revocation. `last_seen` writes are throttled. |
| CSRF | Double-submit token: a separate cookie plus an `X-CSRF-Token` header, checked against a per-session hash. Unsafe requests must be JSON/multipart (form posts get 415), so cross-site forms can't hit the API. |
| 2FA | TOTP (±1 step drift) with replay protection (`totp_last_used_step`). There are 10 single-use recovery codes, stored as keyed hashes. Disabling 2FA requires re-authentication. |
| Encryption at rest | Fernet / MultiFernet field encryption. Keys come from the environment; key rotation uses `python -m app.cli rotate-keys`. Encrypted: full name, TOTP secret, transaction notes, financial memories, receipt text. Vault files use envelope encryption: a random data key per file, wrapped by the application keys. |
| Rate limiting | Sliding window, keyed per IP and per email for login. In-memory for a single process, Redis when configured. |
| Client IP | `X-Forwarded-For` is honoured only for the configured number of trusted proxies, so the header can't be spoofed to dodge rate limits. |
| Headers | API: `no-store`, `default-src 'none'` CSP, `nosniff`, `DENY` framing. Web: CSP restricted to `'self'`, plus a Permissions-Policy that allows camera and mic for self only. |
| Audit | Append-only `audit_logs`: sign-ins, failures, 2FA, sessions, preferences, export, ledger changes. On account deletion `user_id` is cleared and a pseudonymous hash is kept. Retention is configurable (`purge`). |
| Privacy rights | Full JSON export (an exporter registry, so later phases can't forget a table). Account deletion requires password, 2FA when enabled, and a typed confirmation, then cascades. |
| RBAC | `user` / `admin` roles, enforced through the `require_role()` dependency. |

## 6. Money & ledger design

- **Representation:** integer minor units plus an ISO-4217 code. `app/core/money.py` implements the `Money` value object, which is already in place and tested. Exponents vary per currency (KWD and BHD use 3, JPY uses 0). Excess precision is *rejected*, never silently rounded. `allocate()` splits amounts without losing a paisa.
- **Journal model:** one `transactions` document (date, kind, description, merchant, category) with embedded **`postings`** (wallet, signed amount in the wallet's currency, base-currency value and the rate used). Embedding makes every write atomic.
  - `expense` / `income` / `refund`: one posting against the user's wallet.
  - `transfer`: two postings across the user's own wallets. They net to zero in base currency (or carry a recorded FX rate). **Transfers are excluded from every income/expense aggregate by `kind`, not by heuristics.**
  - `adjustment`: a reconciliation correction with a mandatory reason.
- **Balances** = `opening_balance` + Σ postings. They are computed, never stored as mutable totals. Materialised views and caches are optional optimisations and must reconcile.
- **Edits** never overwrite. Each change appends a `transaction_revisions` document (before/after) and an audit event. Updates use optimistic concurrency (`expected_version`).
- **Idempotency:** imports and offline sync carry a client-generated `idempotency_key` (unique per user), and imports keep a content `fingerprint` to detect duplicates.
- **FX:** `exchange_rates` documents (date, base, quote, decimal-string rate, source). A user's manual rate beats the optional ECB reference rate. Converted figures are labelled *estimated*, and each posting stores the rate it used. Without a rate, the amount is reported as unconverted, never guessed.

## 7. Assistant, capture and agents

```mermaid
sequenceDiagram
  participant U as User
  participant API as FastAPI
  participant T as Keyword tool router (user-scoped)
  participant E as Deterministic engines
  participant LLM as Optional LLM adapter
  U->>API: "Can I afford a ₹60,000 laptop?"
  API->>T: pick tool from the question (affordability)
  T->>E: compute from the ledger
  E-->>API: {facts, estimates, suggestions, assumptions}
  alt provider configured AND user consented
    API->>LLM: question + the computed aggregates only
    LLM-->>API: rephrased answer (numbers come from the facts)
  end
  API-->>U: facts / estimates / suggestions, with provenance labels
```

- **Copilot.** Questions are matched by keywords to one of eleven deterministic tools (spending, income, balances, budgets, subscriptions, forecast, health, debts, goals, savings, affordability); anything else gets a help answer listing what it can do. The answer is always built from those tools. A language model is used only to *rephrase*, and only when an administrator has configured one (`FINORA_LLM_PROVIDER`: `anthropic`, which is a paid API, or `openai_compatible` for a self-hosted endpoint such as Ollama) **and** the user has switched on consent. Only the question and the computed aggregates are sent: no transaction notes, account numbers or documents.
- **Voice and quick-add.** The browser's Web Speech API (en-IN / hi-IN) produces text, or the user types it. A local rule-based parser (`services/nlp.py`) understands English, common Hindi/Hinglish words, shorthand amounts (1.5k, 2 lakh), relative dates and several transactions per sentence. It always returns *drafts* that the user reviews. Server-side speech-to-text is not implemented yet; `FINORA_STT_PROVIDER` is reserved for it.
- **Receipts.** Files go into the encrypted vault. Text comes from the PDF text layer (pdfplumber), from local Tesseract if `pytesseract` is installed, or from the user typing or pasting it. The parsed draft is confirmed before it touches the ledger. No receipt is sent to an external service.
- **Prompt-injection defences.** Imported text (receipts, e-mails, statements) is treated as data. It is never placed into model instructions, and tools are read-only.
- **Agents.** Nine deterministic agents (budget guardian, bill watcher, subscription auditor, cash-flow sentinel, goal coach, anomaly detector, categorisation assistant, savings optimiser, briefing agent) produce notifications or *proposals*. A proposal only changes FINORA data (a category, a budget limit, a tracked subscription, a goal earmark) after the user approves it. No agent can move money, pay, cancel a service or contact anyone. Each run is recorded in `agent_runs`, and a failed agent is retried once.
- **Rules engine.** AND/OR condition trees (max depth 3) with actions that change category, tags or flags, or notify. Rules can be dry-run on past data before being applied.
- **Scheduler.** One asyncio task inside the API process, with a MongoDB lease so only one instance works at a time. It posts due recurring items, runs agents when autopilot is on, snapshots the health score, refreshes FX (if configured) and applies retention.

## 8. Forecasting approach

Implemented with numpy only, so it is deterministic and installs cleanly on ARM64:

| Model | Description |
|---|---|
| mean | Average of the last 6 complete months |
| trend | Least-squares linear trend |
| smoothing | Holt's linear exponential smoothing (α 0.5, β 0.2) |

Each model is backtested one step ahead over recent months, and the one with the lowest mean absolute error is used. The 80% interval comes from that model's backtest errors, and the error percentage shown in the UI is the user's own backtest result. With fewer than four complete months the API says there is not enough history instead of guessing. The 60-day cash projection combines scheduled recurring items, subscriptions and loan minimums with average spending per weekday over the last 90 days. There is no seasonal model yet (simplification; see PROGRESS.md).

## 9. Frontend architecture ✅

- **Next.js 16 with Cache Components and Partial Prefetching.** Pages prerender as static shells. User data is fetched client-side through TanStack Query against the same-origin API, and pages render their own skeletons, so every segment stays in the prerendered tree (this is what the framework's instant-navigation validation checks for).
- **`proxy.ts`** (formerly middleware) only checks *cookie presence* to avoid flashing protected screens. The API is the authority on every request.
- **State:** server state lives in TanStack Query and is cleared entirely on sign-out. UI state lives in Zustand (persisted: theme, motion mode, sidebar).
- **Theme and motion boot script** runs before first paint, so there is no flash.
- **Routes kept alive by React `Activity`:** components must tolerate being hidden rather than unmounted. Tests select visible elements only.

## 10. Deployment

- **Docker Compose:** `api` (applies pending index migrations on start, non-root, healthcheck) and `web` (Next standalone, non-root). With `--profile local-db` it also starts `mongo` (single-node replica set, initiated by its healthcheck) and `redis`. Without the profile, point `FINORA_MONGODB_URI` at Atlas. Images are multi-arch (amd64/arm64). The official MongoDB image needs an ARMv8.2-A CPU: Raspberry Pi 5 works, Pi 4 doesn't (use Atlas there).
- **Raspberry Pi 5:** use a 64-bit OS with the same compose file. For public access, put Cloudflare Tunnel (or Caddy) in front of `web` for TLS. Set `FINORA_COOKIE_SECURE=true` and set `FINORA_TRUSTED_PROXY_COUNT` to match the hops.
- **Offline / PWA:** `public/sw.js` caches the app shell only (`/_next/static` cache-first, navigations network-first). It never caches `/api/` responses, so financial data doesn't sit in a shared cache. Transactions entered offline wait in an IndexedDB queue with idempotency keys and are sent when the browser is back online.
- **Secrets:** environment only (`.env` git-ignored). Back up `FINORA_ENCRYPTION_KEYS` separately from database backups; without it, encrypted fields and vault files can't be recovered.
