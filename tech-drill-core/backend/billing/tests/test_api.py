"""課金 API（Checkout / Customer Portal / 状態取得）を Stripe をモックして検証する。"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
import stripe
from django.test import Client

from billing.models import (
    CreditLedgerEntry,
    StripeCheckoutSession,
    StripeCustomer,
    Subscription,
)
from billing.services import grant_admin_credits

from .helpers import PACK_CREDITS, PACK_PRICE_ID, PLAN_PRICE_ID

pytestmark = pytest.mark.django_db


def _mock_stripe(customer_id='cus_test_1', session_url='https://checkout.stripe.test/c/cs_1'):
    customer = patch('stripe.Customer.create', return_value=SimpleNamespace(id=customer_id))
    session = patch(
        'stripe.checkout.Session.create',
        return_value=SimpleNamespace(id='cs_test_1', url=session_url),
    )
    return customer, session


class TestSubscriptionCheckout:
    def test_creates_subscription_checkout_for_own_customer(self, user, auth_client):
        """mode=subscription の Checkout を、本人用に作った Customer で作成する。"""
        customer_patch, session_patch = _mock_stripe()
        with customer_patch as create_customer, session_patch as create_session:
            response = auth_client.post(
                '/api/billing/checkout/subscription/',
                {'plan_code': 'standard'},
                content_type='application/json',
            )

        assert response.status_code == 200
        assert response.json() == {'url': 'https://checkout.stripe.test/c/cs_1'}
        create_customer.assert_called_once()
        assert create_customer.call_args.kwargs['metadata'] == {'user_id': str(user.pk)}
        kwargs = create_session.call_args.kwargs
        assert kwargs['mode'] == 'subscription'
        assert kwargs['customer'] == 'cus_test_1'
        assert kwargs['line_items'] == [{'price': PLAN_PRICE_ID, 'quantity': 1}]
        assert kwargs['subscription_data']['metadata']['user_id'] == str(user.pk)
        assert kwargs['custom_text']['submit']['message']
        local = StripeCheckoutSession.objects.get()
        assert local.stripe_session_id == 'cs_test_1'
        assert local.plan_code == 'standard'
        assert StripeCustomer.objects.get(user=user).stripe_customer_id == 'cus_test_1'

    def test_reuses_existing_customer(self, user, auth_client):
        """ユーザー 1 人に Customer は 1 つ。2 回目の Checkout では作らない。"""
        StripeCustomer.objects.create(user=user, stripe_customer_id='cus_existing')
        customer_patch, session_patch = _mock_stripe()
        with customer_patch as create_customer, session_patch as create_session:
            auth_client.post(
                '/api/billing/checkout/subscription/',
                {'plan_code': 'standard'},
                content_type='application/json',
            )

        create_customer.assert_not_called()
        assert create_session.call_args.kwargs['customer'] == 'cus_existing'

    def test_rejects_when_already_subscribed(self, user, auth_client):
        """使えるサブスクリプションがあれば 409（変更は Portal で行う）。"""
        Subscription.objects.create(user=user, stripe_subscription_id='sub_1', status='active')
        customer_patch, session_patch = _mock_stripe()
        with customer_patch, session_patch as create_session:
            response = auth_client.post(
                '/api/billing/checkout/subscription/',
                {'plan_code': 'standard'},
                content_type='application/json',
            )

        assert response.status_code == 409
        create_session.assert_not_called()

    def test_requires_verified_email(self, user, auth_client):
        """メール未認証のユーザーは購入できない。"""
        user.email_verified = False
        user.save()

        response = auth_client.post(
            '/api/billing/checkout/subscription/',
            {'plan_code': 'standard'},
            content_type='application/json',
        )

        assert response.status_code == 400

    def test_unconfigured_stripe_returns_503(self, auth_client, billing_settings):
        """Stripe の秘密鍵が未設定なら 503。"""
        billing_settings.STRIPE_SECRET_KEY = ''

        response = auth_client.post(
            '/api/billing/checkout/subscription/',
            {'plan_code': 'standard'},
            content_type='application/json',
        )

        assert response.status_code == 503

    def test_stripe_failure_returns_502_and_marks_local_session_failed(self, auth_client):
        """Stripe API が失敗したら 502 を返し、控えを failed にする。"""
        with (
            patch('stripe.Customer.create', return_value=SimpleNamespace(id='cus_1')),
            patch('stripe.checkout.Session.create', side_effect=stripe.APIError('boom')),
        ):
            response = auth_client.post(
                '/api/billing/checkout/subscription/',
                {'plan_code': 'standard'},
                content_type='application/json',
            )

        assert response.status_code == 502
        assert StripeCheckoutSession.objects.get().status == StripeCheckoutSession.STATUS_FAILED

    def test_requires_authentication(self, billing_settings):
        """未認証は 401。"""
        response = Client().post(
            '/api/billing/checkout/subscription/',
            {'plan_code': 'standard'},
            content_type='application/json',
        )

        assert response.status_code == 401


class TestPackCheckout:
    def test_creates_payment_checkout_without_subscription(self, user, auth_client):
        """サブスクリプション未加入でもパックの Checkout（mode=payment）を作れる。"""
        customer_patch, session_patch = _mock_stripe()
        with customer_patch, session_patch as create_session:
            response = auth_client.post(
                '/api/billing/checkout/pack/',
                {'pack_code': 'small'},
                content_type='application/json',
            )

        assert response.status_code == 200
        kwargs = create_session.call_args.kwargs
        assert kwargs['mode'] == 'payment'
        assert kwargs['line_items'] == [{'price': PACK_PRICE_ID, 'quantity': 1}]
        assert 'custom_text' not in kwargs
        local = StripeCheckoutSession.objects.get()
        assert local.credit_amount_snapshot == PACK_CREDITS

    def test_unknown_pack_returns_400(self, auth_client):
        """存在しないパックは 400。"""
        response = auth_client.post(
            '/api/billing/checkout/pack/', {'pack_code': 'nope'}, content_type='application/json'
        )

        assert response.status_code == 400

    def test_unconfigured_pack_returns_503(self, auth_client):
        """Price ID・金額が未設定のパックは購入させない（503）。"""
        response = auth_client.post(
            '/api/billing/checkout/pack/', {'pack_code': 'large'}, content_type='application/json'
        )

        assert response.status_code == 503


class TestCustomerPortal:
    def test_opens_portal_for_callers_own_customer(self, user, other_user, auth_client):
        """Portal は呼び出したユーザー自身の Customer でだけ開く。"""
        StripeCustomer.objects.create(user=user, stripe_customer_id='cus_mine')
        StripeCustomer.objects.create(user=other_user, stripe_customer_id='cus_other')
        with patch(
            'stripe.billing_portal.Session.create',
            return_value=SimpleNamespace(url='https://billing.stripe.test/p/1'),
        ) as create_portal:
            response = auth_client.post('/api/billing/portal/')

        assert response.status_code == 200
        assert response.json() == {'url': 'https://billing.stripe.test/p/1'}
        assert create_portal.call_args.kwargs['customer'] == 'cus_mine'
        assert 'configuration' not in create_portal.call_args.kwargs

    def test_ignores_customer_id_sent_by_client(self, user, other_user, auth_client):
        """本文で他人の Customer ID を送っても無視する。"""
        StripeCustomer.objects.create(user=user, stripe_customer_id='cus_mine')
        StripeCustomer.objects.create(user=other_user, stripe_customer_id='cus_other')
        with patch(
            'stripe.billing_portal.Session.create',
            return_value=SimpleNamespace(url='https://billing.stripe.test/p/1'),
        ) as create_portal:
            auth_client.post(
                '/api/billing/portal/',
                {'customer': 'cus_other'},
                content_type='application/json',
            )

        assert create_portal.call_args.kwargs['customer'] == 'cus_mine'

    def test_passes_configured_portal_configuration(self, user, auth_client, billing_settings):
        """Portal 設定 ID が env にあれば Stripe へ渡す。"""
        billing_settings.STRIPE_PORTAL_CONFIGURATION_ID = 'bpc_test_1'
        StripeCustomer.objects.create(user=user, stripe_customer_id='cus_mine')
        with patch(
            'stripe.billing_portal.Session.create',
            return_value=SimpleNamespace(url='https://billing.stripe.test/p/1'),
        ) as create_portal:
            auth_client.post('/api/billing/portal/')

        assert create_portal.call_args.kwargs['configuration'] == 'bpc_test_1'

    def test_without_customer_returns_400(self, auth_client):
        """まだ Customer が無い（何も購入していない）ユーザーは 400。"""
        response = auth_client.post('/api/billing/portal/')

        assert response.status_code == 400

    def test_requires_authentication(self, billing_settings):
        """未認証は 401。"""
        assert Client().post('/api/billing/portal/').status_code == 401


class TestBillingStatus:
    def test_returns_plan_balance_by_bucket_and_history(self, user, auth_client):
        """状態 API はプラン・バケット別残高・販売中の商品・台帳を返す。"""
        Subscription.objects.create(
            user=user,
            stripe_subscription_id='sub_1',
            plan_code='standard',
            status='active',
            cancel_at_period_end=True,
        )
        StripeCustomer.objects.create(user=user, stripe_customer_id='cus_1')
        grant_admin_credits(user, amount=40, reference='seed')

        data = auth_client.get('/api/billing/status/').json()

        assert data['subscription']['plan_name'] == 'Standard'
        assert data['subscription']['is_active'] is True
        assert data['subscription']['cancel_at_period_end'] is True
        assert data['balance']['purchased'] == 40
        assert data['has_billing_account'] is True
        assert [plan['code'] for plan in data['plans']] == ['standard']
        assert 'stripe_price_id' not in data['plans'][0]
        assert [pack['code'] for pack in data['credit_packs']] == ['small']
        assert data['ledger_entries'][0]['kind'] == CreditLedgerEntry.KIND_ADMIN_GRANT
        assert data['policy']['monthly_rollover'] is False

    def test_balance_endpoint(self, user, auth_client):
        """軽量な残高 API。"""
        grant_admin_credits(user, amount=7, reference='seed')

        data = auth_client.get('/api/billing/balance/').json()

        assert data['spendable'] == 7
