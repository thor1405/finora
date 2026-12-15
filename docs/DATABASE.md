# FINORA — Database Design (MongoDB)

FINORA stores everything in one MongoDB database (Atlas or self-hosted). It needs a **replica set**, even a single node, because ledger writes, imports and account deletion use multi-document transactions.

## Conventions (every collection)

- `_id` is a UUID4 **string** (not an ObjectId), so ids look the same in the API, logs and exports.
- Timestamps are timezone-aware UTC `datetime`s (the client is opened with `tz_aware=True`). Calendar dates such as a transaction date are ISO strings (`"2026-12-15"`), so they sort and range-query correctly with no timezone drift.
- **Money is an integer of minor units** (`*_minor`) plus an ISO-4217 `currency`. Floats are never used for money. Exchange rates are strings of decimal digits.
- Every user-owned document has `user_id`, and every query filters on it. The data-isolation tests check this for each module.
- Sensitive text is stored **encrypted** (Fernet/MultiFernet, keys from `FINORA_ENCRYPTION_KEYS`). Those fields are marked 🔒 below. `python -m app.cli rotate-keys` re-encrypts them with the newest key.
- Indexes are created by versioned migrations in `backend/app/db/migrations.py`. The applied versions are recorded in `_migrations`. The API runs any pending migrations at start-up, or you can run `python -m app.cli migrate`.

## Collections

### Identity and security

| Collection | Purpose | Key fields / indexes |
|---|---|---|
| `users` | Account, role, preferences | `email` (unique, lower-cased), `password_hash` (Argon2id), `full_name` 🔒, `totp_secret` 🔒, `totp_last_used_step`, `role`, `is_demo`, `preferences` (currency, locale, timezone, theme, motion, AI consent, dashboard layout, autopilot switches, planning assumptions) |
| `sessions` | Server-side sessions | `token_hash` (unique, HMAC-SHA256 of the cookie token), `user_id`, `expires_at`, `idle_expires_at`, `revoked_at`, device info |
| `recovery_codes` | 2FA recovery codes | keyed hash only, `used_at` |
| `audit_logs` | Append-only security and data events | `user_id` + `created_at`, `action`. On account deletion `user_id` is cleared and a pseudonymous hash is kept |

### Ledger

| Collection | Purpose | Key fields / indexes |
|---|---|---|
| `wallets` | Bank, cash, card, UPI, loan… accounts | `currency`, `opening_balance_minor`, `opening_date`, `credit_limit_minor`, `include_in_net_worth`, `last_reconciled`. **The balance is never stored**: it is opening balance + Σ postings |
| `categories` | System and user categories (tree) | `kind` (expense/income), `parent_id`, `group` (needs/wants/savings), `keywords`, `tax_deductible` |
| `transactions` | One document per transaction, with embedded `postings` | see below |
| `transaction_revisions` | Before/after snapshot for every create, update and delete | `transaction_id`, `action` |
| `exchange_rates` | `1 base = rate quote` on `date` | `source` (manual / ECB via Frankfurter); a user's own rate (`user_id`) beats the global one |

**Transaction document:**

```js
{
  _id, user_id, kind: "expense" | "income" | "transfer" | "refund" | "adjustment",
  date: "2026-12-15", time: "18:40" | null,
  amount_minor: 25050, currency: "INR", wallet_id, to_wallet_id,
  postings: [ { wallet_id, amount_minor /* signed, wallet currency */, currency,
                base_amount_minor, base_currency, fx_rate /* string, null if no rate */, fx_estimated } ],
  category_id, description, merchant, merchant_key, payment_method, tags: [],
  notes /* 🔒 */, refund_of, mood, motivation, impulse, items: [], attachments: [],
  fingerprint,              // duplicate detection
  idempotency_key,          // unique per user when set (imports, offline sync)
  source: "manual" | "voice" | "receipt" | "import" | "recurring" | "demo" …,
  import_batch_id, version /* optimistic concurrency */, created_at, updated_at
}
```

If no exchange rate is available, `base_amount_minor` is null. That transaction is then counted as "unconverted" and left out of totals; it is never guessed. Because the postings are embedded, a transfer is a single atomic write and can never be half-applied. Transfers are left out of income and expense totals because of their `kind`, not by guesswork.

Indexes: `(user_id, date desc, created_at desc)`, `(user_id, postings.wallet_id)`, `(user_id, category_id, date)`, `(user_id, fingerprint)`, `(user_id, merchant_key)`, and a partial unique index on `(user_id, idempotency_key)`.

### Planning

| Collection | Purpose |
|---|---|
| `budgets` | Category, envelope, zero-based and 50/30/20 budgets; monthly or weekly; rollover. Status is computed live from the ledger |
| `goals`, `goal_contributions` | Savings goals. Contributions and withdrawals are *earmarks*: they record intent and do not move money between wallets |
| `subscriptions` | Tracked subscriptions. `status` is only ever set by the user ("cancelled" means the user said so) |
| `debts`, `debt_payments` | Loans and EMIs (principal, annual rate, minimum payment); a payment can optionally create a ledger expense |
| `recurring` | Recurring transactions (rent, salary, SIPs) with `auto_post` and `next_date` |
| `wishlist` | Planned purchases used by the affordability and purchase evaluator |

### Intelligence and automation

| Collection | Purpose |
|---|---|
| `health_snapshots` | Monthly health-score snapshots, used for the trend |
| `memories` | Things the user asked FINORA to remember. `text` 🔒 |
| `copilot_history` | Recent copilot questions and answers |
| `rules`, `rule_runs` | Rules (AND/OR condition tree, max depth 3) and a record of each match |
| `proposals` | Agent proposals waiting for the user to approve or dismiss |
| `agent_runs` | One record per agent run: status, duration, counts, error |
| `notifications` | In-app notifications; partial unique `(user_id, dedupe_key)` |
| `achievements` | Earned badges |
| `_locks` | Short-lived lease that keeps the scheduler to one instance |

### Records and collaboration

| Collection | Purpose |
|---|---|
| `receipts` | Receipt drafts: extracted `text` 🔒, `parsed` draft, status, link to the stored file |
| `documents` + GridFS bucket `vault` | Document vault. Each file is encrypted with its own data key, and that key is stored wrapped (`wrapped_key` 🔒). `sha256` is indexed for duplicate detection |
| `groups`, `group_expenses`, `settlements` | Shared expenses. Splits use exact integer allocation. A settlement records a payment that happened outside FINORA |

## Data rights

- **Export:** `GET /account/export` streams every user-owned collection. Each module registers an exporter in `services/export_registry.py`, so a new collection can't be left out by accident.
- **Delete:** account deletion removes the user's documents from every collection, plus their vault files, inside one flow. Audit entries are pseudonymised, not deleted.
- **Backup:** `python -m app.cli backup <file>` writes MongoDB Extended JSON, and `restore` reads it back. Encrypted fields stay encrypted, so keep `FINORA_ENCRYPTION_KEYS` separate from backups.
- **Retention:** `python -m app.cli purge` (and the scheduler, once a day) removes expired sessions and audit entries older than `FINORA_AUDIT_LOG_RETENTION_DAYS`.
