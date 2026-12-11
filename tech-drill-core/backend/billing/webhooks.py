"""Stripe webhook の検証と反映。

i-tarot の checkout webhook（commit 5418a49）の方針をすべてのイベントに適用する。

- 署名検証（``STRIPE_WEBHOOK_SECRET``）。未設定なら 503、署名不正なら 400
- event id で冪等化。処理済み・無視済みのイベントは再処理しない
- イベント行を ``select_for_update`` でロックし、業務処理と同じトランザクションで
  「処理済み」にする。同じイベントが同時に届いても 2 本目は 1 本目の commit を待ってから
  「処理済み」を見て終わる
- 業務処理で更新する行（Checkout 控え・サブスクリプション・残高）も ``select_for_update``。
  nullable な FK を JOIN すると PostgreSQL の FOR UPDATE が失敗するため select_related しない
- 業務処理が失敗したらロールバックし、イベントを failed として別に記録して 500 を返す
  （Stripe が再送する）

到着順に依存しないようにしている点:

- Customer は Checkout 作成前に作って対応表に入れるので、``invoice.paid`` が
  ``checkout.session.completed`` より先に届いてもユーザーを引ける
- サブスクリプションの状態は ``event.created`` が古いイベントで上書きしない
- 月次付与は請求書 id 単位で 1 回だけ。付与済み期間より古い期間の請求書では付与しない
"""

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import stripe
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .catalog import get_plan, plan_for_price
from .models import (
    PurchaseTransaction,
    StripeCheckoutSession,
    StripeCustomer,
    StripeWebhookEvent,
    Subscription,
)
from .services import expire_monthly_credits, grant_credit_pack_once, grant_monthly_allowance

logger = logging.getLogger(__name__)

#: 月次付与の対象にする請求書の発行理由（新規契約と定期更新）
ALLOWANCE_BILLING_REASONS = {'subscription_create', 'subscription_cycle'}


class StripeWebhookConfigurationError(Exception):
    """webhook 検証に必要な設定が無い（HTTP 503）。"""


class StripeWebhookSignatureError(Exception):
    """署名検証に失敗した（HTTP 400）。"""


class StripeWebhookProcessingError(Exception):
    """検証済みイベントの反映に失敗した（HTTP 500。Stripe が再送する）。"""


@dataclass(frozen=True)
class StripeWebhookProcessResult:
    action: str


def _ts(value) -> datetime | None:
    return datetime.fromtimestamp(int(value), tz=UTC) if value else None


def _obj_id(value) -> str:
    """展開済みオブジェクトでも ID 文字列でも ID を返す。"""
    if isinstance(value, dict):
        return value.get('id') or ''
    return value or ''


def _get(data, *path, default=None):
    for key in path:
        if isinstance(data, dict):
            data = data.get(key)
        elif isinstance(data, list) and isinstance(key, int) and len(data) > key:
            data = data[key]
        else:
            return default
    return default if data is None else data


def _resolve_user(customer_id: str, metadata_user_id: str = ''):
    """Stripe Customer ID（無ければ metadata の user_id）からユーザーを引く。"""
    User = get_user_model()
    if customer_id:
        user_id = (
            StripeCustomer.objects.filter(stripe_customer_id=customer_id)
            .values_list('user_id', flat=True)
            .first()
        )
        if user_id:
            return User.objects.get(pk=user_id)
    if not metadata_user_id:
        return None
    user = User.objects.filter(pk=metadata_user_id).first()
    if user is not None and customer_id:
        _link_customer(user, customer_id)
    return user


def _link_customer(user, customer_id: str) -> None:
    """ユーザーと Customer の対応を記録する。別の Customer が登録済みなら上書きしない。"""
    if not customer_id:
        return
    row, _ = StripeCustomer.objects.select_for_update().get_or_create(user=user)
    if not row.stripe_customer_id:
        row.stripe_customer_id = customer_id
        row.save(update_fields=['stripe_customer_id'])
    elif row.stripe_customer_id != customer_id:
        logger.warning(
            'User %s already has Stripe customer %s; ignoring %s',
            user.pk,
            row.stripe_customer_id,
            customer_id,
        )


def _lock_subscription(user) -> Subscription:
    Subscription.objects.get_or_create(user=user)
    return Subscription.objects.select_for_update().get(user=user)


