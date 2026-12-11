from datetime import datetime

from ninja import Schema


class PlanSchema(Schema):
    code: str
    name: str
    currency: str
    amount_minor: int
    monthly_credits: int


class CreditPackSchema(Schema):
    code: str
    name: str
    currency: str
    amount_minor: int
    credits: int


class SubscriptionSchema(Schema):
    plan_code: str
    plan_name: str
    status: str
    is_active: bool
    current_period_end: datetime | None
    cancel_at_period_end: bool
    past_due_since: datetime | None
    grace_until: datetime | None


class BalanceSchema(Schema):
    monthly: int
    purchased: int
    total: int
    spendable: int
    monthly_active: bool
    monthly_period_end: datetime | None


class LedgerEntrySchema(Schema):
    id: int
    kind: str
    amount: int
    monthly_delta: int
    purchased_delta: int
    balance_after: int
    feature: str
    created_at: datetime


class UsageDailySchema(Schema):
    date: str
    credits: int
    calls: int


class UsageGroupSchema(Schema):
    key: str
    credits: int
    calls: int
    input_tokens: int
    output_tokens: int


class UsageSummarySchema(Schema):
    days: int
    total_credits: int
    total_calls: int
    avg_credits_per_call: int
    daily: list[UsageDailySchema]
    by_feature: list[UsageGroupSchema]


class PurchaseSchema(Schema):
    provider_transaction_id: str
    transaction_type: str
    description: str
    amount_minor: int
    currency: str
    status: str
    purchased_at: datetime


class CreditPolicySchema(Schema):
    monthly_rollover: bool
    past_due_grace_days: int
    input_credits_per_1k: int
    output_credits_per_1k: int
    initial_credits: int


class BillingStatusSchema(Schema):
    stripe_enabled: bool
    has_billing_account: bool
    subscription: SubscriptionSchema | None
    balance: BalanceSchema
    plans: list[PlanSchema]
    credit_packs: list[CreditPackSchema]
    policy: CreditPolicySchema
    usage_summary: UsageSummarySchema
    ledger_entries: list[LedgerEntrySchema]
    purchase_history: list[PurchaseSchema]


class SubscriptionCheckoutIn(Schema):
    plan_code: str


class PackCheckoutIn(Schema):
    pack_code: str


class RedirectSchema(Schema):
    url: str


class BillingErrorSchema(Schema):
    detail: str
