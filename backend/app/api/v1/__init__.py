"""Version 1 API routers, in registration order."""

from app.api.v1 import account, assistant, auth, insights, ledger, meta, planning, records, security

ROUTERS = [m.router for m in (meta, auth, account, security, ledger, insights, planning, assistant, records)]
