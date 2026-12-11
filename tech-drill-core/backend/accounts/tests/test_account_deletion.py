"""accounts.account_deletion サービスと、delete_due_accounts コマンド /
purge_due_accounts Celery タスクの両実行経路を検証する。"""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.utils import timezone

from accounts import account_deletion
from accounts.account_deletion import (
    TOKEN_TTL,
    AccountDeletionError,
    AccountPurgeFailed,
    DeletionResendTooSoon,
    collect_account_file_names,
    create_deletion_request,
    delete_account_now,
    delete_storage_files,
    hash_token,
    invalidate_request,
    perform_due_account_deletions,
    request_deletion_email,
    seconds_until_resend_allowed,
    verify_deletion_token,
)
from accounts.models import AccountDeletionAuditLog, AccountDeletionRequest
from accounts.tasks import purge_due_accounts

User = get_user_model()


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email='delete-me@example.com',
        password='testpass123',
        full_name='Delete Me',
        email_verified=True,
    )


class TestAccountDeletionCreateDeletionRequest:
    def test_stores_only_hash_and_returns_raw_token(self, user):
        """生トークンを返し、DB にはハッシュのみ保存することを確認する。"""
        token = create_deletion_request(user)

        request = AccountDeletionRequest.objects.get(user=user)
        assert token
        assert request.token_hash != token
        assert request.token_hash == account_deletion.hash_token(token)
        assert request.expires_at > timezone.now()

    def test_records_requested_audit(self, user):
        """削除リクエスト開始の監査ログが残ることを確認する。"""
        create_deletion_request(user, ip='203.0.113.1', user_agent='pytest-agent')

        log = AccountDeletionAuditLog.objects.get(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.REQUESTED
        )
        assert log.detail['ip'] == '203.0.113.1'
        assert log.detail['user_agent'] == 'pytest-agent'

    def test_invalidates_previous_unused_requests(self, user):
        """再発行時に同じユーザーの未使用トークンを無効化することを確認する。"""
        first_token = create_deletion_request(user)
        create_deletion_request(user)

        first = AccountDeletionRequest.objects.get(
            token_hash=account_deletion.hash_token(first_token)
        )
        assert first.invalidated_at is not None


class TestAccountDeletionRequestDeletionEmail:
    def test_returns_token_and_request(self, user):
        """ロック付き入口がトークンと作成済みリクエストを返すことを確認する。"""
        token, request = request_deletion_email(user)

        assert request.token_hash == hash_token(token)
        assert request.user_id == user.id
        assert request.used_at is None

    def test_raises_when_resend_too_soon(self, user):
        """再送制限中は DeletionResendTooSoon を送出することを確認する（並行直列化の保証）。"""
        request_deletion_email(user)

        with pytest.raises(DeletionResendTooSoon):
            request_deletion_email(user)


class TestAccountDeletionInvalidateRequest:
    def test_invalidates_only_target_request(self, user):
        """指定の1件だけを無効化し、別の未使用トークンは消費可能なまま残すことを確認する。"""
        now = timezone.now()
        token_a, request_a = request_deletion_email(user, now=now)
        # 並行で作られた別の未使用トークン B を手で用意する（create 経由だと A を無効化するため）
        token_b = 'concurrent-token-b'
        request_b = AccountDeletionRequest.objects.create(
            user=user,
            token_hash=hash_token(token_b),
            created_at=now,
            expires_at=now + TOKEN_TTL,
        )

        invalidate_request(request_a, now=now)

        request_a.refresh_from_db()
        request_b.refresh_from_db()
        assert request_a.invalidated_at is not None
        assert request_b.invalidated_at is None
        assert request_b.is_consumable(now)


class TestAccountDeletionVerifyDeletionToken:
    def test_returns_request_for_valid_token(self, user):
        """有効なトークンと一致ユーザーで対象リクエストを返すことを確認する。"""
        token = create_deletion_request(user)

        request = verify_deletion_token(token, user)

        assert request.user_id == user.id

    def test_rejects_token_issued_for_other_user(self, user, db):
        """別ユーザーのトークンでは拒否することを確認する（なりすまし防止）。"""
        other = User.objects.create_user(
            email='other@example.com', password='x', email_verified=True
        )
        token = create_deletion_request(user)

        with pytest.raises(AccountDeletionError):
            verify_deletion_token(token, other)

    def test_rejects_expired_token(self, user):
        """期限切れトークンを拒否することを確認する。"""
        token = create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with pytest.raises(AccountDeletionError):
            verify_deletion_token(token, user)

    def test_rejects_used_token(self, user):
        """使用済みトークンを拒否することを確認する。"""
        token = create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(used_at=timezone.now())

        with pytest.raises(AccountDeletionError):
            verify_deletion_token(token, user)

    def test_rejects_invalidated_token(self, user):
        """無効化済みトークンを拒否することを確認する。"""
        token = create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(invalidated_at=timezone.now())

        with pytest.raises(AccountDeletionError):
            verify_deletion_token(token, user)

    def test_rejects_unknown_token(self, user):
        """存在しないトークンを拒否することを確認する。"""
        with pytest.raises(AccountDeletionError):
            verify_deletion_token('no-such-token', user)


