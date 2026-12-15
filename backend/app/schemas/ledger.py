"""Ledger request schemas. All amounts are positive integer minor units."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.ledger import PAYMENT_METHODS, TXN_KINDS, WALLET_KINDS

Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
PositiveMinor = Annotated[int, Field(gt=0, le=10**15)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WalletIn(Strict):
    name: str = Field(min_length=1, max_length=60)
    kind: Literal[WALLET_KINDS]  # type: ignore[valid-type]
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance_minor: int = Field(default=0, ge=-(10**15), le=10**15)
    opening_date: Day | None = None
    institution: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    credit_limit_minor: int | None = Field(default=None, ge=0)
    include_in_net_worth: bool = True


class WalletPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    opening_balance_minor: int | None = Field(default=None, ge=-(10**15), le=10**15)
    opening_date: Day | None = None
    institution: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    credit_limit_minor: int | None = Field(default=None, ge=0)
    include_in_net_worth: bool | None = None


class ReconcileIn(Strict):
    statement_balance_minor: int
    as_of: Day
    apply: bool = False


class CategoryIn(Strict):
    name: str = Field(min_length=1, max_length=50)
    kind: Literal["expense", "income"]
    group: Literal["needs", "wants", "savings", "income"] = "wants"
    icon: str = Field(default="tag", max_length=30)
    parent_id: str | None = None
    keywords: list[str] = Field(default_factory=list, max_length=50)
    tax_deductible: bool = False


class CategoryPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    group: Literal["needs", "wants", "savings", "income"] | None = None
    icon: str | None = Field(default=None, max_length=30)
    keywords: list[str] | None = Field(default=None, max_length=50)
    tax_deductible: bool | None = None


class ItemIn(Strict):
    name: str = Field(max_length=120)
    quantity: float = Field(default=1, gt=0, le=100000)
    unit: str | None = Field(default=None, max_length=12)
    amount_minor: int = Field(ge=0)


class TransactionIn(Strict):
    kind: Literal[TXN_KINDS]  # type: ignore[valid-type]
    amount_minor: PositiveMinor
    wallet_id: str
    date: Day
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    to_wallet_id: str | None = None
    to_amount_minor: int | None = Field(default=None, gt=0)
    category_id: str | None = None
    description: str | None = Field(default=None, max_length=300)
    merchant: str | None = Field(default=None, max_length=120)
    payment_method: Literal[PAYMENT_METHODS] | None = None  # type: ignore[valid-type]
    tags: list[str] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)
    refund_of: str | None = None
    direction: Literal["increase", "decrease"] | None = None
    mood: str | None = Field(default=None, max_length=30)
    motivation: str | None = Field(default=None, max_length=30)
    impulse: bool = False
    items: list[ItemIn] = Field(default_factory=list, max_length=200)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=120)
    allow_duplicate: bool = False


class TransactionPatch(Strict):
    kind: Literal[TXN_KINDS] | None = None  # type: ignore[valid-type]
    amount_minor: int | None = Field(default=None, gt=0, le=10**15)
    wallet_id: str | None = None
    date: Day | None = None
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    to_wallet_id: str | None = None
    to_amount_minor: int | None = Field(default=None, gt=0)
    category_id: str | None = None
    description: str | None = Field(default=None, max_length=300)
    merchant: str | None = Field(default=None, max_length=120)
    payment_method: Literal[PAYMENT_METHODS] | None = None  # type: ignore[valid-type]
    tags: list[str] | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)
    refund_of: str | None = None
    direction: Literal["increase", "decrease"] | None = None
    mood: str | None = Field(default=None, max_length=30)
    motivation: str | None = Field(default=None, max_length=30)
    impulse: bool | None = None
    items: list[ItemIn] | None = None
    expected_version: int | None = None


class BulkIn(Strict):
    transactions: list[TransactionIn] = Field(min_length=1, max_length=500)


class ImportRow(Strict):
    row: int
    date: Day
    description: str = Field(default="", max_length=300)
    kind: Literal["expense", "income"]
    amount_minor: PositiveMinor
    category_id: str | None = None
    idempotency_key: str = Field(min_length=8, max_length=200)
    merchant: str | None = None


class ImportCommitIn(Strict):
    wallet_id: str
    rows: list[ImportRow] = Field(min_length=1, max_length=5000)


class RateIn(Strict):
    base: str = Field(min_length=3, max_length=3)
    quote: str = Field(min_length=3, max_length=3)
    rate: str = Field(max_length=30)
    date: Day
