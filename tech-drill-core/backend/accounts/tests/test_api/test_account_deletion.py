"""アカウント削除 API（delete-request / delete-confirm）を検証する。"""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone
from ninja.testing import TestClient

from accounts.account_deletion import (
    create_deletion_request,
    seconds_until_resend_allowed,
    verify_deletion_token,
)
from accounts.api.api import router
from accounts.models import AccountDeletionAuditLog, AccountDeletionRequest
from billing.models import Subscription

User = get_user_model()

AUTH_TARGET = 'accounts.api.api.auth_bearer.authenticate'
EMAIL_TARGET = 'accounts.api.api._send_templated_email'


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email='owner@example.com',
        password='testpass123',
        full_name='Owner',
        email_verified=True,
    )


@pytest.fixture
def client():
    return TestClient(router)


def _auth_headers():
    return {'Authorization': 'Bearer fake_token'}


class TestAccountDeletionApiDeleteRequest:
    def test_sends_email_without_deleting(self, client, user):
        """確認メールを送り、アカウントは即時削除せず予約もしないことを確認する。"""
        with (
            patch(AUTH_TARGET, return_value=user),
            patch(EMAIL_TARGET) as mock_send,
        ):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email},
                headers=_auth_headers(),
            )

        assert response.status_code == 200
        assert mock_send.call_args.kwargs['recipient_email'] == user.email
        assert AccountDeletionRequest.objects.filter(user=user).exists()
        assert User.objects.filter(id=user.id).exists()
        assert User.objects.filter(id=user.id).exists()

    def test_rejects_while_subscription_keeps_renewing(self, client, user):
        """更新が続くサブスクリプションがある間は削除予約させない（削除後の請求を防ぐ）。"""
        Subscription.objects.create(user=user, stripe_subscription_id='sub_1', status='active')
        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET) as mock_send:
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email},
                headers=_auth_headers(),
            )

        assert response.status_code == 400
        mock_send.assert_not_called()
        assert not AccountDeletionRequest.objects.filter(user=user).exists()

    def test_allows_when_subscription_cancels_at_period_end(self, client, user):
        """期間末の解約を予約済みなら削除予約へ進める。"""
        Subscription.objects.create(
            user=user, stripe_subscription_id='sub_1', status='active', cancel_at_period_end=True
        )
        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email},
                headers=_auth_headers(),
            )

        assert response.status_code == 200

    def test_accepts_email_case_insensitively(self, client, user):
        """確認メールアドレスは大文字小文字差を無視して一致判定することを確認する。"""
        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email.upper()},
                headers=_auth_headers(),
            )

        assert response.status_code == 200

    def test_rejects_mismatched_email(self, client, user):
        """確認メールアドレスが一致しなければ 400 を返すことを確認する。"""
        with patch(AUTH_TARGET, return_value=user):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': 'wrong@example.com'},
                headers=_auth_headers(),
            )

        assert response.status_code == 400
        assert not AccountDeletionRequest.objects.filter(user=user).exists()

    def test_throttles_rapid_resend(self, client, user):
        """直近送信から間隔内の再送は 429 を返すことを確認する。"""
        create_deletion_request(user)

        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email},
                headers=_auth_headers(),
            )

        assert response.status_code == 429
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user.id), event_type=AccountDeletionAuditLog.RATE_LIMITED
        ).exists()

    def test_invalidates_request_when_email_fails(self, client, user):
        """メール送信に失敗したら発行トークンを無効化し、再送制限も残さないことを確認する。"""
        with (
            patch(AUTH_TARGET, return_value=user),
            patch(EMAIL_TARGET, side_effect=RuntimeError('smtp down')),
        ):
            response = client.post(
                '/me/delete-request',
                json={'confirmation_email': user.email},
                headers=_auth_headers(),
            )

        assert response.status_code == 400
        # 使用可能なトークンが残っていない
        assert not AccountDeletionRequest.objects.filter(
            user=user, used_at__isnull=True, invalidated_at__isnull=True
        ).exists()
        # 再送制限も残らず、すぐに再試行できる
        assert seconds_until_resend_allowed(user) == 0


