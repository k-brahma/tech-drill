"""billing テストの共通ヘルパー（Stripe webhook の署名付き POST など）。"""

import hashlib
import hmac
import json
import time

from django.test import Client

WEBHOOK_SECRET = 'whsec_test_secret'
PLAN_PRICE_ID = 'price_test_plan_standard'
PACK_PRICE_ID = 'price_test_pack_small'
PLAN_MONTHLY_CREDITS = 500
PACK_CREDITS = 300


def stripe_signature(payload: bytes, secret: str = WEBHOOK_SECRET) -> str:
    timestamp = str(int(time.time()))
    signed = timestamp.encode() + b'.' + payload
    digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f't={timestamp},v1={digest}'


def make_event(event_id: str, event_type: str, obj: dict, *, created: int | None = None) -> bytes:
    return json.dumps(
        {
            'id': event_id,
            'object': 'event',
            'type': event_type,
            'created': created if created is not None else int(time.time()),
            'data': {'object': obj},
        },
        separators=(',', ':'),
    ).encode()


def post_webhook(payload: bytes, *, signature: str | None = None, client=None, **headers):
    """CSRF を強制する Client で、Stripe と同じく Cookie も Origin も付けずに POST する。"""
    client = client or Client(enforce_csrf_checks=True)
    return client.post(
        '/api/billing/stripe/webhook',
        data=payload,
        content_type='application/json',
        HTTP_STRIPE_SIGNATURE=signature if signature is not None else stripe_signature(payload),
        **headers,
    )
