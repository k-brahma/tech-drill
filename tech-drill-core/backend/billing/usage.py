"""課金画面向けの集計（langtrail の usage dashboard を移植）。

数字はすべて台帳から作るので、画面の表示と実際の課金が必ず一致する。
"""

import math
from collections import defaultdict
from datetime import datetime, timedelta

from django.utils import timezone

from .models import CreditLedgerEntry, PurchaseTransaction

USAGE_WINDOW_DAYS = 30


def _empty_group():
    return {'credits': 0, 'calls': 0, 'input_tokens': 0, 'output_tokens': 0}


def build_usage_summary(user, days: int = USAGE_WINDOW_DAYS) -> dict:
    """直近 ``days`` 日の AI 利用（日別・機能別）を台帳の消費エントリから集計する。"""
    today = timezone.localdate()
    start_date = today - timedelta(days=days - 1)
    since = timezone.make_aware(datetime.combine(start_date, datetime.min.time()))

    daily = {start_date + timedelta(days=i): {'credits': 0, 'calls': 0} for i in range(days)}
    by_feature = defaultdict(_empty_group)
    total_credits = 0
    total_calls = 0

    entries = CreditLedgerEntry.objects.filter(
        user=user, kind=CreditLedgerEntry.KIND_CONSUMPTION, created_at__gte=since
    ).order_by('created_at')
    for entry in entries:
        credits = -entry.amount
        snapshot = entry.source_snapshot or {}
        day = timezone.localdate(entry.created_at)
        if day in daily:
            daily[day]['credits'] += credits
            daily[day]['calls'] += 1
        group = by_feature[snapshot.get('feature') or 'unknown']
        group['credits'] += credits
        group['calls'] += 1
        group['input_tokens'] += int(snapshot.get('input_tokens') or 0)
        group['output_tokens'] += int(snapshot.get('output_tokens') or 0)
        total_credits += credits
        total_calls += 1

    return {
        'days': days,
        'total_credits': total_credits,
        'total_calls': total_calls,
        'avg_credits_per_call': math.ceil(total_credits / total_calls) if total_calls else 0,
        'daily': [{'date': day.isoformat(), **values} for day, values in sorted(daily.items())],
        'by_feature': sorted(
            ({'key': key, **values} for key, values in by_feature.items()),
            key=lambda row: (-row['credits'], row['key']),
        ),
    }


def purchase_history(user, limit: int = 20) -> list[dict]:
    return [
        {
            'provider_transaction_id': item.provider_transaction_id,
            'transaction_type': item.transaction_type,
            'description': item.description,
            'amount_minor': item.amount_minor,
            'currency': item.currency,
            'status': item.status,
            'purchased_at': item.purchased_at,
        }
        for item in PurchaseTransaction.objects.filter(user=user)[:limit]
    ]
