"""Stripe webhook（署名・冪等性・到着順・同時到着・各イベントの反映）を検証する。"""

import threading
import time
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from billing import webhooks
from billing.models import (
    CreditBalance,
    CreditLedgerEntry,
    PurchaseTransaction,
    StripeCheckoutSession,
    StripeCustomer,
    StripeWebhookEvent,
    Subscription,
)
from billing.services import get_balance_summary, grant_admin_credits

from .helpers import (
    PACK_CREDITS,
    PLAN_MONTHLY_CREDITS,
    PLAN_PRICE_ID,
    make_event,
    post_webhook,
    stripe_signature,
)

pytestmark = pytest.mark.django_db

PERIOD_START = int(datetime(2026, 9, 1, tzinfo=UTC).timestamp())
PERIOD_END = int(datetime(2026, 10, 1, tzinfo=UTC).timestamp())
NEXT_PERIOD_END = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp())


def _pack_checkout(user, session_id='cs_pack_1'):
    return StripeCheckoutSession.objects.create(
        user=user,
        user_id_snapshot=str(user.pk),
        mode=StripeCheckoutSession.MODE_PAYMENT,
        credit_pack_code='small',
        credit_amount_snapshot=PACK_CREDITS,
        amount_minor_snapshot=500,
        currency_snapshot='jpy',
        stripe_session_id=session_id,
    )


def _subscription_checkout(user, session_id='cs_sub_1'):
    return StripeCheckoutSession.objects.create(
        user=user,
        user_id_snapshot=str(user.pk),
        mode=StripeCheckoutSession.MODE_SUBSCRIPTION,
        plan_code='standard',
        amount_minor_snapshot=1000,
        currency_snapshot='jpy',
        stripe_session_id=session_id,
    )


def _pack_completed_object(session_id='cs_pack_1', payment_status='paid'):
    return {
        'id': session_id,
        'object': 'checkout.session',
        'mode': 'payment',
        'customer': 'cus_test_1',
        'payment_status': payment_status,
        'payment_intent': 'pi_test_1',
        'amount_total': 500,
        'currency': 'jpy',
    }


def _subscription_completed_object(session_id='cs_sub_1', subscription_id='sub_test_1'):
    return {
        'id': session_id,
        'object': 'checkout.session',
        'mode': 'subscription',
        'customer': 'cus_test_1',
        'subscription': subscription_id,
        'payment_status': 'paid',
    }


def _invoice(
    invoice_id='in_1',
    subscription_id='sub_test_1',
    period=(PERIOD_START, PERIOD_END),
    billing_reason='subscription_create',
    price_id=PLAN_PRICE_ID,
):
    """新しい API バージョンの形（parent.subscription_details / pricing.price_details）。"""
    return {
        'id': invoice_id,
        'object': 'invoice',
        'customer': 'cus_test_1',
        'billing_reason': billing_reason,
        'amount_paid': 1000,
        'currency': 'jpy',
        'parent': {
            'type': 'subscription_details',
            'subscription_details': {'subscription': subscription_id, 'metadata': {}},
        },
        'lines': {
            'data': [
                {
                    'period': {'start': period[0], 'end': period[1]},
                    'pricing': {'price_details': {'price': price_id}},
                }
            ]
        },
    }


def _subscription_object(
    subscription_id='sub_test_1',
    status='active',
    cancel_at_period_end=False,
    period_end=PERIOD_END,
):
    return {
        'id': subscription_id,
        'object': 'subscription',
        'customer': 'cus_test_1',
        'status': status,
        'cancel_at_period_end': cancel_at_period_end,
        'canceled_at': None,
        'ended_at': None,
        'metadata': {},
        'items': {
            'data': [
                {
                    'price': {'id': PLAN_PRICE_ID},
                    'current_period_start': PERIOD_START,
                    'current_period_end': period_end,
                }
            ]
        },
    }


@pytest.fixture
def customer(user):
    return StripeCustomer.objects.create(user=user, stripe_customer_id='cus_test_1')


def _balance(user):
    return CreditBalance.objects.get(user=user)