class TestAccountDeletionDeleteAccountNow:
    def test_purges_user_files_and_records_audit(self, user, django_capture_on_commit_callbacks):
        """確認直後に物理削除し、commit 後にファイルを消し、監査ログを残すことを確認する。"""
        user.avatar.save('avatar.txt', ContentFile(b'avatar'), save=True)
        avatar_name = user.avatar.name
        user_id = user.id
        now = timezone.now()
        token = create_deletion_request(user, now=now)
        request = verify_deletion_token(token, user, now=now)

        with django_capture_on_commit_callbacks(execute=True):
            deleted = delete_account_now(user, request, now=now)

        assert deleted.user_id_text == str(user_id)
        assert deleted.email == 'delete-me@example.com'
        assert not User.objects.filter(id=user_id).exists()
        assert not AccountDeletionRequest.objects.filter(pk=request.pk).exists()
        assert not default_storage.exists(avatar_name)
        events = set(
            AccountDeletionAuditLog.objects.filter(user_id_text=str(user_id)).values_list(
                'event_type', flat=True
            )
        )
        assert {
            AccountDeletionAuditLog.REQUESTED,
            AccountDeletionAuditLog.PURGE_STARTED,
            AccountDeletionAuditLog.PURGE_SUCCEEDED,
        } <= events

    def test_rejects_consumed_request(self, user):
        """使用済みトークンでは削除しないことを確認する（並行 POST の後発を弾く）。"""
        now = timezone.now()
        token = create_deletion_request(user, now=now)
        request = verify_deletion_token(token, user, now=now)
        AccountDeletionRequest.objects.filter(pk=request.pk).update(used_at=now)

        with pytest.raises(AccountDeletionError):
            delete_account_now(user, request, now=now)

        assert User.objects.filter(id=user.id).exists()

    def test_rejects_expired_request(self, user):
        """検証後に期限が切れたトークンでは削除しないことを確認する。"""
        now = timezone.now()
        token = create_deletion_request(user, now=now)
        request = verify_deletion_token(token, user, now=now)

        with pytest.raises(AccountDeletionError):
            delete_account_now(user, request, now=now + TOKEN_TTL + timedelta(seconds=1))

        assert User.objects.filter(id=user.id).exists()

    def test_rejects_second_call_after_deletion(self, user):
        """同じトークンでの 2 回目は、ユーザーが消えているので AccountDeletionError になる。"""
        now = timezone.now()
        token = create_deletion_request(user, now=now)
        request = verify_deletion_token(token, user, now=now)
        delete_account_now(user, request, now=now)

        with pytest.raises(AccountDeletionError):
            delete_account_now(user, request, now=now)

    def test_rolls_back_and_records_failure_on_error(self, user):
        """削除中にエラーが起きたら DB を巻き戻し、PURGE_FAILED を残すことを確認する。"""
        now = timezone.now()
        token = create_deletion_request(user, now=now)
        request = verify_deletion_token(token, user, now=now)

        with patch.object(
            account_deletion, 'collect_account_file_names', side_effect=RuntimeError('boom')
        ):
            with pytest.raises(AccountPurgeFailed):
                delete_account_now(user, request, now=now)

        assert User.objects.filter(id=user.id).exists()
        request.refresh_from_db()
        assert request.is_consumable(now)
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.PURGE_FAILED
        ).exists()
        assert not AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED
        ).exists()


class TestAccountDeletionSecondsUntilResendAllowed:
    def test_returns_zero_without_prior_request(self, user):
        """過去のリクエストが無ければ 0（送信可）を返すことを確認する。"""
        assert seconds_until_resend_allowed(user) == 0

    def test_blocks_within_resend_interval(self, user):
        """直近送信から間隔内なら残り秒数（>0）を返すことを確認する。"""
        create_deletion_request(user)
        assert seconds_until_resend_allowed(user) > 0

    def test_allows_after_resend_interval(self, user):
        """送信間隔を過ぎていれば 0 を返すことを確認する。"""
        create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(
            created_at=timezone.now() - timedelta(minutes=10)
        )
        assert seconds_until_resend_allowed(user) == 0


class TestAccountDeletionCollectAccountFileNames:
    def test_collects_avatar_file(self, user):
        """avatar のファイル名を集めることを確認する。"""
        user.avatar.save('avatar.txt', ContentFile(b'avatar'), save=True)

        names = collect_account_file_names(user)

        assert user.avatar.name in names

    def test_returns_empty_without_avatar(self, user):
        """ユーザー紐付きファイルが無ければ空リストを返すことを確認する。"""
        assert collect_account_file_names(user) == []


