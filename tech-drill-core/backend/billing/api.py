"""課金 API（/api/billing/、JWT 認証必須）。

Checkout / Customer Portal は常に ``request.auth`` 自身の Stripe Customer に対して作る。
クライアントから Customer ID や Subscription ID は受け取らない。
"""

from datetime import timedelta

from django.conf import settings
from ninja import Router, Status

from accounts.auth import AuthBearer

from .catalog import available_packs, available_plans, get_plan
from .checkout import (
    BillingCheckoutError,
    BillingConfigurationError,
    BillingConflictError,
    BillingProviderError,
    create_pack_checkout,
    create_portal_session,
    create_subscription_checkout,
)
from .models import CreditLedgerEntry, StripeCustomer, Subscription
from .schemas import (
    BalanceSchema,
    BillingErrorSchema,
    BillingStatusSchema,
    PackCheckoutIn,
    RedirectSchema,
    SubscriptionCheckoutIn,
)
from .services import get_balance_summary, has_monthly_entitlement
from .usage import build_usage_summary, purchase_history

router = Router(auth=AuthBearer(), tags=['billing'])

ERROR_RESPONSES = {
    400: BillingErrorSchema,
    409: BillingErrorSchema,
    502: BillingErrorSchema,
    503: BillingErrorSchema,
}


def _error_status(exc: Exception):
    if isinstance(exc, BillingConflictError):
        return Status(409, {'detail': str(exc)})
    if isinstance(exc, BillingConfigurationError):
        return Status(503, {'detail': str(exc)})
    if isinstance(exc, BillingProviderError):
        return Status(502, {'detail': str(exc)})
    return Status(400, {'detail': str(exc)})


def _serialize_subscription(subscription: Subscription | None):
    if subscription is None or not subscription.status:
        return None
    plan = get_plan(subscription.plan_code)
    grace_until = None
    if subscription.status == Subscription.STATUS_PAST_DUE and subscription.past_due_since:
        grace_until = subscription.past_due_since + timedelta(
            days=settings.BILLING_PAST_DUE_GRACE_DAYS
        )
    return {
        'plan_code': subscription.plan_code,
        'plan_name': plan.name if plan else subscription.plan_code,
        'status': subscription.status,
        'is_active': has_monthly_entitlement(subscription),
        'current_period_end': subscription.current_period_end,
        'cancel_at_period_end': subscription.cancel_at_period_end,
        'past_due_since': subscription.past_due_since,
        'grace_until': grace_until,
    }


def _serialize_entry(entry: CreditLedgerEntry) -> dict:
    return {
        'id': entry.id,
        'kind': entry.kind,
        'amount': entry.amount,
        'monthly_delta': entry.monthly_delta,
        'purchased_delta': entry.purchased_delta,
        'balance_after': entry.balance_after,
        'feature': (entry.source_snapshot or {}).get('feature', ''),
        'created_at': entry.created_at,
    }


@router.get('/balance/', response=BalanceSchema)
def credit_balance(request):
    """ナビや AI 画面向けの軽量な残高。"""
    return get_balance_summary(request.auth)


@router.get('/status/', response=BillingStatusSchema)
def billing_status(request):
    """課金画面の表示に必要な情報（プラン・残高・利用履歴・販売中の商品）をまとめて返す。"""
    user = request.auth
    balance = get_balance_summary(user)
    subscription = Subscription.objects.filter(user=user).first()
    return {
        'stripe_enabled': bool(settings.STRIPE_SECRET_KEY),
        'has_billing_account': StripeCustomer.objects.filter(
            user=user, stripe_customer_id__isnull=False
        ).exists(),
        'subscription': _serialize_subscription(subscription),
        'balance': balance,
        'plans': [plan.__dict__ for plan in available_plans()],
        'credit_packs': [pack.__dict__ for pack in available_packs()],
        'policy': {
            'monthly_rollover': settings.BILLING_MONTHLY_CREDITS_ROLLOVER,
            'past_due_grace_days': settings.BILLING_PAST_DUE_GRACE_DAYS,
            'input_credits_per_1k': settings.BILLING_AI_INPUT_CREDITS_PER_1K,
            'output_credits_per_1k': settings.BILLING_AI_OUTPUT_CREDITS_PER_1K,
            'initial_credits': settings.BILLING_INITIAL_CREDITS,
        },
        'usage_summary': build_usage_summary(user),
        'ledger_entries': [
            _serialize_entry(entry) for entry in CreditLedgerEntry.objects.filter(user=user)[:50]
        ],
        'purchase_history': purchase_history(user),
    }


@router.post('/checkout/subscription/', response={200: RedirectSchema, **ERROR_RESPONSES})
def subscription_checkout(request, payload: SubscriptionCheckoutIn):
    """月額プランの Stripe Checkout を作り、その URL を返す。"""
    try:
        session = create_subscription_checkout(user=request.auth, plan_code=payload.plan_code)
    except (
        BillingCheckoutError,
        BillingConflictError,
        BillingConfigurationError,
        BillingProviderError,
    ) as exc:
        return _error_status(exc)
    return {'url': session.checkout_url}


@router.post('/checkout/pack/', response={200: RedirectSchema, **ERROR_RESPONSES})
def pack_checkout(request, payload: PackCheckoutIn):
    """クレジットパックの Stripe Checkout を作り、その URL を返す。"""
    try:
        session = create_pack_checkout(user=request.auth, pack_code=payload.pack_code)
    except (BillingCheckoutError, BillingConfigurationError, BillingProviderError) as exc:
        return _error_status(exc)
    return {'url': session.checkout_url}


@router.post('/portal/', response={200: RedirectSchema, **ERROR_RESPONSES})
def customer_portal(request):
    """呼び出したユーザー自身の Stripe Customer Portal を開く URL を返す。"""
    try:
        url = create_portal_session(user=request.auth)
    except (BillingCheckoutError, BillingConfigurationError, BillingProviderError) as exc:
        return _error_status(exc)
    return {'url': url}
