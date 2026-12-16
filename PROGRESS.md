# FINORA — Development Progress

_Last updated: 2026-12-15 (Debts fixes, port 5087) · Status: **all 10 phases have a working, tested core.** The data layer moved from SQL to **MongoDB**. Simplifications are listed below; nothing here claims more than what is built and tested._

## Verification status

| Suite | Command | Result (local, Windows 11, MongoDB 8 single-node replica set) |
|---|---|---|
| Backend tests (unit, API, security, data isolation, every module) | `pytest` | **88 passed** |
| Backend lint | `ruff check .` | clean |
| Frontend types + lint | `npm run typecheck && npm run lint` | clean |
| Frontend production build | `npm run build` | succeeds; 31 routes prerender as static shells |
| End-to-end (real API + browser) | `npx playwright test` | **14 passed**: auth, 2FA, preferences, command palette, wallet → transaction → balance/history/analytics, voice draft review, budget creation, mobile drawer, and axe WCAG 2 A/AA scans of public pages (light and dark) and 12 signed-in pages |
| Visual check | manual screenshots with the demo account | dashboard (light/dark), analytics, money map, digital twin, budgets, insights and calendar reviewed. Chart label overlaps were found and fixed |

**Not verified:**

- **Connection to your MongoDB Atlas cluster.** The password is still the `<db_password>` placeholder in `backend/.env`, and the API refuses to start until you replace it. All tests ran against a local replica set.
- **Docker images, `docker-compose.yml` and the GitHub Actions workflow.** Docker isn't installed on the dev machine.
- **Optional providers:** Tesseract OCR, the Anthropic SDK or another LLM endpoint, live Frankfurter FX fetches, and `RedisRateLimiter`. These are not installed or not called in tests; tests cover the "not configured" paths.

## ✅ Completed, by phase

| Phase | What works |
|---|---|
| 1 | Auth (Argon2id, sessions, CSRF, TOTP 2FA, recovery codes), field encryption with key rotation, rate limiting, RBAC, audit log, export, account deletion, design system, landing, onboarding, settings, security centre. **Ported from SQLAlchemy/Alembic to MongoDB**, with versioned index migrations |
| 2 | Wallets with computed balances, transactions (expense/income/transfer/refund/adjustment) with embedded postings, categories, tags, revisions with before/after history, optimistic concurrency, reconciliation, duplicate detection, idempotent CSV/XLSX/PDF import with preview, multi-currency with stored FX rates, demo account (fictional, labelled) |
| 3 | Live dashboard (real data only, empty state on an empty ledger) with customisable widget order and visibility; analytics engine with 31 charts, a table view on every chart and period/wallet filters |
| 4 | Voice: browser speech recognition (en-IN/hi-IN) or typed text → local parser (English plus common Hindi/Hinglish, shorthand amounts, relative dates, several items per sentence) → drafts to review. Receipts: encrypted storage → PDF text layer / Tesseract if installed / typed text → draft → confirm |
| 5 | Budgets (category, envelope, zero-based, 50/30/20, rollover, suggestions, history), goals with earmarks and allocation, subscriptions (detection, usage, user-set status, charged-after-cancel warning), debts (amortisation, prepayment planner, snowball vs avalanche, payments), recurring transactions, financial calendar |
| 6 | Copilot (facts / estimates / suggestions), backtested forecasting with an 80% interval, 60-day cash projection, month-end estimate, explained health score with trend |
| 7 | Digital twin, what-if builder, stress tests, freedom countdown, time machine, money map (Sankey), leak detector, personal inflation, behaviour patterns, affordability and purchase evaluator, wishlist, timeline, achievements |
| 8 | Nine deterministic agents that produce proposals; nothing changes until the user approves, and nothing outside FINORA ever changes. Autopilot switches, rules engine (AND/OR, dry-run on past data, apply to past), financial memory (encrypted), notifications, in-process scheduler with a MongoDB lease |
| 9 | Reports (PDF / Excel / CSV, tax-deductible category totals), encrypted document vault (per-file keys, magic-byte type check, search, expiry list), shared expenses (equal/exact/shares/percent splits, balances, settle-up), import from `.eml` bank alerts and pasted SMS alerts, integrations status page |
| 10 | Service worker (app shell only; never caches `/api/`), offline transaction queue in IndexedDB with idempotent sync, backup/restore CLI, Docker Compose with optional local MongoDB replica set, CI with a MongoDB replica set |