class TestSignatureAndTransport:
    def test_signed_webhook_passes_without_csrf_cookie_or_origin(self, billing_settings):
        """Stripe と同じく CSRF cookie も Origin も無い POST が CSRF 強制下でも受理される。"""
        response = post_webhook(make_event('evt_ping', 'customer.created', {'id': 'cus_x'}))

        assert response.status_code == 200
        assert response.json() == {'received': True, 'action': 'ignored'}

    def test_webhook_is_not_subject_to_origin_guard(self, billing_settings):
        """認証 API 用の origin_guard（クロスサイト拒否）は webhook に掛からない。"""
        response = post_webhook(
            make_event('evt_ping2', 'customer.created', {'id': 'cus_x'}),
            HTTP_ORIGIN='https://evil.example',
            HTTP_SEC_FETCH_SITE='cross-site',
        )

        assert response.status_code == 200

    def test_trailing_slash_url_is_also_accepted(self, billing_settings):
        """末尾スラッシュ付きの URL でもリダイレクトせずに受ける。"""
        payload = make_event('evt_slash', 'customer.created', {'id': 'cus_x'})
        response = Client(enforce_csrf_checks=True).post(
            '/api/billing/stripe/webhook/',
            data=payload,
            content_type='application/json',
            HTTP_STRIPE_SIGNATURE=stripe_signature(payload),
        )

        assert response.status_code == 200

    def test_invalid_signature_is_rejected(self, billing_settings):
        """署名が合わなければ 400 で、イベントを記録しない。"""
        payload = make_event('evt_bad', 'invoice.paid', _invoice())

        response = post_webhook(payload, signature=stripe_signature(payload, 'whsec_wrong'))

        assert response.status_code == 400
        assert not StripeWebhookEvent.objects.exists()

    def test_missing_signature_is_rejected(self, billing_settings):
        """署名ヘッダが無ければ 400。"""
        response = post_webhook(make_event('evt_nosig', 'invoice.paid', _invoice()), signature='')

        assert response.status_code == 400

    def test_missing_webhook_secret_returns_503(self, billing_settings):
        """webhook secret 未設定なら 503（設定漏れを成功扱いにしない）。"""
        billing_settings.STRIPE_WEBHOOK_SECRET = ''

        response = post_webhook(make_event('evt_cfg', 'invoice.paid', _invoice()))

        assert response.status_code == 503

    def test_get_is_not_allowed(self, billing_settings):
        """GET は 405。"""
        assert Client().get('/api/billing/stripe/webhook').status_code == 405


class TestPackPurchase:
    def test_completed_pack_checkout_grants_purchased_credits(self, user, customer):
        """パックの checkout.session.completed で購入分クレジットを付与する。"""
        checkout = _pack_checkout(user)

        response = post_webhook(
            make_event('evt_pack', 'checkout.session.completed', _pack_completed_object())
        )

        assert response.json()['action'] == 'processed'
        assert _balance(user).purchased_balance == PACK_CREDITS
        checkout.refresh_from_db()
        assert checkout.status == StripeCheckoutSession.STATUS_COMPLETED
        assert PurchaseTransaction.objects.get().provider_transaction_id == 'pi_test_1'

    def test_duplicate_event_is_handled_once(self, user, customer):
        """同じイベントの再送は already_handled で、二重に付与しない。"""
        _pack_checkout(user)
        payload = make_event('evt_dup', 'checkout.session.completed', _pack_completed_object())

        post_webhook(payload)
        second = post_webhook(payload)

        assert second.json()['action'] == 'already_handled'
        assert _balance(user).purchased_balance == PACK_CREDITS

    def test_different_event_for_same_checkout_does_not_double_grant(self, user, customer):
        """completed と async_payment_succeeded が両方届いても付与は Checkout 単位で 1 回。"""
        _pack_checkout(user)
        post_webhook(make_event('evt_a', 'checkout.session.completed', _pack_completed_object()))
        post_webhook(
            make_event(
                'evt_b', 'checkout.session.async_payment_succeeded', _pack_completed_object()
            )
        )

        assert _balance(user).purchased_balance == PACK_CREDITS

    def test_unpaid_pack_checkout_grants_nothing(self, user, customer):
        """後払いで未入金の completed では付与しない。"""
        _pack_checkout(user)

        post_webhook(
            make_event(
                'evt_unpaid',
                'checkout.session.completed',
                _pack_completed_object(payment_status='unpaid'),
            )
        )

        assert not CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_PURCHASE).exists()

    def test_unknown_checkout_fails_and_can_be_retried(self, user, customer):
        """控えが見つからなければ 500（Stripe が再送）。後から揃えば再処理で付与される。"""
        payload = make_event('evt_retry', 'checkout.session.completed', _pack_completed_object())

        first = post_webhook(payload)
        assert first.status_code == 500
        event = StripeWebhookEvent.objects.get(stripe_event_id='evt_retry')
        assert event.status == StripeWebhookEvent.STATUS_FAILED
        assert event.retry_count == 1

        _pack_checkout(user)
        second = post_webhook(payload)

        assert second.status_code == 200
        assert _balance(user).purchased_balance == PACK_CREDITS
        event.refresh_from_db()
        assert event.status == StripeWebhookEvent.STATUS_PROCESSED

    def test_checkout_lock_does_not_join_nullable_user(self, user, customer):
        """Checkout 控えのロックで nullable な user を JOIN しない（i-tarot 5418a49 の回帰）。"""
        _pack_checkout(user)
        with CaptureQueriesContext(connection) as captured:
            post_webhook(
                make_event('evt_q', 'checkout.session.completed', _pack_completed_object())
            )

        locking = [
            query['sql']
            for query in captured.captured_queries
            if 'billing_stripecheckoutsession' in query['sql'].lower()
            and 'for update' in query['sql'].lower()
        ]
        assert locking
        assert all('accounts_customuser' not in sql.lower() for sql in locking)


