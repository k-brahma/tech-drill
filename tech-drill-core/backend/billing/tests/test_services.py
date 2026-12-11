"""クレジット台帳（バケット・消費順・月次リセット・失効・冪等性）を検証する。"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone

from billing.models import CreditBalance, CreditLedgerEntry, ImmutableLedgerError, Subscription
from billing.services import (
    InsufficientCreditsError,
    calculate_ai_credits,
    charge_anthropic_usage,
    consume_credits,
    expire_monthly_credits,
    get_balance_summary,
    grant_admin_credits,
    grant_monthly_allowance,
    has_monthly_entitlement,
    has_renewing_subscription,
    require_credits,
)

pytestmark = pytest.mark.django_db

User = get_user_model()

PERIOD_1 = (datetime(2026, 9, 1, tzinfo=UTC), datetime(2026, 10, 1, tzinfo=UTC))
PERIOD_2 = (datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC))


def _balance(user):
    return CreditBalance.objects.get(user=user)


def _activate(user, status=Subscription.STATUS_ACTIVE, **extra):
    return Subscription.objects.create(
        user=user, stripe_subscription_id='sub_test_1', plan_code='standard', status=status, **extra
    )


def _grant(user, invoice_id='in_1', credits=500, period=PERIOD_1):
    return grant_monthly_allowance(
        user,
        invoice_id=invoice_id,
        credits=credits,
        period_start=period[0],
        period_end=period[1],
        plan_code='standard',
    )


def _consume(user, credits, source_id):
    return consume_credits(
        user,
        credits=credits,
        source_type='test',
        source_id=source_id,
        source_snapshot={'feature': 'test'},
    )


class TestInitialGrant:
    def test_existing_user_gets_initial_credits_once_on_first_balance_read(self, billing_settings):
        """既存ユーザーは最初の残高参照で初期クレジットを 1 回だけ受け取る（締め出さない）。"""
        user = User.objects.create_user(email='old@example.com', password='x')
        billing_settings.BILLING_INITIAL_CREDITS = 100

        assert get_balance_summary(user)['purchased'] == 100
        assert get_balance_summary(user)['purchased'] == 100
        assert (
            CreditLedgerEntry.objects.filter(
                user=user, kind=CreditLedgerEntry.KIND_INITIAL_GRANT
            ).count()
            == 1
        )

    def test_new_user_gets_initial_credits_on_creation(self, billing_settings):
        """新規ユーザーは作成時の signal で初期クレジットを受け取る。"""
        billing_settings.BILLING_INITIAL_CREDITS = 50
        user = User.objects.create_user(email='new@example.com', password='x')

        assert _balance(user).purchased_balance == 50

    def test_zero_initial_credits_grants_nothing(self, user):
        """初期クレジット 0 の設定では台帳に何も書かない。"""
        assert get_balance_summary(user)['total'] == 0
        assert not CreditLedgerEntry.objects.filter(user=user).exists()


class TestConsumptionOrder:
    def test_consumption_spends_monthly_before_purchased(self, user):
        """消費は月次付与分から先に使い、足りない分だけ購入分から引く。"""
        _activate(user)
        _grant(user, credits=10)
        grant_admin_credits(user, amount=20, reference='seed')

        entry = _consume(user, 15, 'c1').entry

        assert (entry.monthly_delta, entry.purchased_delta, entry.amount) == (-10, -5, -15)
        balance = _balance(user)
        assert (balance.monthly_balance, balance.purchased_balance) == (0, 15)

    def test_monthly_credits_are_not_used_without_entitlement(self, user):
        """解約済みなど権利が無い状態では、残っている月次付与分を使わない。"""
        subscription = _activate(user)
        _grant(user, credits=10)
        subscription.status = Subscription.STATUS_CANCELED
        subscription.save()
        grant_admin_credits(user, amount=20, reference='seed')

        entry = _consume(user, 5, 'c1').entry

        assert (entry.monthly_delta, entry.purchased_delta) == (0, -5)
        assert get_balance_summary(user)['spendable'] == 15

    def test_overdraft_goes_to_purchased_bucket(self, user):
        """事前確認後の超過分は購入分がマイナスになって記録される。"""
        _activate(user)
        _grant(user, credits=3)

        entry = _consume(user, 5, 'c1').entry

        assert (entry.monthly_balance_after, entry.purchased_balance_after) == (0, -2)

    def test_same_source_is_charged_once(self, user):
        """同じ source（AI 応答 ID）の消費は 2 回目以降記帳しない。"""
        grant_admin_credits(user, amount=20, reference='seed')

        first = _consume(user, 5, 'msg_1')
        second = _consume(user, 5, 'msg_1')

        assert first.created and not second.created
        assert _balance(user).purchased_balance == 15


class TestMonthlyAllowance:
    def test_allowance_resets_without_rollover(self, user):
        """繰り越さない設定では、次の期間の付与前に残りの月次付与分を失効させる。"""
        _activate(user)
        _grant(user, 'in_1', 500, PERIOD_1)
        _consume(user, 100, 'c1')

        assert _grant(user, 'in_2', 500, PERIOD_2) == 'granted'

        assert _balance(user).monthly_balance == 500
        expiry = CreditLedgerEntry.objects.get(kind=CreditLedgerEntry.KIND_EXPIRY)
        assert expiry.monthly_delta == -400
        assert expiry.source_id == 'in_2'

    def test_allowance_rolls_over_when_enabled(self, user, billing_settings):
        """繰り越し設定を有効にすると、残りに新しい付与分を足す。"""
        billing_settings.BILLING_MONTHLY_CREDITS_ROLLOVER = True
        _activate(user)
        _grant(user, 'in_1', 500, PERIOD_1)
        _consume(user, 100, 'c1')

        _grant(user, 'in_2', 500, PERIOD_2)

        assert _balance(user).monthly_balance == 900
        assert not CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_EXPIRY).exists()

    def test_allowance_is_idempotent_per_invoice(self, user):
        """同じ請求書での付与は 1 回だけ。"""
        assert _grant(user, 'in_1') == 'granted'
        assert _grant(user, 'in_1') == 'duplicate'
        assert _balance(user).monthly_balance == 500

    def test_older_period_invoice_arriving_late_is_not_granted(self, user):
        """付与済み期間より古い期間の請求書が後から届いても、今期の付与を上書きしない。"""
        _grant(user, 'in_2', 500, PERIOD_2)

        assert _grant(user, 'in_1', 500, PERIOD_1) == 'stale'
        assert _balance(user).monthly_balance == 500
        assert _balance(user).monthly_period_end == PERIOD_2[1]

    def test_expire_monthly_credits_writes_expiry_once(self, user):
        """サブスクリプション終了時の失効は 1 回だけ記帳され、購入分は残る。"""
        _grant(user, 'in_1', 500)
        grant_admin_credits(user, amount=20, reference='seed')

        expire_monthly_credits(
            user, source_type='stripe_subscription', source_id='sub_1', reason='x'
        )
        again = expire_monthly_credits(
            user, source_type='stripe_subscription', source_id='sub_1', reason='x'
        )

        assert not again.created
        balance = _balance(user)
        assert (balance.monthly_balance, balance.purchased_balance) == (0, 20)

    def test_expire_with_empty_monthly_bucket_writes_nothing(self, user):
        """月次付与分が 0 なら失効エントリを作らない。"""
        result = expire_monthly_credits(
            user, source_type='stripe_subscription', source_id='sub_1', reason='x'
        )

        assert result.entry is None
        assert not CreditLedgerEntry.objects.filter(kind=CreditLedgerEntry.KIND_EXPIRY).exists()


class TestEntitlement:
    def test_past_due_keeps_access_within_grace_days(self, user, billing_settings):
        """支払い失敗から猶予日数のあいだは月次付与分を使える。"""
        subscription = _activate(
            user,
            status=Subscription.STATUS_PAST_DUE,
            past_due_since=timezone.now() - timedelta(days=6),
        )
        assert has_monthly_entitlement(subscription)

        subscription.past_due_since = timezone.now() - timedelta(days=8)
        assert not has_monthly_entitlement(subscription)

    def test_zero_grace_days_stops_access_immediately(self, user, billing_settings):
        """猶予 0 日なら past_due になった時点で月次付与分を使えない。"""
        billing_settings.BILLING_PAST_DUE_GRACE_DAYS = 0
        subscription = _activate(
            user, status=Subscription.STATUS_PAST_DUE, past_due_since=timezone.now()
        )

        assert not has_monthly_entitlement(subscription)

    def test_renewing_subscription_detection(self, user):
        """期間末解約を予約済みなら「更新が続く」扱いにしない。"""
        subscription = _activate(user)
        assert has_renewing_subscription(user)

        subscription.cancel_at_period_end = True
        subscription.save()
        assert not has_renewing_subscription(user)


class TestRequireCredits:
    def test_raises_with_payload_when_no_spendable_credits(self, user):
        """使えるクレジットが無ければ 402 用の payload を持つ例外を送出する。"""
        with pytest.raises(InsufficientCreditsError) as excinfo:
            require_credits(user, reason='chat')

        payload = excinfo.value.to_payload()
        assert payload['code'] == 'insufficient_credits'
        assert payload['reason'] == 'chat'
        assert payload['balance'] == 0
        assert payload['has_subscription'] is False

    def test_passes_when_purchased_credits_remain(self, user):
        """購入分が 1 以上あれば通す。"""
        grant_admin_credits(user, amount=1, reference='seed')

        assert require_credits(user, reason='chat') == 1


class TestAiCharging:
    def test_calculate_rounds_up_per_1k_tokens(self, billing_settings):
        """1,000 token 単位で切り上げ、入力 1・出力 5 クレジット（テスト設定）で計算する。"""
        assert calculate_ai_credits(input_tokens=1, output_tokens=0) == 1
        assert calculate_ai_credits(input_tokens=2500, output_tokens=1001) == 3 + 10
        assert calculate_ai_credits(input_tokens=0, output_tokens=0) == 1

    def test_charge_anthropic_usage_records_feature_and_tokens(self, user):
        """Anthropic の応答 usage から消費を記帳し、応答 ID で冪等にする。"""
        grant_admin_credits(user, amount=100, reference='seed')
        message = SimpleNamespace(
            id='msg_abc',
            model='test-model',
            usage=SimpleNamespace(
                input_tokens=1500,
                output_tokens=200,
                cache_creation_input_tokens=0,
                cache_read_input_tokens=600,
            ),
        )

        charge_anthropic_usage(user, feature='grade', message=message)
        charge_anthropic_usage(user, feature='grade', message=message)

        entry = CreditLedgerEntry.objects.get(kind=CreditLedgerEntry.KIND_CONSUMPTION)
        assert entry.amount == -(3 + 5)
        assert entry.source_id == 'msg_abc'
        assert entry.source_snapshot['feature'] == 'grade'
        assert entry.source_snapshot['input_tokens'] == 2100


class TestLedgerIntegrity:
    def test_ledger_entries_cannot_be_updated_or_deleted(self, user):
        """台帳は追記専用。save（更新）も delete も拒否する。"""
        entry = grant_admin_credits(user, amount=5, reference='seed').entry

        with pytest.raises(ImmutableLedgerError):
            entry.save()
        with pytest.raises(ImmutableLedgerError):
            entry.delete()

    def test_admin_negative_amount_is_recorded_as_adjustment(self, user):
        """負数の管理者付与は adjustment として記帳する。"""
        entry = grant_admin_credits(user, amount=-3, reference='fix').entry

        assert entry.kind == CreditLedgerEntry.KIND_ADJUSTMENT

    def test_grant_credits_command_is_idempotent_with_reference(self, user, capsys):
        """grant_credits コマンドは reference 付きなら再実行しても 1 回分だけ付与する。"""
        call_command('grant_credits', user.email, '250', '--reference', 'start')
        call_command('grant_credits', user.email, '250', '--reference', 'start')

        assert _balance(user).purchased_balance == 250
        assert 'Already applied' in capsys.readouterr().out