class TestAccountDeletionApiDeleteConfirm:
    def test_validate_accepts_current_valid_token(self, client, user):
        """表示前検証で有効なトークンを受け付け、削除予約はしないことを確認する。"""
        token = create_deletion_request(user)

        with patch(AUTH_TARGET, return_value=user):
            response = client.post(
                '/me/delete-confirm/validate', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 200
        assert response.json()['valid'] is True
        assert User.objects.filter(id=user.id).exists()

    def test_validate_rejects_token_issued_for_other_user(self, client, user, db):
        """表示前検証で別ユーザー向けトークンは 403 を返すことを確認する。"""
        other = User.objects.create_user(
            email='other-validate@example.com', password='x', email_verified=True
        )
        token = create_deletion_request(user)

        with patch(AUTH_TARGET, return_value=other):
            response = client.post(
                '/me/delete-confirm/validate', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 403
        assert User.objects.filter(id=user.id).exists()

    def test_validate_rejects_expired_token(self, client, user):
        """表示前検証で期限切れトークンは 404 を返すことを確認する。"""
        token = create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with patch(AUTH_TARGET, return_value=user):
            response = client.post(
                '/me/delete-confirm/validate', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 404
        assert User.objects.filter(id=user.id).exists()

    def test_validate_rejects_used_token_before_wrong_user(self, client, user, db):
        """使用済みトークンは別ユーザーで開いても 403 ではなく 404 を返すことを確認する。"""
        other = User.objects.create_user(
            email='other-used@example.com', password='x', email_verified=True
        )
        token = create_deletion_request(user)
        AccountDeletionRequest.objects.filter(user=user).update(used_at=timezone.now())

        with patch(AUTH_TARGET, return_value=other):
            response = client.post(
                '/me/delete-confirm/validate', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 404
        assert User.objects.filter(id=user.id).exists()

    def test_deletes_account_immediately(self, client, user, django_capture_on_commit_callbacks):
        """確認 POST でその場で物理削除し、ファイル削除・監査ログ・完了メールを確認する。"""
        user.avatar.save('avatar.txt', ContentFile(b'avatar'), save=True)
        avatar_name = user.avatar.name
        user_id = user.id
        token = create_deletion_request(user)

        with (
            patch(AUTH_TARGET, return_value=user),
            patch(EMAIL_TARGET) as mock_send,
            django_capture_on_commit_callbacks(execute=True),
        ):
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 200
        assert response.json() == {'message': 'Account deleted'}
        assert not User.objects.filter(id=user_id).exists()
        assert not default_storage.exists(avatar_name)
        assert AccountDeletionAuditLog.objects.filter(
            user_id_text=str(user_id), event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED
        ).exists()
        assert mock_send.call_args.kwargs['recipient_email'] == 'owner@example.com'
        assert mock_send.call_args.kwargs['template_base'] == 'accounts/account_deleted'
        # 削除したアカウントの refresh Cookie は消す
        assert response.cookies[settings.REFRESH_COOKIE_NAME].value == ''

    def test_keeps_deletion_when_notice_email_fails(self, client, user):
        """完了メールの送信に失敗しても、削除は確定したまま 200 を返すことを確認する。"""
        token = create_deletion_request(user)

        with (
            patch(AUTH_TARGET, return_value=user),
            patch(EMAIL_TARGET, side_effect=RuntimeError('smtp down')),
        ):
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 200
        assert not User.objects.filter(email='owner@example.com').exists()

    def test_rejects_while_subscription_keeps_renewing(self, client, user):
        """確認メールの後に加入したサブスクリプションが更新継続中なら削除しない。"""
        token = create_deletion_request(user)
        Subscription.objects.create(user=user, stripe_subscription_id='sub_1', status='active')

        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET) as mock_send:
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 400
        mock_send.assert_not_called()
        assert User.objects.filter(id=user.id).exists()
        # トークンは消費されず、解約後に同じリンクで削除できる
        assert verify_deletion_token(token, user)

    def test_allows_when_subscription_cancels_at_period_end(self, client, user):
        """期間末の解約を予約済みなら削除できることを確認する。"""
        token = create_deletion_request(user)
        Subscription.objects.create(
            user=user, stripe_subscription_id='sub_1', status='active', cancel_at_period_end=True
        )

        with patch(AUTH_TARGET, return_value=user), patch(EMAIL_TARGET):
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 200
        assert not User.objects.filter(id=user.id).exists()

    def test_returns_500_and_keeps_account_when_purge_fails(self, client, user):
        """削除の途中で失敗したら 500 を返し、アカウントを残すことを確認する。"""
        token = create_deletion_request(user)

        with (
            patch(AUTH_TARGET, return_value=user),
            patch(EMAIL_TARGET) as mock_send,
            patch(
                'accounts.account_deletion.collect_account_file_names',
                side_effect=RuntimeError('boom'),
            ),
        ):
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 500
        mock_send.assert_not_called()
        assert User.objects.filter(id=user.id).exists()

    def test_requires_authentication(self, client, user):
        """ログインしていなければ確認 POST を拒否することを確認する。"""
        token = create_deletion_request(user)

        # authenticate を patch せず、無効トークンで未認証扱いにする
        response = client.post('/me/delete-confirm', json={'token': token}, headers=_auth_headers())

        assert response.status_code == 401
        assert User.objects.filter(id=user.id).exists()

    def test_rejects_token_issued_for_other_user(self, client, user, db):
        """別ユーザーのトークンでログイン中ユーザーを削除予約できないことを確認する。"""
        other = User.objects.create_user(
            email='attacker@example.com', password='x', email_verified=True
        )
        token = create_deletion_request(user)

        with patch(AUTH_TARGET, return_value=other):
            response = client.post(
                '/me/delete-confirm', json={'token': token}, headers=_auth_headers()
            )

        assert response.status_code == 403
        assert User.objects.filter(id=user.id).exists()

    def test_rejects_invalid_token(self, client, user):
        """存在しないトークンでは 400 を返すことを確認する。"""
        with patch(AUTH_TARGET, return_value=user):
            response = client.post(
                '/me/delete-confirm', json={'token': 'missing'}, headers=_auth_headers()
            )

        assert response.status_code == 400
        assert User.objects.filter(id=user.id).exists()