## ⚠️ Simplifications compared with the original spec

1. **The copilot routes questions by keywords** to 11 deterministic tools (spending, income, balances, budgets, subscriptions, forecast, health, debts, goals, savings, affordability). It isn't an LLM tool-calling agent. An optional model, used only with admin configuration *and* user consent, rephrases the answer; it never computes figures.
2. **Agents are deterministic rule-based checks**, not LLM agents. They run in the API process, not as separate workers.
3. **No server-side speech-to-text.** Voice uses the browser's Web Speech API, which is available in Chrome and Edge but not Firefox, or typed text. Kannada and Arabic speech aren't parsed; Hindi coverage is common words only.
4. **Image OCR needs Tesseract plus `pytesseract`, which aren't installed.** Without them, image receipts are stored and the user types or pastes the text. PDF receipts with a text layer work. Line-item extraction is heuristic.
5. **Forecasting uses three numpy models** (mean, linear trend, Holt smoothing) chosen by backtest. There is no seasonal or ARIMA model, and it needs four complete months of history.
6. **No mailbox or bank connection.** E-mail integration means uploading saved `.eml` alert files or pasting SMS text; account aggregators aren't integrated. FINORA never asks for banking, e-mail or UPI credentials, PINs, CVVs or OTPs.
7. **No outbound e-mail or web push.** Notifications are in-app only. As a result there is no password reset or e-mail verification yet.
8. **Shared expenses:** members are linked by e-mail only if they already have a FINORA account. There are no invitations, and settle-up only records a payment made elsewhere.
9. **Subscriptions can't be cancelled from FINORA.** "Cancelled" is a status the user sets, and FINORA flags any charge that arrives afterwards.
10. **Offline:** only creating transactions is queued. Everything else needs a connection, and offline pages show the cached shell, not cached data.
11. **Dashboard customisation** uses a reorder list with up/down buttons and hide toggles, not free-form grid drag-and-drop.
12. **Goal contributions are earmarks.** They don't move money between wallets.
13. **Tax summary** lists totals for categories marked tax-deductible. It isn't tax advice and doesn't apply any tax rules.

## Fixed since the first full build

- **Debts & EMIs page crashed when no debts existed yet**, so the first debt couldn't be added. The API sends no payoff strategy for an empty list, and the page now handles that. Verified in a browser: add debt → record payment → prepayment planner → snowball vs avalanche.
- **Interest was charged on every payment.** A second payment in the same month was charged a full month's interest again. Now a month's interest is charged once, and a part payment leaves the rest of that month's interest for the next payment. Covered by a regression test.
- The "payment too low" warning on interest-free loans with no monthly payment now says that no payment is set.
- **Onboarding failed with "Some fields are invalid" on Linux servers.** Python's `zoneinfo` needs a time-zone database. `python:3.12-slim` (the Docker image) has none, and `tzdata` was only installed locally by accident through a leftover Postgres driver, so every time zone was rejected. `tzdata` is now a declared dependency, and a test checks it stays one. Validation errors now name the failing field.
- **The web app is served on port 5087** (Docker, `npm start`, and the README section for the Raspberry Pi 5).

## Known issues

1. **CSP allows `'unsafe-inline'` scripts.** Next.js injects inline bootstrap scripts, and a nonce-based CSP would force every page to render dynamically.
2. **The UI is English only.** Hindi, Kannada and Arabic are available as number and date formatting locales.
3. **Motion logs "lab(...) is not an animatable color" warnings** in the browser console for some hover colours. These are cosmetic.
4. **Starlette prints a deprecation warning** about its test client. Tests are unaffected.
5. **The local MongoDB image needs ARMv8.2-A**: it runs on a Raspberry Pi 5 but not a Pi 4 (use Atlas there).
6. **The scheduler runs inside the API process.** With several API instances a MongoDB lease keeps the work to one instance, but there is no separate worker.

## Next steps

1. Put your Atlas password into `backend/.env` (URL-encode special characters), start the API and check `/api/v1/health`.
2. Run `docker compose --profile local-db up -d --build` on a machine with Docker, and let CI run once on GitHub.
3. Optional: install Tesseract and `pytesseract` for image receipts, and configure an LLM provider (the Anthropic API is paid) if you want rephrased copilot answers.
4. Possible upgrades: an outbound e-mail provider (password reset, reminders), web push, server-side speech-to-text, seasonal forecasting, and a nonce-based CSP.
