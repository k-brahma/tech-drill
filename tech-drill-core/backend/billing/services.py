"""クレジット台帳とサブスクリプション権利の判定。

ここが残高を変更する唯一の入口。残高（:class:`CreditBalance`）は必ず
``select_for_update`` でロックしてから台帳エントリと同じトランザクションで更新する。

バケットの方針（既定値。settings で変更可）:

- 月次付与分（monthly）は請求期間ごとにリセットし、繰り越さない
  （``BILLING_MONTHLY_CREDITS_ROLLOVER``）
- 購入分（purchased）は失効しない
- 消費は月次付与分から先に使い、足りない分を購入分から引く。
  購入分は負になることがある（事前確認後の応答が想定より長かった場合の超過分）
- 支払い失敗（past_due）の間は ``BILLING_PAST_DUE_GRACE_DAYS`` 日だけ月次付与分を使える
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import CreditBalance, CreditLedgerEntry, Subscription

logger = logging.getLogger(__name__)

PRICING_VERSION_INITIAL = 'initial_v1'
PRICING_VERSION_AI = 'anthropic_tokens_per_1k_v1'
PRICING_VERSION_PACK = 'credit_pack_v1'
PRICING_VERSION_MONTHLY = 'monthly_allowance_v1'
PRICING_VERSION_ADMIN = 'admin_v1'
PRICING_VERSION_EXPIRY = 'monthly_expiry_v1'

#: サブスクリプションの月次付与分を使える状態
ENTITLED_STATUSES = {Subscription.STATUS_ACTIVE, Subscription.STATUS_TRIALING}


@dataclass(frozen=True)
class LedgerWriteResult:
    entry: CreditLedgerEntry
    created: bool


class InsufficientCreditsError(Exception):
    """AI 呼び出し前の残高確認で、使えるクレジットが無いときに送出する。

    API 層で HTTP 402 に変換する。payload はフロントエンドが「プランに加入」
    「クレジットを購入」のどちらを勧めるか決められるだけの情報を含む。
    """

    def __init__(self, *, user, reason: str, required_credits: int = 1):
        super().__init__('AIクレジットが不足しています')
        self.reason = reason
        self.required_credits = required_credits
        self.balance = get_balance_summary(user)
        subscription = Subscription.objects.filter(user=user).first()
        self.subscription_status = subscription.status if subscription else ''
        self.has_subscription = has_monthly_entitlement(subscription)

    def to_payload(self) -> dict:
        return {
            'code': 'insufficient_credits',
            'detail': str(self),
            'reason': self.reason,
            'required_credits': self.required_credits,
            'balance': self.balance['spendable'],
            'monthly_balance': self.balance['monthly'],
            'purchased_balance': self.balance['purchased'],
            'subscription_status': self.subscription_status,
            'has_subscription': self.has_subscription,
        }


def _ceil_units(tokens: int) -> int:
    return (max(int(tokens or 0), 0) + 999) // 1000


def calculate_ai_credits(*, input_tokens: int, output_tokens: int) -> int:
    """トークン数から消費クレジットを計算する（1,000 token 単位で切り上げ、最低 1）。"""
    return max(
        _ceil_units(input_tokens) * settings.BILLING_AI_INPUT_CREDITS_PER_1K
        + _ceil_units(output_tokens) * settings.BILLING_AI_OUTPUT_CREDITS_PER_1K,
        1,
    )


def _find_entry(kind: str, source_type: str, source_id: str) -> CreditLedgerEntry | None:
    return CreditLedgerEntry.objects.filter(
        kind=kind, source_type=source_type, source_id=source_id
    ).first()


def _lock_balance(user) -> CreditBalance:
    CreditBalance.objects.get_or_create(user=user)
    balance = CreditBalance.objects.select_for_update().get(user=user)
    balance.user = user
    return balance


def _append_entry(
    balance: CreditBalance,
    *,
    kind: str,
    monthly_delta: int,
    purchased_delta: int,
    source_type: str,
    source_id: str,
    source_snapshot: dict,
    pricing_version: str,
) -> CreditLedgerEntry:
    """ロック済みの残高へ増減を適用し、台帳エントリを 1 件追加する（呼び出し側で atomic）。"""
    balance.monthly_balance += monthly_delta
    balance.purchased_balance += purchased_delta
    balance.save(
        update_fields=[
            'monthly_balance',
            'purchased_balance',
            'monthly_period_start',
            'monthly_period_end',
            'updated_at',
        ]
    )
    return CreditLedgerEntry.objects.create(
        user=balance.user,
        user_id_snapshot=str(balance.user_id),
        kind=kind,
        monthly_delta=monthly_delta,
        purchased_delta=purchased_delta,
        amount=monthly_delta + purchased_delta,
        monthly_balance_after=balance.monthly_balance,
        purchased_balance_after=balance.purchased_balance,
        source_type=source_type,
        source_id=source_id,
        source_snapshot=source_snapshot,
        pricing_version=pricing_version,
    )


def _write_once(user, *, kind: str, source_type: str, source_id: str, apply) -> LedgerWriteResult:
    """``(kind, source_type, source_id)`` 単位で 1 回だけ記帳する共通処理。

    ``apply(balance)`` はロック済み残高を受け取り、追加したエントリ（増減なしなら None）を返す。
    並行実行で一意制約に当たった場合は、先に書かれたエントリを返す。
    """
    existing = _find_entry(kind, source_type, source_id)
    if existing:
        return LedgerWriteResult(existing, False)
    try:
        with transaction.atomic():
            balance = _lock_balance(user)
            existing = _find_entry(kind, source_type, source_id)
            if existing:
                return LedgerWriteResult(existing, False)
            entry = apply(balance)
            return LedgerWriteResult(entry, entry is not None)
    except IntegrityError:
        return LedgerWriteResult(
            CreditLedgerEntry.objects.get(kind=kind, source_type=source_type, source_id=source_id),
            False,
        )


def _write_purchased_once(
    user, *, kind, amount, source_type, source_id, source_snapshot, pricing_version
) -> LedgerWriteResult:
    def apply(balance):
        return _append_entry(
            balance,
            kind=kind,
            monthly_delta=0,
            purchased_delta=amount,
            source_type=source_type,
            source_id=source_id,
            source_snapshot=source_snapshot,
            pricing_version=pricing_version,
        )

    return _write_once(user, kind=kind, source_type=source_type, source_id=source_id, apply=apply)


def grant_initial_credits_once(user) -> LedgerWriteResult | None:
    """初期クレジットを 1 ユーザー 1 回だけ購入分バケットへ付与する。

    新規ユーザーは作成時（signal）、既存ユーザーは最初に残高を参照したときに付与される。
    ``BILLING_INITIAL_CREDITS`` が 0 なら何もしない。
    """
    amount = settings.BILLING_INITIAL_CREDITS
    if amount <= 0:
        return None
    return _write_purchased_once(
        user,
        kind=CreditLedgerEntry.KIND_INITIAL_GRANT,
        amount=amount,
        source_type='user',
        source_id=str(user.pk),
        source_snapshot={'credits': amount},
        pricing_version=PRICING_VERSION_INITIAL,
    )


def grant_admin_credits(
    user, *, amount: int, reason: str = '', reference: str | None = None
) -> LedgerWriteResult:
    """管理者が購入分バケットへクレジットを足す（負数なら減らす）。

    ``reference`` を渡すと冪等になる（同じ reference の 2 回目は何もしない）。
    """
    if amount == 0:
        raise ValueError('amount must not be zero')
    kind = CreditLedgerEntry.KIND_ADMIN_GRANT if amount > 0 else CreditLedgerEntry.KIND_ADJUSTMENT
    return _write_purchased_once(
        user,
        kind=kind,
        amount=amount,
        source_type='manual',
        source_id=reference or uuid.uuid4().hex,
        source_snapshot={'reason': reason, 'reference': reference or ''},
        pricing_version=PRICING_VERSION_ADMIN,
    )


def grant_credit_pack_once(checkout_session) -> LedgerWriteResult:
    """支払い済み Checkout のクレジットパックを購入分バケットへ付与する（Checkout 単位で 1 回）。"""
    return _write_purchased_once(
        checkout_session.user,
        kind=CreditLedgerEntry.KIND_PURCHASE,
        amount=checkout_session.credit_amount_snapshot,
        source_type='stripe_checkout_session',
        source_id=str(checkout_session.pk),
        source_snapshot={
            'stripe_session_id': checkout_session.stripe_session_id,
            'credit_pack_code': checkout_session.credit_pack_code,
        },
        pricing_version=PRICING_VERSION_PACK,
    )


def grant_monthly_allowance(
    user,
    *,
    invoice_id: str,
    credits: int,
    period_start,
    period_end,
    plan_code: str,
) -> str:
    """支払い済み請求書 1 件につき、その請求期間の月次付与分を付与する。

    - 同じ請求書で 2 回目以降は何もしない（``'duplicate'``）
    - いま付与済みの期間より古い期間の請求書が遅れて届いた場合は付与しない（``'stale'``）
    - 繰り越さない設定なら、残っている月次付与分を失効させてから付与し直す

    :return: ``'granted'`` / ``'duplicate'`` / ``'stale'``
    """
    if _find_entry(CreditLedgerEntry.KIND_MONTHLY_ALLOWANCE, 'stripe_invoice', invoice_id):
        return 'duplicate'

    with transaction.atomic():
        balance = _lock_balance(user)
        if _find_entry(CreditLedgerEntry.KIND_MONTHLY_ALLOWANCE, 'stripe_invoice', invoice_id):
            return 'duplicate'
        if (
            balance.monthly_period_end is not None
            and period_end is not None
            and period_end <= balance.monthly_period_end
        ):
            return 'stale'

        snapshot = {
            'invoice_id': invoice_id,
            'plan_code': plan_code,
            'period_start': period_start.isoformat() if period_start else None,
            'period_end': period_end.isoformat() if period_end else None,
        }
        if not settings.BILLING_MONTHLY_CREDITS_ROLLOVER and balance.monthly_balance > 0:
            _append_entry(
                balance,
                kind=CreditLedgerEntry.KIND_EXPIRY,
                monthly_delta=-balance.monthly_balance,
                purchased_delta=0,
                source_type='stripe_invoice',
                source_id=invoice_id,
                source_snapshot={**snapshot, 'reason': 'period_reset'},
                pricing_version=PRICING_VERSION_EXPIRY,
            )
        balance.monthly_period_start = period_start
        balance.monthly_period_end = period_end
        _append_entry(
            balance,
            kind=CreditLedgerEntry.KIND_MONTHLY_ALLOWANCE,
            monthly_delta=credits,
            purchased_delta=0,
            source_type='stripe_invoice',
            source_id=invoice_id,
            source_snapshot=snapshot,
            pricing_version=PRICING_VERSION_MONTHLY,
        )
    return 'granted'


def expire_monthly_credits(user, *, source_type: str, source_id: str, reason: str):
    """残っている月次付与分をすべて失効させる（サブスクリプション終了時など）。"""

    def apply(balance):
        if balance.monthly_balance <= 0:
            return None
        return _append_entry(
            balance,
            kind=CreditLedgerEntry.KIND_EXPIRY,
            monthly_delta=-balance.monthly_balance,
            purchased_delta=0,
            source_type=source_type,
            source_id=source_id,
            source_snapshot={'reason': reason},
            pricing_version=PRICING_VERSION_EXPIRY,
        )

    return _write_once(
        user,
        kind=CreditLedgerEntry.KIND_EXPIRY,
        source_type=source_type,
        source_id=source_id,
        apply=apply,
    )


def has_monthly_entitlement(subscription: Subscription | None, *, now=None) -> bool:
    """このサブスクリプションで月次付与分を使ってよいか。

    active / trialing は常に可。past_due は支払い失敗から猶予日数のあいだだけ可。
    """
    if subscription is None:
        return False
    if subscription.status in ENTITLED_STATUSES:
        return True
    if subscription.status == Subscription.STATUS_PAST_DUE:
        grace = timedelta(days=settings.BILLING_PAST_DUE_GRACE_DAYS)
        since = subscription.past_due_since or timezone.now()
        return (now or timezone.now()) < since + grace
    return False


#: 放置すると次回も請求される状態（アカウント削除前に解約が必要）
RENEWING_STATUSES = {
    Subscription.STATUS_ACTIVE,
    Subscription.STATUS_TRIALING,
    Subscription.STATUS_PAST_DUE,
    Subscription.STATUS_UNPAID,
    Subscription.STATUS_PAUSED,
}


def has_renewing_subscription(user) -> bool:
    """期間末の解約予約がなく、今後も請求が続くサブスクリプションがあるか。"""
    return Subscription.objects.filter(
        user=user, status__in=RENEWING_STATUSES, cancel_at_period_end=False
    ).exists()


def get_balance_summary(user) -> dict:
    """バケット別の残高と、いま使えるクレジット（spendable）を返す。

    既存ユーザーの初期付与はここで遅延実行する（移行作業なしで全員に残高が入る）。
    """
    grant_initial_credits_once(user)
    balance, _ = CreditBalance.objects.get_or_create(user=user)
    subscription = Subscription.objects.filter(user=user).first()
    monthly_active = has_monthly_entitlement(subscription)
    monthly_usable = max(balance.monthly_balance, 0) if monthly_active else 0
    return {
        'monthly': balance.monthly_balance,
        'purchased': balance.purchased_balance,
        'total': balance.total,
        'spendable': monthly_usable + balance.purchased_balance,
        'monthly_active': monthly_active,
        'monthly_period_end': balance.monthly_period_end,
    }


def require_credits(user, *, reason: str) -> int:
    """AI 呼び出しの前に、使えるクレジットが 1 以上あることを確認する。

    足りなければ :class:`InsufficientCreditsError`。消費量は応答後に確定するため、
    ここでは予約（仮押さえ）をしない。
    """
    spendable = get_balance_summary(user)['spendable']
    if spendable < 1:
        raise InsufficientCreditsError(user=user, reason=reason)
    return spendable


def consume_credits(
    user, *, credits: int, source_type: str, source_id: str, source_snapshot: dict
) -> LedgerWriteResult:
    """クレジットを消費する。月次付与分（使える状態のとき）を先に使い、残りを購入分から引く。"""
    if credits <= 0:
        raise ValueError('credits must be positive')

    def apply(balance):
        subscription = Subscription.objects.filter(user_id=balance.user_id).first()
        monthly_available = (
            max(balance.monthly_balance, 0) if has_monthly_entitlement(subscription) else 0
        )
        from_monthly = min(credits, monthly_available)
        return _append_entry(
            balance,
            kind=CreditLedgerEntry.KIND_CONSUMPTION,
            monthly_delta=-from_monthly,
            purchased_delta=-(credits - from_monthly),
            source_type=source_type,
            source_id=source_id,
            source_snapshot={**source_snapshot, 'charged_credits': credits},
            pricing_version=PRICING_VERSION_AI,
        )

    return _write_once(
        user,
        kind=CreditLedgerEntry.KIND_CONSUMPTION,
        source_type=source_type,
        source_id=source_id,
        apply=apply,
    )


def charge_anthropic_usage(user, *, feature: str, message) -> LedgerWriteResult | None:
    """Anthropic の応答（``Message``）の usage からクレジットを消費する。

    応答 ID（``msg_...``）を冪等キーにするので、同じ応答を二重に課金しない。
    課金の失敗で AI の結果を捨てないよう、例外はログに残して None を返す。
    """
    usage = getattr(message, 'usage', None)
    input_tokens = (
        int(getattr(usage, 'input_tokens', 0) or 0)
        + int(getattr(usage, 'cache_creation_input_tokens', 0) or 0)
        + int(getattr(usage, 'cache_read_input_tokens', 0) or 0)
    )
    output_tokens = int(getattr(usage, 'output_tokens', 0) or 0)
    credits = calculate_ai_credits(input_tokens=input_tokens, output_tokens=output_tokens)
    message_id = getattr(message, 'id', '') or f'local-{uuid.uuid4().hex}'
    try:
        return consume_credits(
            user,
            credits=credits,
            source_type='anthropic_message',
            source_id=str(message_id),
            source_snapshot={
                'feature': feature,
                'model': getattr(message, 'model', '') or '',
                'input_tokens': input_tokens,
                'output_tokens': output_tokens,
            },
        )
    except Exception:
        logger.exception('Failed to charge AI usage (user=%s feature=%s)', user.pk, feature)
        return None
