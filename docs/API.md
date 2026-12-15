# FINORA API (v1)

Interactive OpenAPI docs are available at **`/api/docs`** in development; they're disabled when `FINORA_ENVIRONMENT=production`.

**Conventions**

- Base path `/api/v1`. JSON only: unsafe requests with any other body type get `415`.
- Authentication uses the `finora_session` cookie (HttpOnly). Every `POST/PATCH/PUT/DELETE` on an authenticated route must send `X-CSRF-Token: <value of finora_csrf cookie>`, otherwise it gets `403 csrf_failed`.
- Errors: `{"error": {"code": "...", "message": "...", "details"?: [...]}}`.
- Money is integer minor units (`*_minor`) plus an ISO-4217 `currency`. Analytics, forecasts and insights report amounts in the user's base currency.
- Uploads (`/imports/preview`, `/imports/eml/preview`, `/receipts`, `/documents`) are `multipart/form-data` and also need the CSRF header.
- Anything labelled an *estimate* in a response (forecasts, simulations, FX conversions) carries its assumptions. Nothing in the API moves money, pays bills or cancels services.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | – | Liveness + DB check |
| GET | `/meta/currencies` | – | Supported currencies with minor-unit exponents |
| GET | `/meta/password-policy` | – | Minimum password length |
| POST | `/auth/register` | – | Create account, start session. Rate limited per IP |
| POST | `/auth/login` | – | `{email, password, totp_code?, recovery_code?}`. Returns `401 two_factor_required` when a second factor is needed. Rate limited per IP and per email |
| POST | `/auth/logout` | ✔ | Revoke current session, clear cookies |
| GET | `/auth/me` | ✔ | Current user + preferences |
| PATCH | `/account/profile` | ✔ | `{full_name}` |
| GET / PATCH | `/account/preferences` | ✔ | currency, locale, timezone, theme, motion mode, onboarding, AI consent, dashboard layout |
| POST | `/account/password` | ✔ | Change password; revokes all *other* sessions |
| GET | `/account/export` | ✔ | Full personal-data export (JSON attachment) |
| GET | `/account/audit-log` | ✔ | Your security activity (`limit`, `offset`) |
| DELETE | `/account` | ✔ | `{password, totp_code?, confirm: "DELETE MY ACCOUNT"}` |
| GET | `/security/sessions` | ✔ | Active sessions (`current` flag) |
| DELETE | `/security/sessions/{id}` | ✔ | Revoke one of *your* sessions (others' → 404) |
| POST | `/security/sessions/revoke-others` | ✔ | Sign out everywhere else |
| POST | `/security/2fa/setup` | ✔ | Returns secret + `otpauth://` URI |
| POST | `/security/2fa/confirm` | ✔ | `{code}` → enables 2FA, returns 10 recovery codes once |
| POST | `/security/2fa/disable` | ✔ | `{password, totp_code}` |
| POST | `/security/2fa/recovery-codes` | ✔ | `{password, totp_code}` → new codes (old ones invalidated) |

### Ledger

| Method | Path | Description |
|---|---|---|
| GET / POST | `/wallets` | List with computed balances / create |
| PATCH / DELETE | `/wallets/{id}` | Edit / archive |
| POST | `/wallets/{id}/reconcile` | `{statement_balance_minor, as_of, apply?}` compares with the computed balance; `apply` posts an adjustment |
| GET / POST, PATCH / DELETE | `/categories`, `/categories/{id}` | Category tree |
| GET / POST | `/transactions` | Filtered list (`date_from`, `date_to`, `wallet_id`, `category_id`, `kind`, `q`, `tag`, `min_minor`, `max_minor`, `source`, `limit`, `offset`) / create (`idempotency_key`, `allow_duplicate`) |
| POST | `/transactions/bulk`, `/transactions/check-duplicates` | Bulk create / duplicate check before saving |
| GET / PATCH / DELETE | `/transactions/{id}` | `PATCH` accepts `expected_version`; a stale version returns 409 `version_conflict` |
| GET | `/transactions/{id}/revisions` | Before/after history |
| POST | `/imports/preview`, `/imports/commit` | CSV / XLSX / text-PDF statement → preview → commit (idempotent) |
| POST | `/imports/alerts/preview`, `/imports/eml/preview` | Pasted SMS/alert text or a saved `.eml` bank alert → import preview |
| GET / POST | `/fx/rates` | Rate history / add a manual rate |
| POST | `/fx/refresh` | Fetch reference rates (only if `FINORA_FX_PROVIDER_URL` is set) |
| GET | `/fx/convert` | Convert with the rate that would be used |

### Dashboard, analytics and forecasting

| Method | Path | Description |
|---|---|---|
| GET | `/dashboard`, `/briefing` | Dashboard widgets (`has_data` false on an empty ledger) / daily briefing |
| GET | `/analytics/catalog`, `/analytics?charts=a,b&period=month|…|custom&start=…&end=…&wallet_id=…` | 31 chart definitions computed from the ledger |
| GET | `/forecast`, `/forecast/cash`, `/forecast/month-end` | Backtested monthly forecast with 80% interval / 60-day cash projection / month-end estimate |
| GET | `/health-score` | Score with weighted, explained components and trend |

### Digital twin and insights

| Method | Path | Description |
|---|---|---|
| GET | `/simulate/twin`, `/simulate/stress`, `/simulate/freedom` | Twin baseline / stress scenarios / financial-independence countdown |
| POST | `/simulate/what-if`, `/simulate/afford`, `/simulate/purchase` | What-if changes / affordability / purchase evaluator |
| GET | `/insights/money-map`, `/insights/time-machine`, `/insights/leaks`, `/insights/inflation`, `/insights/behaviour`, `/insights/timeline`, `/achievements` | Insight engines |

### Planning

| Method | Path | Description |
|---|---|---|
| GET / POST, PATCH / DELETE | `/budgets`, `/budgets/{id}` | Budgets with live status |
| GET | `/budgets/suggestions`, `/budgets/{id}/history` | Suggested limits from history / past periods |
| POST | `/budgets/fifty-thirty-twenty` | Create a 50/30/20 set from income |
| GET / POST, PATCH / DELETE | `/goals`, `/goals/{id}` | Goals with projections |
| GET / POST | `/goals/{id}/contributions` | Earmark or withdraw |
| GET | `/goals/allocation` | Suggested split of a monthly amount |
| GET / POST, PATCH / DELETE | `/subscriptions`, `/subscriptions/{id}` | Tracked subscriptions (status set by the user) |
| GET | `/subscriptions/detected` | Recurring charges found in the ledger |
| GET / POST, PATCH / DELETE | `/debts`, `/debts/{id}` | Debts |
| POST | `/debts/{id}/payments` | Record a payment (optionally also a ledger expense) |
| GET | `/debts/{id}/schedule` | Amortisation with optional prepayment; snowball vs avalanche |
| GET / POST, PATCH / DELETE | `/recurring`, `/recurring/{id}` | Recurring transactions |
| POST | `/recurring/run` | Post everything that is due now |
| GET | `/calendar?month=YYYY-MM` | Bills, income, EMIs and goal dates |
| GET / POST, PATCH / DELETE | `/wishlist`, `/wishlist/{id}` | Planned purchases |

### Capture and assistant

| Method | Path | Description |
|---|---|---|
| POST | `/voice/parse`, `/voice/commit` | Text (from browser speech recognition or typed) → drafts → save after review |
| GET | `/voice/status` | Which speech providers are available |
| GET / POST | `/receipts` | Upload a receipt (stored in the vault; text via PDF text layer or local Tesseract if installed) |
| POST | `/receipts/{id}/text`, `/receipts/{id}/confirm` | Supply or correct text and reparse / save the draft as a transaction |
| POST | `/copilot/ask` | Answer split into facts / estimates / suggestions |
| GET | `/copilot/status` | Whether an external model is configured and consented |
| GET / POST, PATCH / DELETE | `/memories`, `/memories/{id}` | Financial memory |

### Automation

| Method | Path | Description |
|---|---|---|
| GET / POST, PATCH / DELETE | `/rules`, `/rules/{id}` | Rules engine |
| POST | `/rules/test`, `/rules/{id}/apply` | Dry-run on past transactions / apply to the past |
| GET | `/rules/history` | Rule runs |
| GET | `/agents` | Agents and their last runs |
| POST | `/agents/run` | Run agents now |
| GET | `/proposals` | Pending proposals |
| POST | `/proposals/{id}` | `{approve: true | false}`; only changes data inside FINORA |
| GET | `/notifications` | Notifications |
| POST | `/notifications/read` | Mark read |
| DELETE | `/notifications/{id}` | Remove |

### Records and sharing

| Method | Path | Description |
|---|---|---|
| GET | `/reports/summary`, `/reports/export?format=pdf|xlsx|csv&month=YYYY-MM` (or `start`/`end`) | Period summary / downloadable report |
| GET / POST, PATCH / DELETE | `/documents`, `/documents/{id}` | Encrypted document vault |
| GET | `/documents/{id}/download` | Decrypted download |
| GET / POST | `/groups` | Shared-expense groups |
| GET | `/groups/{id}` | Balances and "who owes whom" |
| POST | `/groups/{id}/members`, `/groups/{id}/expenses`, `/groups/{id}/settlements`, `/groups/{id}/leave` | Group actions |
| DELETE | `/groups/{id}/expenses/{eid}` | Remove an expense |
| GET | `/integrations` | Which optional providers are configured (no secrets) |
| GET | `/demo` | Demo-mode information |

### Error codes

`validation_error`, `invalid_credentials`, `two_factor_required`, `invalid_two_factor`, `weak_password`, `email_taken`, `password_reused`, `not_authenticated`, `csrf_failed`, `forbidden`, `not_found`, `rate_limited` (with `Retry-After`), `unsupported_media_type`, `payload_too_large`, `internal_error`. Feature modules add specific codes such as `version_conflict`, `category_in_use`, `currency_locked`, `reason_required` and `insufficient_data`; each comes with a human-readable `message`.