def _adopt_subscription(row: Subscription, subscription_id: str) -> bool:
    """行をこのサブスクリプションの状態の反映先にしてよいかを判定し、必要なら切り替える。

    行が空か、前のサブスクリプションが終了済みなら新しい ID へ切り替える。
    前のサブスクリプションがまだ生きているなら、別 ID のイベントでは上書きしない。
    """
    if row.stripe_subscription_id == subscription_id:
        return True
    if row.stripe_subscription_id and row.status not in Subscription.TERMINAL_STATUSES:
        logger.warning(
            'User %s has live subscription %s; ignoring event for %s',
            row.user_id,
            row.stripe_subscription_id,
            subscription_id,
        )
        return False
    row.stripe_subscription_id = subscription_id
    row.plan_code = ''
    row.status = ''
    row.current_period_start = None
    row.current_period_end = None
    row.cancel_at_period_end = False
    row.canceled_at = None
    row.ended_at = None
    row.past_due_since = None
    row.last_event_created = None
    return True


def _is_stale(row: Subscription, event_created: int | None) -> bool:
    return bool(
        row.last_event_created is not None
        and event_created is not None
        and event_created < row.last_event_created
    )


def _set_status(row: Subscription, status: str, event_created: int | None) -> None:
    row.status = status
    if status == Subscription.STATUS_PAST_DUE:
        row.past_due_since = row.past_due_since or timezone.now()
    elif status in {Subscription.STATUS_ACTIVE, Subscription.STATUS_TRIALING}:
        row.past_due_since = None
    if event_created is not None:
        row.last_event_created = max(row.last_event_created or 0, event_created)


# ---------------------------------------------------------------------------
# checkout.session.completed / checkout.session.async_payment_succeeded
# ---------------------------------------------------------------------------


def _handle_checkout_completed(event: dict) -> str:
    obj = _get(event, 'data', 'object', default={})
    session_id = obj.get('id', '')
    local = (
        StripeCheckoutSession.objects.select_for_update()
        .filter(stripe_session_id=session_id)
        .first()
    )
    if local is None:
        local_pk = _get(obj, 'metadata', 'checkout_session_id', default='')
        if str(local_pk).isdigit():
            local = StripeCheckoutSession.objects.select_for_update().filter(pk=local_pk).first()
    if local is None:
        raise StripeWebhookProcessingError(f'Checkout session not found: {session_id}')
    if local.user_id is None:
        raise StripeWebhookProcessingError('Checkout session user is missing')
    user = get_user_model().objects.get(pk=local.user_id)
    customer_id = _obj_id(obj.get('customer'))
    _link_customer(user, customer_id)

    if obj.get('mode') == 'subscription':
        action = _link_checkout_subscription(user, local, obj, event.get('created'))
    else:
        if obj.get('payment_status') != 'paid':
            # 後払い系の決済手段は async_payment_succeeded で改めて届く
            return 'unpaid'
        PurchaseTransaction.objects.get_or_create(
            provider_transaction_id=_obj_id(obj.get('payment_intent')) or session_id,
            defaults={
                'user': user,
                'user_id_snapshot': local.user_id_snapshot,
                'transaction_type': PurchaseTransaction.TYPE_CREDIT_PACK,
                'description': local.credit_pack_code,
                'amount_minor': obj.get('amount_total') or local.amount_minor_snapshot,
                'currency': obj.get('currency') or local.currency_snapshot,
            },
        )
        local.user = user
        grant_credit_pack_once(local)
        action = 'processed'

    if local.stripe_session_id is None:
        local.stripe_session_id = session_id
    local.status = StripeCheckoutSession.STATUS_COMPLETED
    local.completed_at = local.completed_at or timezone.now()
    local.save(update_fields=['stripe_session_id', 'status', 'completed_at'])
    return action


def _link_checkout_subscription(user, local, obj: dict, event_created) -> str:
    subscription_id = _obj_id(obj.get('subscription'))
    if not subscription_id:
        raise StripeWebhookProcessingError('Subscription checkout without subscription id')
    row = _lock_subscription(user)
    if not _adopt_subscription(row, subscription_id):
        return 'ignored_other_subscription'
    row.plan_code = row.plan_code or local.plan_code
    if not row.status:
        # 状態は customer.subscription.* / invoice.* が正。まだ何も届いていないときだけ仮に置く
        paid = obj.get('payment_status') in {'paid', 'no_payment_required'}
        row.status = Subscription.STATUS_ACTIVE if paid else Subscription.STATUS_INCOMPLETE
    row.save()
    return 'processed'


