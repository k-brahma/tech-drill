"""Stripe Checkout / Customer Portal の作成。

- ユーザー 1 人に Stripe Customer を 1 つだけ作り、サブスクリプションもパック購入も同じ
  Customer で行う（webhook では Customer ID からユーザーを引く）
- プラン変更・解約・支払い方法の変更は Stripe Customer Portal に任せる
- どの操作も呼び出したユーザー自身の Customer にしか作用しない
"""

import stripe
from django.conf import settings
from django.db import transaction

from .catalog import get_pack, get_plan
from .models import StripeCheckoutSession, StripeCustomer, Subscription
from .services import has_monthly_entitlement


class BillingCheckoutError(Exception):
    """利用者側の条件で Checkout を開始できない（HTTP 400）。"""


class BillingConflictError(Exception):
    """すでに有効なサブスクリプションがある（HTTP 409）。"""


class BillingConfigurationError(Exception):
    """Stripe や商品の設定が不足している（HTTP 503）。"""


class BillingProviderError(Exception):
    """Stripe API の呼び出しに失敗した（HTTP 502）。"""


def _require_stripe():
    if not settings.STRIPE_SECRET_KEY:
        raise BillingConfigurationError('Stripe is not configured')
    stripe.api_key = settings.STRIPE_SECRET_KEY


def _require_purchasable_user(user):
    if not user.email_verified:
        raise BillingCheckoutError('Email verification is required before purchase')


def get_or_create_stripe_customer(user) -> str:
    """ユーザーの Stripe Customer ID を返す。無ければ 1 つだけ作る。

    行ロックと Stripe の idempotency key の両方で、同時に Checkout を開いても
    Customer が 2 つできないようにする。
    """
    _require_stripe()
    with transaction.atomic():
        row, _ = StripeCustomer.objects.select_for_update().get_or_create(user=user)
        if row.stripe_customer_id:
            return row.stripe_customer_id
        try:
            customer = stripe.Customer.create(
                email=user.email,
                name=user.full_name or None,
                metadata={'user_id': str(user.pk)},
                idempotency_key=f'tech-drill-customer-{user.pk}',
            )
        except stripe.StripeError as exc:
            raise BillingProviderError('Stripe customer creation failed') from exc
        row.stripe_customer_id = customer.id
        row.save(update_fields=['stripe_customer_id'])
        return row.stripe_customer_id


def _custom_text(message: str) -> dict:
    return {'custom_text': {'submit': {'message': message}}} if message else {}


def _start_checkout(user, *, local: StripeCheckoutSession, params: dict) -> StripeCheckoutSession:
    try:
        remote = stripe.checkout.Session.create(
            **params,
            customer=get_or_create_stripe_customer(user),
            success_url=settings.STRIPE_CHECKOUT_SUCCESS_URL,
            cancel_url=settings.STRIPE_CHECKOUT_CANCEL_URL,
            client_reference_id=str(user.pk),
            idempotency_key=f'tech-drill-checkout-{local.pk}',
        )
    except (stripe.StripeError, BillingProviderError) as exc:
        local.status = StripeCheckoutSession.STATUS_FAILED
        local.last_error = str(exc)
        local.save(update_fields=['status', 'last_error'])
        raise BillingProviderError('Stripe Checkout session creation failed') from exc

    local.stripe_session_id = remote.id
    local.save(update_fields=['stripe_session_id'])
    local.checkout_url = remote.url
    return local


def create_subscription_checkout(*, user, plan_code: str) -> StripeCheckoutSession:
    """月額プランの Checkout（``mode=subscription``）を作る。

    既に使えるサブスクリプションがある場合は二重契約を防ぐため作らない
    （プラン変更・解約は Customer Portal で行う）。
    """
    _require_purchasable_user(user)
    _require_stripe()
    plan = get_plan(plan_code)
    if plan is None:
        raise BillingCheckoutError('Plan not found')
    if not plan.available:
        raise BillingConfigurationError('Plan is not configured')
    subscription = Subscription.objects.filter(user=user).first()
    if has_monthly_entitlement(subscription) or (
        subscription is not None and subscription.status == Subscription.STATUS_UNPAID
    ):
        raise BillingConflictError('Subscription already exists')

    local = StripeCheckoutSession.objects.create(
        user=user,
        user_id_snapshot=str(user.pk),
        mode=StripeCheckoutSession.MODE_SUBSCRIPTION,
        plan_code=plan.code,
        amount_minor_snapshot=plan.amount_minor,
        currency_snapshot=plan.currency,
    )
    metadata = {
        'checkout_session_id': str(local.pk),
        'user_id': str(user.pk),
        'plan_code': plan.code,
    }
    return _start_checkout(
        user,
        local=local,
        params={
            'mode': 'subscription',
            'line_items': [{'price': plan.stripe_price_id, 'quantity': 1}],
            'metadata': metadata,
            'subscription_data': {'metadata': {'user_id': str(user.pk), 'plan_code': plan.code}},
            **_custom_text(settings.BILLING_SUBSCRIPTION_CHECKOUT_MESSAGE),
        },
    )


def create_pack_checkout(*, user, pack_code: str) -> StripeCheckoutSession:
    """クレジットパックの Checkout（``mode=payment``）を作る。

    サブスクリプションの有無は問わない（未加入でもパックだけ買える）。
    """
    _require_purchasable_user(user)
    _require_stripe()
    pack = get_pack(pack_code)
    if pack is None:
        raise BillingCheckoutError('Credit pack not found')
    if not pack.available:
        raise BillingConfigurationError('Credit pack is not configured')

    local = StripeCheckoutSession.objects.create(
        user=user,
        user_id_snapshot=str(user.pk),
        mode=StripeCheckoutSession.MODE_PAYMENT,
        credit_pack_code=pack.code,
        credit_amount_snapshot=pack.credits,
        amount_minor_snapshot=pack.amount_minor,
        currency_snapshot=pack.currency,
    )
    return _start_checkout(
        user,
        local=local,
        params={
            'mode': 'payment',
            'payment_method_types': ['card'],
            'line_items': [{'price': pack.stripe_price_id, 'quantity': 1}],
            'metadata': {
                'checkout_session_id': str(local.pk),
                'user_id': str(user.pk),
                'credit_pack_code': pack.code,
            },
            **_custom_text(settings.BILLING_PACK_CHECKOUT_MESSAGE),
        },
    )


def create_portal_session(*, user) -> str:
    """呼び出したユーザー自身の Customer で Customer Portal を開き、その URL を返す。"""
    _require_stripe()
    customer_id = (
        StripeCustomer.objects.filter(user=user)
        .exclude(stripe_customer_id__isnull=True)
        .values_list('stripe_customer_id', flat=True)
        .first()
    )
    if not customer_id:
        raise BillingCheckoutError('No billing account')
    params = {'customer': customer_id, 'return_url': settings.STRIPE_PORTAL_RETURN_URL}
    if settings.STRIPE_PORTAL_CONFIGURATION_ID:
        params['configuration'] = settings.STRIPE_PORTAL_CONFIGURATION_ID
    try:
        session = stripe.billing_portal.Session.create(**params)
    except stripe.StripeError as exc:
        raise BillingProviderError('Stripe Customer Portal session creation failed') from exc
    return session.url