class TestSubscriptionLifecycle:
    def test_checkout_completed_links_subscription(self, user, customer):
        """サブスクリプションの completed で Customer と Subscription を結び付ける。"""
        _subscription_checkout(user)

        post_webhook(
            make_event('evt_sub', 'checkout.session.completed', _subscription_completed_object())
        )

        subscription = Subscription.objects.get(user=user)
        assert subscription.stripe_subscription_id == 'sub_test_1'
        assert subscription.plan_code == 'standard'
        assert subscription.status == Subscription.STATUS_ACTIVE

    def test_invoice_paid_grants_monthly_allowance_once_per_invoice(self, user, customer):
        """invoice.paid で月次付与。同じ請求書の別イベントでも 1 回だけ。"""
        post_webhook(make_event('evt_inv_1', 'invoice.paid', _invoice()))
        post_webhook(make_event('evt_inv_1_again', 'invoice.paid', _invoice()))

        balance = _balance(user)
        assert balance.monthly_balance == PLAN_MONTHLY_CREDITS
        assert (
            CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_MONTHLY_ALLOWANCE).count()
            == 1
        )
        subscription = Subscription.objects.get(user=user)
        assert subscription.status == Subscription.STATUS_ACTIVE
        assert subscription.current_period_end == datetime(2026, 10, 1, tzinfo=UTC)

    def test_invoice_paid_before_checkout_completed(self, user, customer):
        """invoice.paid が checkout.session.completed より先に届いても付与と紐付けが正しく揃う。"""
        _subscription_checkout(user)

        post_webhook(make_event('evt_inv_first', 'invoice.paid', _invoice()))
        post_webhook(
            make_event(
                'evt_checkout_later',
                'checkout.session.completed',
                _subscription_completed_object(),
            )
        )

        subscription = Subscription.objects.get(user=user)
        assert subscription.stripe_subscription_id == 'sub_test_1'
        assert subscription.status == Subscription.STATUS_ACTIVE
        assert subscription.current_period_end == datetime(2026, 10, 1, tzinfo=UTC)
        assert _balance(user).monthly_balance == PLAN_MONTHLY_CREDITS

    def test_invoice_paid_resolves_user_from_metadata_when_customer_unknown(self, user):
        """Customer 対応表に無くても subscription metadata の user_id で解決し、対応を記録する。"""
        invoice = _invoice()
        invoice['parent']['subscription_details']['metadata'] = {'user_id': str(user.pk)}

        response = post_webhook(make_event('evt_meta', 'invoice.paid', invoice))

        assert response.status_code == 200
        assert StripeCustomer.objects.get(user=user).stripe_customer_id == 'cus_test_1'

    def test_invoice_paid_for_unknown_customer_fails(self, billing_settings):
        """ユーザーを特定できない請求は 500 にして Stripe の再送と監視に任せる。"""
        response = post_webhook(make_event('evt_orphan', 'invoice.paid', _invoice()))

        assert response.status_code == 500

    def test_renewal_resets_monthly_credits(self, user, customer):
        """更新の invoice.paid で前期間の残りを失効させ、今期分を付与し直す。"""
        post_webhook(make_event('evt_p1', 'invoice.paid', _invoice()))
        grant_admin_credits(user, amount=10, reference='seed')

        post_webhook(
            make_event(
                'evt_p2',
                'invoice.paid',
                _invoice(
                    invoice_id='in_2',
                    period=(PERIOD_END, NEXT_PERIOD_END),
                    billing_reason='subscription_cycle',
                ),
            )
        )

        balance = _balance(user)
        assert balance.monthly_balance == PLAN_MONTHLY_CREDITS
        assert balance.purchased_balance == 10
        assert CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_EXPIRY).count() == 1

    def test_non_cycle_invoice_does_not_grant(self, user, customer):
        """プラン変更の按分請求など、作成・更新以外の請求書では付与しない。"""
        response = post_webhook(
            make_event('evt_upd', 'invoice.paid', _invoice(billing_reason='subscription_update'))
        )

        assert response.json()['action'] == 'processed_no_allowance'
        assert not CreditLedgerEntry.objects.filter(
            kind=CreditLedgerEntry.KIND_MONTHLY_ALLOWANCE
        ).exists()

    def test_invoice_with_unknown_price_fails(self, user, customer):
        """設定に無い Price の請求は付与量が決められないため 500（env の設定漏れを表に出す）。"""
        response = post_webhook(
            make_event('evt_price', 'invoice.paid', _invoice(price_id='price_unknown'))
        )

        assert response.status_code == 500

    def test_one_off_invoice_is_ignored(self, user, customer):
        """サブスクリプションに紐付かない請求書は無視する。"""
        invoice = _invoice()
        invoice['parent'] = None

        response = post_webhook(make_event('evt_oneoff', 'invoice.paid', invoice))

        assert response.json()['action'] == 'ignored_non_subscription'

    def test_subscription_updated_reflects_status_plan_period_and_cancel_flag(self, user, customer):
        """customer.subscription.updated で状態・プラン・期間末・期間末解約を反映する。"""
        post_webhook(
            make_event(
                'evt_upd1',
                'customer.subscription.updated',
                _subscription_object(cancel_at_period_end=True),
            )
        )

        subscription = Subscription.objects.get(user=user)
        assert subscription.status == Subscription.STATUS_ACTIVE
        assert subscription.plan_code == 'standard'
        assert subscription.cancel_at_period_end is True
        assert subscription.current_period_end == datetime(2026, 10, 1, tzinfo=UTC)

    def test_older_subscription_event_does_not_overwrite_newer_state(self, user, customer):
        """event.created が古い updated は新しい状態を上書きしない。"""
        now = int(time.time())
        post_webhook(
            make_event(
                'evt_new',
                'customer.subscription.updated',
                _subscription_object(cancel_at_period_end=True),
                created=now,
            )
        )

        response = post_webhook(
            make_event(
                'evt_old',
                'customer.subscription.updated',
                _subscription_object(cancel_at_period_end=False),
                created=now - 60,
            )
        )

        assert response.json()['action'] == 'stale'
        assert Subscription.objects.get(user=user).cancel_at_period_end is True

    def test_subscription_deleted_cancels_and_expires_monthly_credits(self, user, customer):
        """customer.subscription.deleted で解約済みにし、残りの月次付与分を失効させる。"""
        post_webhook(make_event('evt_paid', 'invoice.paid', _invoice()))
        grant_admin_credits(user, amount=10, reference='seed')

        post_webhook(
            make_event(
                'evt_del',
                'customer.subscription.deleted',
                _subscription_object(status='canceled'),
            )
        )

        assert Subscription.objects.get(user=user).status == Subscription.STATUS_CANCELED
        balance = _balance(user)
        assert (balance.monthly_balance, balance.purchased_balance) == (0, 10)

    def test_deleted_for_unknown_customer_is_ignored(self, billing_settings):
        """削除済みユーザーなど、対応の無い Customer の deleted は無視して 200 を返す。"""
        response = post_webhook(
            make_event('evt_del_unknown', 'customer.subscription.deleted', _subscription_object())
        )

        assert response.status_code == 200
        assert response.json()['action'] == 'ignored_unknown_customer'

    def test_new_subscription_replaces_canceled_one(self, user, customer):
        """解約済みの後に新しく契約したサブスクリプションへ切り替える。"""
        Subscription.objects.create(
            user=user, stripe_subscription_id='sub_old', status='canceled', last_event_created=1
        )

        post_webhook(
            make_event(
                'evt_new_sub',
                'customer.subscription.created',
                _subscription_object(subscription_id='sub_new'),
            )
        )

        subscription = Subscription.objects.get(user=user)
        assert subscription.stripe_subscription_id == 'sub_new'
        assert subscription.status == Subscription.STATUS_ACTIVE

    def test_event_for_other_subscription_does_not_touch_live_one(self, user, customer):
        """生きているサブスクリプションがある間、別 ID のイベントでは上書きしない。"""
        Subscription.objects.create(user=user, stripe_subscription_id='sub_live', status='active')

        response = post_webhook(
            make_event(
                'evt_other',
                'customer.subscription.updated',
                _subscription_object(subscription_id='sub_other', status='past_due'),
            )
        )

        assert response.json()['action'] == 'ignored_other_subscription'
        assert Subscription.objects.get(user=user).status == Subscription.STATUS_ACTIVE


