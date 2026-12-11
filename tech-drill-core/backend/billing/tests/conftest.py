import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from accounts.auth import get_tokens_for_user

from .helpers import (
    PACK_CREDITS,
    PACK_PRICE_ID,
    PLAN_MONTHLY_CREDITS,
    PLAN_PRICE_ID,
    WEBHOOK_SECRET,
)

User = get_user_model()


@pytest.fixture
def billing_settings(settings):
    """テスト用の課金設定（金額・Price ID はすべてダミー。実キーは使わない）。"""
    settings.STRIPE_SECRET_KEY = 'sk_test_dummy_for_pytest'
    settings.STRIPE_WEBHOOK_SECRET = WEBHOOK_SECRET
    settings.STRIPE_PORTAL_CONFIGURATION_ID = ''
    settings.BILLING_PLANS = [
        {
            'code': 'standard',
            'name': 'Standard',
            'stripe_price_id': PLAN_PRICE_ID,
            'amount_minor': 1000,
            'monthly_credits': PLAN_MONTHLY_CREDITS,
        }
    ]
    settings.BILLING_CREDIT_PACKS = [
        {
            'code': 'small',
            'name': 'Small',
            'stripe_price_id': PACK_PRICE_ID,
            'amount_minor': 500,
            'credits': PACK_CREDITS,
        },
        {
            'code': 'large',
            'name': 'Large',
            'stripe_price_id': '',
            'amount_minor': 0,
            'credits': 0,
        },
    ]
    settings.BILLING_INITIAL_CREDITS = 0
    settings.BILLING_MONTHLY_CREDITS_ROLLOVER = False
    settings.BILLING_PAST_DUE_GRACE_DAYS = 7
    settings.BILLING_AI_INPUT_CREDITS_PER_1K = 1
    settings.BILLING_AI_OUTPUT_CREDITS_PER_1K = 5
    return settings


@pytest.fixture
def user(billing_settings):
    return User.objects.create_user(
        email='billing-user@example.com', password='password123', email_verified=True
    )


@pytest.fixture
def other_user(billing_settings):
    return User.objects.create_user(
        email='billing-other@example.com', password='password123', email_verified=True
    )


@pytest.fixture
def auth_client(user):
    token = get_tokens_for_user(user)['access']
    return Client(HTTP_AUTHORIZATION=f'Bearer {token}')