# ---------------------------------------------------------------------------
# invoice.paid / invoice.payment_failed
# ---------------------------------------------------------------------------


def _invoice_subscription_id(invoice: dict) -> str:
    return _obj_id(invoice.get('subscription')) or _obj_id(
        _get(invoice, 'parent', 'subscription_details', 'subscription')
    )


def _invoice_metadata_user_id(invoice: dict) -> str:
    return str(
        _get(invoice, 'parent', 'subscription_details', 'metadata', 'user_id')
        or _get(invoice, 'subscription_details', 'metadata', 'user_id')
        or ''
    )


def _line_price_id(line: dict) -> str:
    return _obj_id(line.get('price')) or _obj_id(_get(line, 'pricing', 'price_details', 'price'))


def _invoice_subscription_line(invoice: dict) -> dict:
    lines = _get(invoice, 'lines', 'data', default=[]) or []
    for line in lines:
        if plan_for_price(_line_price_id(line)) is not None:
            return line
    return lines[0] if lines else {}


def _invoice_user(invoice: dict):
    user = _resolve_user(_obj_id(invoice.get('customer')), _invoice_metadata_user_id(invoice))
    if user is None:
        raise StripeWebhookProcessingError(
            f'User not found for invoice {invoice.get("id")} '
            f'(customer {_obj_id(invoice.get("customer"))})'
        )
    return user


def _handle_invoice_paid(event: dict) -> str:
    invoice = _get(event, 'data', 'object', default={})
    subscription_id = _invoice_subscription_id(invoice)
    if not subscription_id:
        return 'ignored_non_subscription'
    user = _invoice_user(invoice)
    line = _invoice_subscription_line(invoice)
    period_start = _ts(_get(line, 'period', 'start'))
    period_end = _ts(_get(line, 'period', 'end'))

    row = _lock_subscription(user)
    plan = plan_for_price(_line_price_id(line))
    if _adopt_subscription(row, subscription_id):
        if plan is not None:
            row.plan_code = plan.code
        if not _is_stale(row, event.get('created')) and row.status not in (
            Subscription.TERMINAL_STATUSES
        ):
            _set_status(row, Subscription.STATUS_ACTIVE, event.get('created'))
        if period_end and (row.current_period_end is None or period_end > row.current_period_end):
            row.current_period_start = period_start
            row.current_period_end = period_end
        row.save()
    if plan is None and row.stripe_subscription_id == subscription_id and row.plan_code:
        plan = get_plan(row.plan_code)

    PurchaseTransaction.objects.get_or_create(
        provider_transaction_id=invoice.get('id', ''),
        defaults={
            'user': user,
            'user_id_snapshot': str(user.pk),
            'transaction_type': PurchaseTransaction.TYPE_SUBSCRIPTION_INVOICE,
            'description': plan.code if plan else '',
            'amount_minor': invoice.get('amount_paid') or 0,
            'currency': invoice.get('currency') or settings.BILLING_CURRENCY,
        },
    )

    if invoice.get('billing_reason') not in ALLOWANCE_BILLING_REASONS:
        return 'processed_no_allowance'
    if plan is None:
        raise StripeWebhookProcessingError(
            f'Unknown plan price on invoice {invoice.get("id")}: {_line_price_id(line)}'
        )
    result = grant_monthly_allowance(
        user,
        invoice_id=invoice['id'],
        credits=plan.monthly_credits,
        period_start=period_start,
        period_end=period_end,
        plan_code=plan.code,
    )
    return 'processed' if result == 'granted' else f'allowance_{result}'


def _handle_invoice_payment_failed(event: dict) -> str:
    invoice = _get(event, 'data', 'object', default={})
    subscription_id = _invoice_subscription_id(invoice)
    if not subscription_id:
        return 'ignored_non_subscription'
    user = _invoice_user(invoice)
    row = _lock_subscription(user)
    if not _adopt_subscription(row, subscription_id):
        return 'ignored_other_subscription'
    if _is_stale(row, event.get('created')):
        return 'stale'
    if row.status in Subscription.TERMINAL_STATUSES:
        return 'ignored_terminal'
    _set_status(row, Subscription.STATUS_PAST_DUE, event.get('created'))
    row.save()
    return 'processed'


# ---------------------------------------------------------------------------
# customer.subscription.created / updated / deleted
# ---------------------------------------------------------------------------