def _make_scheduled_user(email, scheduled_for):
    user = User.objects.create_user(email=email, password='x', email_verified=True)
    user.deletion_requested_at = scheduled_for - timedelta(days=7)
    user.deletion_scheduled_for = scheduled_for
    user.save(update_fields=['deletion_requested_at', 'deletion_scheduled_for'])
    return user


class TestAccountDeletionPerformDueAccountDeletions:
    def test_purges_due_user_and_deletes_files(self, db, django_capture_on_commit_callbacks):
        """期限到来ユーザーを物理削除し、commit 後のファイル削除と監査ログを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('due@example.com', now - timedelta(minutes=1))
        user.avatar.save('avatar.txt', ContentFile(b'avatar'), save=True)
        avatar_name = user.avatar.name
        assert default_storage.exists(avatar_name)

        with django_capture_on_commit_callbacks(execute=True):
            summary = perform_due_account_deletions(now=now)

        assert summary['purged'] == 1
        assert not User.objects.filter(id=user.id).exists()
        assert not default_storage.exists(avatar_name)
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED
        ).exists()

    def test_does_not_purge_user_scheduled_in_future(self, db):
        """予定日が未来のユーザーは削除対象にしないことを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('future@example.com', now + timedelta(days=3))

        summary = perform_due_account_deletions(now=now)

        assert summary['purged'] == 0
        assert User.objects.filter(id=user.id).exists()

    def test_skips_when_reservation_cleared_after_selection(self, db):
        """選択直後にキャンセルされたケースを模し、行ロック後の再確認で削除しないことを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('raced@example.com', now - timedelta(minutes=1))
        # ジョブが id を取得した後に予約解除された状態を再現する
        User.objects.filter(id=user.id).update(deletion_scheduled_for=None)

        result = account_deletion._purge_single_account(user.id, now)

        assert result == 'skipped'
        assert User.objects.filter(id=user.id).exists()

    def test_records_failure_and_keeps_user_on_error(self, db):
        """削除中にエラーが起きたら PURGE_FAILED を残し、ユーザーを消さないことを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('boom@example.com', now - timedelta(minutes=1))

        with patch.object(
            account_deletion, 'collect_account_file_names', side_effect=RuntimeError('boom')
        ):
            summary = perform_due_account_deletions(now=now)

        assert summary['failed'] == 1
        assert User.objects.filter(id=user.id).exists()
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.PURGE_FAILED
        ).exists()

    def test_records_file_delete_failure_but_keeps_purge(
        self, db, django_capture_on_commit_callbacks
    ):
        """commit 後のファイル削除が失敗しても DB 削除は戻さず、FILE_DELETE_FAILED を残す。"""
        now = timezone.now()
        user = _make_scheduled_user('filefail@example.com', now - timedelta(minutes=1))
        user.avatar.save('avatar.txt', ContentFile(b'avatar'), save=True)

        with patch.object(account_deletion.default_storage, 'delete', side_effect=OSError('nope')):
            with django_capture_on_commit_callbacks(execute=True):
                summary = perform_due_account_deletions(now=now)

        assert summary['purged'] == 1
        assert not User.objects.filter(id=user.id).exists()
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.FILE_DELETE_FAILED
        ).exists()


class TestDeleteStorageFiles:
    def test_returns_failed_names_when_storage_raises(self, db):
        """ストレージ削除が失敗したファイル名だけを返し、残りの削除は続行することを確認する。"""
        with patch.object(account_deletion.default_storage, 'delete', side_effect=OSError('nope')):
            failed = delete_storage_files(['a.txt', 'b.txt'])

        assert failed == ['a.txt', 'b.txt']


class TestPurgeDueAccountsTask:
    def test_purges_due_accounts(self, db, django_capture_on_commit_callbacks):
        """Celery タスク経路でも期限到来アカウントを物理削除し、summary を返すことを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('celery@example.com', now - timedelta(minutes=1))

        with django_capture_on_commit_callbacks(execute=True):
            summary = purge_due_accounts()

        assert summary['purged'] == 1
        assert not User.objects.filter(id=user.id).exists()


class TestDeleteDueAccountsCommandHandle:
    def test_purges_due_accounts(self, db, django_capture_on_commit_callbacks):
        """management command が期限到来アカウントを物理削除することを確認する。"""
        now = timezone.now()
        user = _make_scheduled_user('cmd@example.com', now - timedelta(minutes=1))

        with django_capture_on_commit_callbacks(execute=True):
            call_command('delete_due_accounts')

        assert not User.objects.filter(id=user.id).exists()