class TestPaymentFailure:
    def test_payment_failed_marks_past_due_and_keeps_access_in_grace(self, user, customer):
        """invoice.payment_failed で past_due にし、猶予期間中は月次付与分を使える。"""
        post_webhook(make_event('evt_paid', 'invoice.paid', _invoice()))

        post_webhook(make_event('evt_failed', 'invoice.payment_failed', _invoice('in_2')))

        subscription = Subscription.objects.get(user=user)
        assert subscription.status == Subscription.STATUS_PAST_DUE
        assert subscription.past_due_since is not None
        assert get_balance_summary(user)['spendable'] == PLAN_MONTHLY_CREDITS

    def test_stale_payment_failed_does_not_override_later_payment(self, user, customer):
        """支払い成功の後に古い payment_failed が届いても past_due に戻さない。"""
        now = int(time.time())
        post_webhook(make_event('evt_ok', 'invoice.paid', _invoice(), created=now))

        response = post_webhook(
            make_event('evt_late_fail', 'invoice.payment_failed', _invoice(), created=now - 30)
        )

        assert response.json()['action'] == 'stale'
        assert Subscription.objects.get(user=user).status == Subscription.STATUS_ACTIVE

    def test_paid_after_failure_restores_active(self, user, customer):
        """再請求が成功したら active に戻し、past_due の起点を消す。"""
        now = int(time.time())
        post_webhook(make_event('evt_f', 'invoice.payment_failed', _invoice(), created=now - 10))
        post_webhook(make_event('evt_p', 'invoice.paid', _invoice(), created=now))

        subscription = Subscription.objects.get(user=user)
        assert subscription.status == Subscription.STATUS_ACTIVE
        assert subscription.past_due_since is None


@pytest.mark.django_db(transaction=True)
class TestConcurrentDelivery:
    def test_same_event_delivered_concurrently_is_applied_once(self, user, customer):
        """同じイベントが同時に 2 本届いても、行ロックで直列化され付与は 1 回だけ。"""
        _pack_checkout(user)
        payload = make_event('evt_race', 'checkout.session.completed', _pack_completed_object())
        barrier = threading.Barrier(2)
        results = []

        # 1 本目がロックを持ったまま少し止まるようにして、2 本目を確実に待たせる
        original = webhooks._handle_checkout_completed

        def slow_handler(event):
            time.sleep(0.5)
            return original(event)

        def deliver():
            try:
                barrier.wait()
                results.append(post_webhook(payload).json()['action'])
            finally:
                connection.close()

        with patch.dict(webhooks.HANDLERS, {'checkout.session.completed': slow_handler}):
            threads = [threading.Thread(target=deliver) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        assert sorted(results) == ['already_handled', 'processed']
        assert CreditBalance.objects.get(user=user).purchased_balance == PACK_CREDITS
        assert CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_PURCHASE).count() == 1