def _handle_subscription_changed(event: dict) -> str:
    sub = _get(event, 'data', 'object', default={})
    subscription_id = sub.get('id', '')
    user = _resolve_user(_obj_id(sub.get('customer')), str(_get(sub, 'metadata', 'user_id') or ''))
    if user is None:
        if event.get('type') == 'customer.subscription.deleted':
            return 'ignored_unknown_customer'
        raise StripeWebhookProcessingError(f'User not found for subscription {subscription_id}')

    row = _lock_subscription(user)
    if not _adopt_subscription(row, subscription_id):
        return 'ignored_other_subscription'
    if _is_stale(row, event.get('created')):
        return 'stale'

    item = _get(sub, 'items', 'data', 0, default={}) or {}
    plan = plan_for_price(_obj_id(item.get('price')))
    if plan is not None:
        row.plan_code = plan.code
    period_start = sub.get('current_period_start') or item.get('current_period_start')
    period_end = sub.get('current_period_end') or item.get('current_period_end')
    if period_end:
        row.current_period_start = _ts(period_start)
        row.current_period_end = _ts(period_end)
    row.cancel_at_period_end = bool(sub.get('cancel_at_period_end'))
    row.canceled_at = _ts(sub.get('canceled_at'))
    row.ended_at = _ts(sub.get('ended_at'))
    status = sub.get('status') or row.status
    if event.get('type') == 'customer.subscription.deleted':
        status = Subscription.STATUS_CANCELED
    _set_status(row, status, event.get('created'))
    row.save()

    if row.status in Subscription.TERMINAL_STATUSES:
        expire_monthly_credits(
            user,
            source_type='stripe_subscription',
            source_id=subscription_id,
            reason='subscription_ended',
        )
    return 'processed'


HANDLERS = {
    'checkout.session.completed': _handle_checkout_completed,
    'checkout.session.async_payment_succeeded': _handle_checkout_completed,
    'invoice.paid': _handle_invoice_paid,
    'invoice.payment_failed': _handle_invoice_payment_failed,
    'customer.subscription.created': _handle_subscription_changed,
    'customer.subscription.updated': _handle_subscription_changed,
    'customer.subscription.deleted': _handle_subscription_changed,
}


def _record_failure(event_id: str, event_type: str, object_id: str, error: str) -> None:
    row, _ = StripeWebhookEvent.objects.get_or_create(
        stripe_event_id=event_id,
        defaults={'event_type': event_type, 'object_id': object_id},
    )
    StripeWebhookEvent.objects.filter(pk=row.pk).update(
        status=StripeWebhookEvent.STATUS_FAILED,
        last_error=error[:2000],
        retry_count=F('retry_count') + 1,
    )


def process_stripe_webhook(*, payload: bytes, signature: str) -> StripeWebhookProcessResult:
    """署名を検証し、イベントを 1 回だけ反映する。"""
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise StripeWebhookConfigurationError('Stripe webhook secret is not configured')
    try:
        stripe.Webhook.construct_event(payload, signature, settings.STRIPE_WEBHOOK_SECRET)
        event = json.loads(payload)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise StripeWebhookSignatureError('Invalid Stripe webhook signature') from exc

    event_id = event.get('id', '')
    event_type = event.get('type', '')
    object_id = str(_get(event, 'data', 'object', 'id', default=''))
    if not event_id:
        raise StripeWebhookSignatureError('Stripe webhook event id is missing')

    try:
        with transaction.atomic():
            webhook, _ = StripeWebhookEvent.objects.select_for_update().get_or_create(
                stripe_event_id=event_id,
                defaults={'event_type': event_type, 'object_id': object_id},
            )
            if webhook.status in StripeWebhookEvent.DONE_STATUSES:
                return StripeWebhookProcessResult('already_handled')

            handler = HANDLERS.get(event_type)
            action = handler(event) if handler else 'ignored'
            webhook.status = (
                StripeWebhookEvent.STATUS_IGNORED
                if action.startswith('ignored')
                else StripeWebhookEvent.STATUS_PROCESSED
            )
            webhook.action = action
            webhook.last_error = ''
            webhook.processed_at = timezone.now()
            webhook.save(update_fields=['status', 'action', 'last_error', 'processed_at'])
            return StripeWebhookProcessResult(action)
    except Exception as exc:
        logger.exception('Stripe webhook %s (%s) failed', event_id, event_type)
        _record_failure(event_id, event_type, object_id, str(exc))
        if isinstance(exc, StripeWebhookProcessingError):
            raise
        raise StripeWebhookProcessingError('Stripe webhook processing failed') from exc
