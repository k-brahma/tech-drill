"""課金（月額サブスクリプション + クレジット）のモデル。

クレジットは 2 つのバケットで持つ。

- **monthly**（月次付与分）: サブスクリプションの請求ごとに付与する。既定では繰り越さない
- **purchased**（購入分）: クレジットパック購入・初期付与・管理者付与。失効しない

残高（:class:`CreditBalance`）は台帳（:class:`CreditLedgerEntry`）の集計結果のキャッシュであり、
両者は必ず同じトランザクションで更新する。台帳は追記専用で、更新・削除はしない。
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class ImmutableLedgerError(Exception):
    """台帳エントリを更新・削除しようとしたときに送出する。"""


class CreditBalance(models.Model):
    """ユーザーごとのクレジット残高（バケット別）。"""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='credit_balance',
    )
    monthly_balance = models.BigIntegerField(default=0)
    purchased_balance = models.BigIntegerField(default=0)
    #: いま monthly バケットに入っている付与分の請求期間（古い請求の遅延到着を判定する）
    monthly_period_start = models.DateTimeField(null=True, blank=True)
    monthly_period_end = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def total(self) -> int:
        return self.monthly_balance + self.purchased_balance


class CreditLedgerEntry(models.Model):
    """クレジット増減の追記専用台帳。

    ``(kind, source_type, source_id)`` が一意なので、同じ出来事（同じ請求書・同じ AI 応答）を
    二重に記帳しない。1 件のエントリが 2 つのバケットをまたいで増減することがある
    （消費が月次分を使い切って購入分へ食い込む場合など）ため、バケット別の増減を持つ。
    """

    KIND_INITIAL_GRANT = 'initial_grant'
    KIND_MONTHLY_ALLOWANCE = 'monthly_allowance'
    KIND_PURCHASE = 'purchase'
    KIND_CONSUMPTION = 'consumption'
    KIND_ADMIN_GRANT = 'admin_grant'
    KIND_EXPIRY = 'expiry'
    KIND_ADJUSTMENT = 'adjustment'
    KIND_CHOICES = [
        (KIND_INITIAL_GRANT, 'Initial grant'),
        (KIND_MONTHLY_ALLOWANCE, 'Monthly allowance'),
        (KIND_PURCHASE, 'Credit pack purchase'),
        (KIND_CONSUMPTION, 'Consumption'),
        (KIND_ADMIN_GRANT, 'Admin grant'),
        (KIND_EXPIRY, 'Expiry'),
        (KIND_ADJUSTMENT, 'Adjustment'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='credit_ledger_entries',
    )
    user_id_snapshot = models.CharField(max_length=64)
    kind = models.CharField(max_length=32, choices=KIND_CHOICES)
    monthly_delta = models.BigIntegerField(default=0)
    purchased_delta = models.BigIntegerField(default=0)
    amount = models.BigIntegerField()
    monthly_balance_after = models.BigIntegerField()
    purchased_balance_after = models.BigIntegerField()
    source_type = models.CharField(max_length=80)
    source_id = models.CharField(max_length=255)
    source_snapshot = models.JSONField(default=dict, blank=True)
    pricing_version = models.CharField(max_length=50)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['kind', 'source_type', 'source_id'], name='billing_ledger_source_uniq'
            ),
            models.CheckConstraint(
                condition=~Q(source_id=''), name='billing_ledger_source_id_nonblank'
            ),
            models.CheckConstraint(condition=~Q(amount=0), name='billing_ledger_amount_nonzero'),
            models.CheckConstraint(
                condition=Q(amount=F('monthly_delta') + F('purchased_delta')),
                name='billing_ledger_amount_is_bucket_sum',
            ),
        ]
        indexes = [models.Index(fields=['user', '-created_at'], name='billing_ledger_user_created')]

    @property
    def balance_after(self) -> int:
        return self.monthly_balance_after + self.purchased_balance_after

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableLedgerError('Credit ledger entries are append-only')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableLedgerError('Credit ledger entries are append-only')


class StripeCustomer(models.Model):
    """ユーザーと Stripe Customer の 1 対 1 対応。

    サブスクリプションもパック購入も同じ Customer で行い、webhook では Customer ID から
    ユーザーを引く。Checkout を作る前に作成するので、webhook の到着順に依存しない。
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='stripe_customer',
    )
    stripe_customer_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class Subscription(models.Model):
    """ユーザーの月額サブスクリプション状態（Stripe webhook の反映先）。"""

    STATUS_INCOMPLETE = 'incomplete'
    STATUS_INCOMPLETE_EXPIRED = 'incomplete_expired'
    STATUS_TRIALING = 'trialing'
    STATUS_ACTIVE = 'active'
    STATUS_PAST_DUE = 'past_due'
    STATUS_CANCELED = 'canceled'
    STATUS_UNPAID = 'unpaid'
    STATUS_PAUSED = 'paused'
    #: 以後の状態遷移が起きない（新しいサブスクリプションで置き換えてよい）状態
    TERMINAL_STATUSES = {STATUS_CANCELED, STATUS_INCOMPLETE_EXPIRED}

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='subscription',
    )
    stripe_subscription_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    plan_code = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=32, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    canceled_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    past_due_since = models.DateTimeField(null=True, blank=True)
    #: 最後に反映した状態変更イベントの ``event.created``（古いイベントの上書きを防ぐ）
    last_event_created = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)


class StripeCheckoutSession(models.Model):
    """アプリが作成した Stripe Checkout Session の控え。"""

    MODE_SUBSCRIPTION = 'subscription'
    MODE_PAYMENT = 'payment'
    STATUS_PENDING = 'pending'
    STATUS_COMPLETED = 'completed'
    STATUS_FAILED = 'failed'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='stripe_checkout_sessions',
    )
    user_id_snapshot = models.CharField(max_length=64)
    mode = models.CharField(max_length=20)
    plan_code = models.CharField(max_length=50, blank=True)
    credit_pack_code = models.CharField(max_length=50, blank=True)
    credit_amount_snapshot = models.PositiveIntegerField(default=0)
    amount_minor_snapshot = models.PositiveIntegerField()
    currency_snapshot = models.CharField(max_length=3)
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    status = models.CharField(max_length=20, default=STATUS_PENDING)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)


class PurchaseTransaction(models.Model):
    """支払い済みの取引（パック購入・サブスクリプションの請求）の控え。"""

    TYPE_CREDIT_PACK = 'credit_pack'
    TYPE_SUBSCRIPTION_INVOICE = 'subscription_invoice'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='purchase_transactions',
    )
    user_id_snapshot = models.CharField(max_length=64)
    transaction_type = models.CharField(max_length=32)
    provider_transaction_id = models.CharField(max_length=255, unique=True)
    description = models.CharField(max_length=255, blank=True)
    amount_minor = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=30, default='paid')
    purchased_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-purchased_at', '-id']


class StripeWebhookEvent(models.Model):
    """受信した Stripe webhook イベント（event id で冪等化する）。"""

    STATUS_RECEIVED = 'received'
    STATUS_PROCESSED = 'processed'
    STATUS_IGNORED = 'ignored'
    STATUS_FAILED = 'failed'
    DONE_STATUSES = {STATUS_PROCESSED, STATUS_IGNORED}

    stripe_event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, default=STATUS_RECEIVED)
    action = models.CharField(max_length=50, blank=True)
    last_error = models.TextField(blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    received_at = models.DateTimeField(default=timezone.now)
    processed_at = models.DateTimeField(null=True, blank=True)
