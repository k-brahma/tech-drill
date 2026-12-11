"""accounts API の認証とアカウント操作エンドポイントを検証する。"""

import json
import secrets
from datetime import timedelta
from unittest.mock import Mock, patch

import pyotp
import pytest
import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.utils import timezone
from ninja.testing import TestClient

from accounts.api.api import (
    GOOGLE_OAUTH_STATE_COOKIE_NAME,
    GOOGLE_OAUTH_STATE_COOKIE_PATH,
    GOOGLE_OAUTH_STATE_PREFIX,
    router,
)
from accounts.auth import get_tokens_for_user
from accounts.mfa_temp_tokens import set_mfa_temp_cache_data
from accounts.models import AccountDeletionAuditLog, MFASettings

User = get_user_model()


@pytest.fixture
def valid_state(client):
    """/google/login が発行済みの有効な Google OAuth state を用意して返す。

    コールバックは CSRF 対策で state 検証を必須とするため、各テストはこの fixture で
    得た state を payload に含める。state はキャッシュに載せ、同じ値を ``client`` の
    Cookie にも入れて「フローを始めたブラウザ」を再現する。``client`` は各テストクラスの
    fixture が解決される。複数のテストクラスから使うためモジュール直下に置く。
    """
    state = 'test-oauth-state'
    cache.set(f'{GOOGLE_OAUTH_STATE_PREFIX}{state}', True, timeout=600)
    client.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME] = state
    return state


def _patch_google_code_exchange(
    *, google_id='google_state_binding', email='statebinding@example.com'
):
    """Google のコード交換と userinfo 取得を成功させる patch 群を返す。"""
    token_response = Mock()
    token_response.json.return_value = {'access_token': 'google_access_token'}
    token_response.raise_for_status = Mock()
    userinfo_response = Mock()
    userinfo_response.json.return_value = {
        'id': google_id,
        'email': email,
        'verified_email': True,
    }
    userinfo_response.raise_for_status = Mock()
    return (
        patch('accounts.api.api.requests.post', return_value=token_response),
        patch('accounts.api.api.requests.get', return_value=userinfo_response),
    )


@pytest.mark.django_db
class TestRegisterEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    def test_register_is_disabled_and_does_not_create_user(self, client):
        response = client.post(
            '/api/auth/register',
            data=json.dumps(
                {
                    'email': 'newuser@example.com',
                    'password': 'StrongPassword123!',
                    'full_name': 'New User',
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 403
        data = json.loads(response.content)
        assert data['detail'] == 'Account registration is disabled'
        assert not User.objects.filter(email='newuser@example.com').exists()


@pytest.mark.django_db
class TestLoginEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        user = User.objects.create_user(email='testuser@example.com', password='TestPassword123!')
        user.email_verified = True
        user.save()
        return user

    def test_login_success(self, client, user):
        with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
            mock_get_tokens.return_value = {
                'access': 'test_access_token',
                'refresh': 'test_refresh_token',
            }

            response = client.post(
                '/api/auth/login',
                data=json.dumps({'email': 'testuser@example.com', 'password': 'TestPassword123!'}),
                content_type='application/json',
            )

            assert response.status_code == 200
            data = json.loads(response.content)
            assert 'access' in data
            assert 'refresh' in data
            assert response.cookies['refresh_token'].value == 'test_refresh_token'
            assert response.cookies['refresh_token']['httponly'] is True

    def test_login_invalid_credentials(self, client, user):
        response = client.post(
            '/api/auth/login',
            data=json.dumps({'email': 'testuser@example.com', 'password': 'WrongPassword!'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid credentials'

    def test_login_inactive_user(self, client):
        user = User.objects.create_user(email='inactive@example.com', password='TestPassword123!')
        user.is_active = False
        user.save()

        response = client.post(
            '/api/auth/login',
            data=json.dumps({'email': 'inactive@example.com', 'password': 'TestPassword123!'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid credentials'


@pytest.mark.django_db
class TestGoogleAuthEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @override_settings(GOOGLE_CLIENT_ID='test_client_id')
    def test_google_auth_rejects_new_user(self, client):
        with patch('accounts.api.api.id_token.verify_oauth2_token') as mock_verify:
            mock_verify.return_value = {
                'email': 'googleuser@example.com',
                'sub': 'google_user_id_123',
                'name': 'Google User',
                'email_verified': True,
            }

            response = client.post(
                '/api/auth/google',
                data=json.dumps({'credential': 'fake_google_token'}),
                content_type='application/json',
            )

            assert response.status_code == 403
            data = json.loads(response.content)
            assert data['detail'] == 'Account registration is disabled'
            assert not User.objects.filter(email='googleuser@example.com').exists()

    @override_settings(GOOGLE_CLIENT_ID='test_client_id')
    def test_google_auth_existing_user(self, client):
        existing_user = User.objects.create_user(
            email='existinguser@example.com', password='password123'
        )

        with patch('accounts.api.api.id_token.verify_oauth2_token') as mock_verify:
            mock_verify.return_value = {
                'email': 'existinguser@example.com',
                'sub': 'google_user_id_456',
                'name': 'Existing User',
                'email_verified': True,
            }

            with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                mock_get_tokens.return_value = {
                    'access': 'test_access_token',
                    'refresh': 'test_refresh_token',
                }

                response = client.post(
                    '/api/auth/google',
                    data=json.dumps({'credential': 'fake_google_token'}),
                    content_type='application/json',
                )

                assert response.status_code == 200

                existing_user.refresh_from_db()
                assert existing_user.google_id == 'google_user_id_456'
                assert existing_user.oauth_provider == 'google'
                assert existing_user.email_verified is True

    @override_settings(GOOGLE_CLIENT_ID='test_client_id')
    def test_google_auth_existing_verified_user_repeat_login(self, client):
        User.objects.create_user(
            email='verifiedgoogle@example.com',
            password='password123',
            google_id='google_user_id_789',
            oauth_provider='google',
            email_verified=True,
        )

        with patch('accounts.api.api.id_token.verify_oauth2_token') as mock_verify:
            mock_verify.return_value = {
                'email': 'verifiedgoogle@example.com',
                'sub': 'google_user_id_789',
                'name': 'Verified User',
                'email_verified': True,
            }

            with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                mock_get_tokens.return_value = {
                    'access': 'test_access_token',
                    'refresh': 'test_refresh_token',
                }

                first = client.post(
                    '/api/auth/google',
                    data=json.dumps({'credential': 'fake_google_token'}),
                    content_type='application/json',
                )
                second = client.post(
                    '/api/auth/google',
                    data=json.dumps({'credential': 'fake_google_token'}),
                    content_type='application/json',
                )

        assert first.status_code == 200
        assert second.status_code == 200

    def test_google_auth_invalid_token(self, client):
        with patch('accounts.api.api.id_token.verify_oauth2_token') as mock_verify:
            mock_verify.side_effect = ValueError('Invalid token')

            response = client.post(
                '/api/auth/google',
                data=json.dumps({'credential': 'invalid_token'}),
                content_type='application/json',
            )

            assert response.status_code == 400
            data = json.loads(response.content)
            assert data['detail'] == 'Invalid Google token'


@pytest.mark.django_db
class TestGetCurrentUserEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        return User.objects.create_user(
            email='currentuser@example.com', password='password123', full_name='Current User'
        )

    def test_get_current_user_authenticated(self, client, user):
        mock_request = Mock()
        mock_request.auth = user

        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            client.force_login(user)
            response = client.get('/api/auth/me', HTTP_AUTHORIZATION='Bearer fake_token')

            assert response.status_code == 200
            data = json.loads(response.content)
            assert data['email'] == 'currentuser@example.com'
            assert data['full_name'] == 'Current User'

    def test_get_current_user_unauthenticated(self, client):
        response = client.get('/api/auth/me')
        assert response.status_code == 401

    def test_get_current_user_deleted_account_token_returns_account_deleted(self, client, user):
        access_token = get_tokens_for_user(user)['access']
        user_id = str(user.id)
        user.delete()
        AccountDeletionAuditLog.objects.create(
            user_id_text=user_id,
            event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED,
        )

        response = client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Bearer {access_token}')

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'account_deleted'


@pytest.mark.django_db
class TestVerifyEmailEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user_with_token(self):
        user = User.objects.create_user(email='unverified@example.com', password='password123')
        user.email_verification_token = 'test_verification_token'
        user.email_verification_sent_at = timezone.now()
        user.email_verified = False
        user.save()
        return user

    def test_verify_email_success(self, client, user_with_token):
        response = client.post(f'/api/auth/verify-email/{user_with_token.email_verification_token}')

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['message'] == 'Email verified successfully'

        user_with_token.refresh_from_db()
        assert user_with_token.email_verified is True
        assert user_with_token.email_verification_token is None

    def test_verify_email_invalid_token(self, client):
        response = client.post('/api/auth/verify-email/invalid_token')

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid or expired token'

    def test_verify_email_expired_token(self, client, user_with_token):
        user_with_token.email_verification_sent_at = timezone.now() - timedelta(hours=25)
        user_with_token.save()

        response = client.post(f'/api/auth/verify-email/{user_with_token.email_verification_token}')

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Token expired'


@pytest.mark.django_db
class TestPasswordResetRequestEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='resetuser@example.com', password='password123')

    def test_password_reset_request_existing_user(self, client, user):
        response = client.post(
            '/api/auth/password-reset',
            data=json.dumps({'email': 'resetuser@example.com'}),
            content_type='application/json',
        )

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['message'] == 'If the email exists, a reset link has been sent'

        user.refresh_from_db()
        assert user.password_reset_token is not None
        assert user.password_reset_sent_at is not None

    def test_password_reset_request_nonexistent_user(self, client):
        response = client.post(
            '/api/auth/password-reset',
            data=json.dumps({'email': 'nonexistent@example.com'}),
            content_type='application/json',
        )

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['message'] == 'If the email exists, a reset link has been sent'


@pytest.mark.django_db
class TestPasswordResetConfirmEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user_with_reset_token(self):
        user = User.objects.create_user(email='resetuser@example.com', password='oldpassword123')
        user.password_reset_token = 'test_reset_token'
        user.password_reset_sent_at = timezone.now()
        user.save()
        return user

    def test_password_reset_confirm_success(self, client, user_with_reset_token):
        response = client.post(
            '/api/auth/password-reset-confirm',
            data=json.dumps(
                {
                    'token': user_with_reset_token.password_reset_token,
                    'new_password': 'NewStrongPassword123!',
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['message'] == 'Password reset successfully'

        user_with_reset_token.refresh_from_db()
        assert user_with_reset_token.check_password('NewStrongPassword123!')
        assert user_with_reset_token.password_reset_token is None

    def test_password_reset_confirm_invalid_token(self, client):
        response = client.post(
            '/api/auth/password-reset-confirm',
            data=json.dumps({'token': 'invalid_token', 'new_password': 'NewStrongPassword123!'}),
            content_type='application/json',
        )

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid or expired token'

    def test_password_reset_confirm_rejects_weak_password(self, client, user_with_reset_token):
        """リセット経由でも弱いパスワード（短すぎ）は validate_password で拒否される。"""
        response = client.post(
            '/api/auth/password-reset-confirm',
            data=json.dumps(
                {
                    'token': user_with_reset_token.password_reset_token,
                    'new_password': '123',
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 400
        user_with_reset_token.refresh_from_db()
        # 弱いパスワードは設定されず、旧パスワードのまま。
        assert user_with_reset_token.check_password('oldpassword123')
        assert user_with_reset_token.password_reset_token == 'test_reset_token'

    def test_password_reset_confirm_expired_token(self, client, user_with_reset_token):
        user_with_reset_token.password_reset_sent_at = timezone.now() - timedelta(hours=2)
        user_with_reset_token.save()

        response = client.post(
            '/api/auth/password-reset-confirm',
            data=json.dumps(
                {
                    'token': user_with_reset_token.password_reset_token,
                    'new_password': 'NewStrongPassword123!',
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Token expired'


@pytest.mark.django_db
class TestChangePasswordEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        return User.objects.create_user(
            email='changepassuser@example.com', password='currentpassword123'
        )

    def test_change_password_success(self, client, user):
        mock_request = Mock()
        mock_request.auth = user

        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            client.force_login(user)
            response = client.post(
                '/api/auth/password-change',
                data=json.dumps(
                    {
                        'current_password': 'currentpassword123',
                        'new_password': 'NewStrongPassword123!',
                    }
                ),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer fake_token',
            )

            assert response.status_code == 200
            data = json.loads(response.content)
            assert data['message'] == 'パスワードを変更しました'

            user.refresh_from_db()
            assert user.check_password('NewStrongPassword123!')

    def test_change_password_incorrect_current(self, client, user):
        mock_request = Mock()
        mock_request.auth = user

        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            client.force_login(user)
            response = client.post(
                '/api/auth/password-change',
                data=json.dumps(
                    {'current_password': 'wrongpassword', 'new_password': 'NewStrongPassword123!'}
                ),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer fake_token',
            )

            assert response.status_code == 400
            data = json.loads(response.content)
            assert data['detail'] == '現在のパスワードが正しくありません'


@pytest.mark.django_db
class TestRefreshTokenEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        user = User.objects.create_user(
            email='refreshuser@example.com', password='password123', full_name='Refresh User'
        )
        user.email_verified = True
        user.save()
        return user

    def test_refresh_token_success(self, client, user):
        # First get initial tokens
        initial_tokens = get_tokens_for_user(user)

        # Send refresh token in request body
        response = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': initial_tokens['refresh']}),
            content_type='application/json',
        )

        assert response.status_code == 200
        data = json.loads(response.content)
        assert 'access' in data
        assert 'refresh' in data
        assert 'user' in data
        assert data['user']['email'] == 'refreshuser@example.com'
        assert data['user']['full_name'] == 'Refresh User'
        assert response.cookies['refresh_token'].value == data['refresh']

    def test_refresh_token_success_from_cookie(self, client, user):
        initial_tokens = get_tokens_for_user(user)
        client.cookies['refresh_token'] = initial_tokens['refresh']

        response = client.post('/api/auth/refresh', data={}, content_type='application/json')

        assert response.status_code == 200
        data = json.loads(response.content)
        assert 'access' in data
        assert 'refresh' in data
        assert response.cookies['refresh_token'].value == data['refresh']

    def test_refresh_token_invalid(self, client):
        response = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': 'invalid_refresh_token'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert 'Invalid refresh token' in data['detail']

    def test_refresh_token_deleted_account_returns_account_deleted(self, client, user):
        refresh_token = get_tokens_for_user(user)['refresh']
        user_id = str(user.id)
        user.delete()
        AccountDeletionAuditLog.objects.create(
            user_id_text=user_id,
            event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED,
        )

        response = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': refresh_token}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'account_deleted'

    def test_refresh_token_missing_user_without_purge_log_returns_invalid_refresh(
        self, client, user
    ):
        refresh_token = get_tokens_for_user(user)['refresh']
        user.delete()

        response = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': refresh_token}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert 'Invalid refresh token' in data['detail']

    def test_refresh_token_missing(self, client):
        response = client.post(
            '/api/auth/refresh', data=json.dumps({}), content_type='application/json'
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'No refresh token'

    def test_refresh_rotates_and_blacklists_old_token(self, client, user):
        """リフレッシュ時に旧トークンを失効させ、同じ refresh の再利用を拒否する。"""
        initial = get_tokens_for_user(user)

        first = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': initial['refresh']}),
            content_type='application/json',
        )
        assert first.status_code == 200

        # 同じ（ローテーション済みの）refresh を再度使うと 401 になる。
        replay = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': initial['refresh']}),
            content_type='application/json',
        )
        assert replay.status_code == 401

    def test_logout_blacklists_refresh_token(self, client, user):
        """ログアウトで refresh を失効させ、以後のリフレッシュを拒否する。"""
        tokens = get_tokens_for_user(user)

        logout_response = client.post(
            '/api/auth/logout',
            data=json.dumps({'refresh': tokens['refresh']}),
            content_type='application/json',
        )
        assert logout_response.status_code == 200
        assert logout_response.cookies['refresh_token'].value == ''

        after = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': tokens['refresh']}),
            content_type='application/json',
        )
        assert after.status_code == 401

    def test_logout_is_idempotent_for_invalid_token(self, client):
        """無効・失効済みトークンでのログアウトも 200 を返す（冪等）。"""
        response = client.post(
            '/api/auth/logout',
            data=json.dumps({'refresh': 'not_a_real_token'}),
            content_type='application/json',
        )
        assert response.status_code == 200

    def test_logout_accepts_refresh_cookie(self, client, user):
        tokens = get_tokens_for_user(user)
        client.cookies['refresh_token'] = tokens['refresh']

        logout_response = client.post('/api/auth/logout', data={}, content_type='application/json')

        assert logout_response.status_code == 200
        assert logout_response.cookies['refresh_token'].value == ''

        after = client.post(
            '/api/auth/refresh',
            data=json.dumps({'refresh': tokens['refresh']}),
            content_type='application/json',
        )
        assert after.status_code == 401


@pytest.mark.django_db
class TestGoogleLoginEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_login_success(self, client):
        response = client.get('/api/auth/google/login')

        assert response.status_code == 200
        data = json.loads(response.content)
        assert 'auth_url' in data
        assert 'accounts.google.com/o/oauth2/v2/auth' in data['auth_url']
        assert 'client_id=test_client_id' in data['auth_url']
        assert (
            'redirect_uri=http%3A%2F%2Flocalhost%3A5173%2Fauth%2Fgoogle%2Fcallback'
            in data['auth_url']
        )

    @override_settings(GOOGLE_CLIENT_ID='test_client_id')
    def test_google_login_binds_state_to_browser_cookie(self, client):
        """発行した state を、Callback への POST にだけ付く httpOnly・Lax の Cookie に入れる。"""
        response = client.get('/api/auth/google/login')

        state = json.loads(response.content)['state']
        cookie = response.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME]
        assert cookie.value == state
        assert cookie['httponly'] is True
        assert cookie['samesite'] == 'Lax'
        assert cookie['path'] == GOOGLE_OAUTH_STATE_COOKIE_PATH
        assert cookie['max-age'] == 600
        assert not cookie['secure']
        assert cache.get(f'{GOOGLE_OAUTH_STATE_PREFIX}{state}') is True

    @override_settings(GOOGLE_CLIENT_ID='test_client_id', ENV='PROD')
    def test_google_login_state_cookie_is_secure_in_prod(self, client):
        response = client.get('/api/auth/google/login')

        assert response.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME]['secure'] is True

    @override_settings(GOOGLE_CLIENT_ID='')
    def test_google_login_not_configured(self, client):
        response = client.get('/api/auth/google/login')

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data['error'] == 'Google OAuth not configured'


@pytest.mark.django_db
class TestGoogleCallbackEndpoint:
    @pytest.fixture
    def client(self):
        return Client()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_missing_state(self, client):
        """state 無しのコールバックは CSRF 対策で 400 になり、コード交換に到達しない。"""
        with patch('accounts.api.api.requests.post') as mock_post:
            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'fake_auth_code'}),
                content_type='application/json',
            )

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid or expired OAuth state'
        mock_post.assert_not_called()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_unknown_state(self, client):
        """未発行・使用済みの state は拒否される。"""
        response = client.post(
            '/api/auth/google/callback',
            data=json.dumps({'code': 'fake_auth_code', 'state': 'never-issued'}),
            content_type='application/json',
        )

        assert response.status_code == 400
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid or expired OAuth state'

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_accepts_state_bound_to_this_browser(self, client, valid_state):
        """/google/login で Cookie を受け取ったブラウザからの Callback は成功し、Cookie を消す。"""
        User.objects.create_user(
            email='statebinding@example.com',
            password='password123',
            email_verified=False,
        )
        post_patch, get_patch = _patch_google_code_exchange()

        with post_patch, get_patch:
            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'victim_code', 'state': valid_state}),
                content_type='application/json',
            )

        assert response.status_code == 200
        cleared = response.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME]
        assert cleared.value == ''
        assert cleared['max-age'] == 0
        assert cleared['path'] == GOOGLE_OAUTH_STATE_COOKIE_PATH
        assert cache.get(f'{GOOGLE_OAUTH_STATE_PREFIX}{valid_state}') is None

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_state_without_cookie(self, client):
        """ログイン CSRF: 攻撃者の code と state を Cookie の無いブラウザに踏ませても通らない。"""
        attacker_state = json.loads(Client().get('/api/auth/google/login').content)['state']

        with patch('accounts.api.api.requests.post') as mock_post:
            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'attacker_code', 'state': attacker_state}),
                content_type='application/json',
            )

        assert response.status_code == 400
        assert json.loads(response.content)['detail'] == 'Invalid or expired OAuth state'
        mock_post.assert_not_called()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_state_from_another_flow(self, client, valid_state):
        """自分のフローの Cookie があっても別フローの state は通らず、自分の state は残る。"""
        attacker_state = json.loads(Client().get('/api/auth/google/login').content)['state']

        with patch('accounts.api.api.requests.post') as mock_post:
            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'attacker_code', 'state': attacker_state}),
                content_type='application/json',
            )

        assert response.status_code == 400
        assert json.loads(response.content)['detail'] == 'Invalid or expired OAuth state'
        mock_post.assert_not_called()
        assert cache.get(f'{GOOGLE_OAUTH_STATE_PREFIX}{valid_state}') is True

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_replayed_state(self, client, valid_state):
        """使用済みの state は、Cookie を付け直して送り直しても通らない。"""
        User.objects.create_user(
            email='statebinding@example.com',
            password='password123',
            email_verified=False,
        )
        post_patch, get_patch = _patch_google_code_exchange()
        with post_patch, get_patch:
            first = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'victim_code', 'state': valid_state}),
                content_type='application/json',
            )
        assert first.status_code == 200

        client.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME] = valid_state
        with patch('accounts.api.api.requests.post') as mock_post:
            replay = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'victim_code', 'state': valid_state}),
                content_type='application/json',
            )

        assert replay.status_code == 400
        assert json.loads(replay.content)['detail'] == 'Invalid or expired OAuth state'
        mock_post.assert_not_called()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_state_is_single_use(self, client, valid_state):
        """同じ state を二度使うと 2 回目は拒否される（単回使用）。"""
        User.objects.create_user(
            email='singleuse@example.com',
            password='password123',
            email_verified=True,
        )
        with patch('accounts.api.api.requests.post') as mock_post:
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()
            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_single_use',
                'email': 'singleuse@example.com',
                'name': 'Single Use',
                'verified_email': True,
            }
            mock_userinfo_response.raise_for_status = Mock()
            mock_post.return_value = mock_token_response

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_get.return_value = mock_userinfo_response

                first = client.post(
                    '/api/auth/google/callback',
                    data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                    content_type='application/json',
                )
                assert first.status_code == 200

                second = client.post(
                    '/api/auth/google/callback',
                    data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                    content_type='application/json',
                )
                assert second.status_code == 400

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_rejects_new_user(self, client, valid_state):
        with patch('accounts.api.api.requests.post') as mock_post:
            # Mock token exchange response
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'refresh_token': 'google_refresh_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()

            # Mock user info response
            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_123',
                'email': 'newgoogleuser@example.com',
                'name': 'New Google User',
                'verified_email': True,
            }
            mock_userinfo_response.raise_for_status = Mock()

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_post.return_value = mock_token_response
                mock_get.return_value = mock_userinfo_response

                response = client.post(
                    '/api/auth/google/callback',
                    data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                    content_type='application/json',
                )

                assert response.status_code == 403
                data = json.loads(response.content)
                assert data['detail'] == 'Account registration is disabled'
                assert not User.objects.filter(email='newgoogleuser@example.com').exists()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_existing_user(self, client, valid_state):
        # Create existing user
        existing_user = User.objects.create_user(
            email='existinggoogleuser@example.com', password='password123'
        )

        with patch('accounts.api.api.requests.post') as mock_post:
            # Mock token exchange response
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'refresh_token': 'google_refresh_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()

            # Mock user info response
            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_456',
                'email': 'existinggoogleuser@example.com',
                'name': 'Existing Google User',
                'verified_email': True,
            }
            mock_userinfo_response.raise_for_status = Mock()

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_post.return_value = mock_token_response
                mock_get.return_value = mock_userinfo_response

                with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                    mock_get_tokens.return_value = {
                        'access': 'jwt_access_token',
                        'refresh': 'jwt_refresh_token',
                    }

                    response = client.post(
                        '/api/auth/google/callback',
                        data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                        content_type='application/json',
                    )

                    assert response.status_code == 200

                    # Verify user was updated
                    existing_user.refresh_from_db()
                    assert existing_user.google_id == 'google_456'
                    assert existing_user.oauth_provider == 'google'
                    assert existing_user.email_verified is True

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_existing_google_id_updates_last_login(self, client, valid_state):
        """既存 Google ID ユーザーは email 表記が変わっても既存行でログインできる。"""

        existing_user = User.objects.create_user(
            email='old-google-email@example.com',
            password='password123',
            google_id='google_existing_123',
            oauth_provider='google',
            email_verified=True,
        )
        with patch('accounts.api.api.requests.post') as mock_post:
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'refresh_token': 'google_refresh_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()

            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_existing_123',
                'email': 'new-google-email@example.com',
                'name': 'Existing Google User',
                'verified_email': True,
            }
            mock_userinfo_response.raise_for_status = Mock()

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_post.return_value = mock_token_response
                mock_get.return_value = mock_userinfo_response

                with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                    mock_get_tokens.return_value = {
                        'access': 'jwt_access_token',
                        'refresh': 'jwt_refresh_token',
                    }

                    response = client.post(
                        '/api/auth/google/callback',
                        data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                        content_type='application/json',
                    )

        assert response.status_code == 200
        assert User.objects.filter(email='new-google-email@example.com').exists() is False

        existing_user.refresh_from_db()
        assert existing_user.email == 'old-google-email@example.com'
        assert existing_user.google_id == 'google_existing_123'
        assert existing_user.last_login is not None

    def test_google_callback_auth_error(self, client, valid_state):
        with patch('accounts.api.api.requests.post') as mock_post:
            mock_post.side_effect = requests.RequestException('Network error')

            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                content_type='application/json',
            )

            assert response.status_code == 400
            data = json.loads(response.content)
            assert 'Failed to complete Google authentication' in data['detail']


@pytest.mark.django_db
class TestEmailVerificationEdgeCases:
    @pytest.fixture
    def client(self):
        return Client()

    def test_register_rejects_even_invalid_payloads(self, client):
        response = client.post(
            '/api/auth/register',
            data=json.dumps(
                {
                    'email': 'invalid-email',
                    'password': 'StrongPassword123!',
                    'full_name': 'Test User',
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 403
        assert not User.objects.exists()

    def test_login_unverified_email(self, client):
        user = User.objects.create_user(email='unverified@example.com', password='TestPassword123!')
        user.email_verified = False
        user.save()

        response = client.post(
            '/api/auth/login',
            data=json.dumps({'email': 'unverified@example.com', 'password': 'TestPassword123!'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'Please verify your email before logging in'

    def test_login_non_existent_user(self, client):
        """Test login with non-existent user to cover line 105"""
        response = client.post(
            '/api/auth/login',
            data=json.dumps({'email': 'nonexistent@example.com', 'password': 'TestPassword123!'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        data = json.loads(response.content)
        assert data['detail'] == 'Invalid credentials'


@pytest.mark.django_db
class TestUserProfileUpdate:
    @pytest.fixture
    def client(self):
        return Client()

    @pytest.fixture
    def user(self):
        user = User.objects.create_user(
            email='profileuser@example.com', password='password123', full_name='Profile User'
        )
        user.email_verified = True
        user.save()
        return user

    def test_get_profile_with_avatar(self, client, user):
        # Mock avatar
        with patch.object(user, 'avatar') as mock_avatar:
            mock_avatar.url = 'https://example.com/avatar.jpg'

            with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
                mock_auth.return_value = user

                client.force_login(user)
                response = client.get('/api/auth/me', HTTP_AUTHORIZATION='Bearer fake_token')

                assert response.status_code == 200
                data = json.loads(response.content)
                assert data['avatar'] == 'https://example.com/avatar.jpg'


@pytest.mark.django_db
class TestGoogleOAuthEdgeCases:
    @pytest.fixture
    def client(self):
        return Client()

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_user_exists_by_google_id(self, client, valid_state):
        # Create user with Google ID
        existing_user = User.objects.create_user(
            email='googleuser@example.com',
            password='password123',
            google_id='google_789',
            oauth_provider='google',
            email_verified=True,
        )

        with patch('accounts.api.api.requests.post') as mock_post:
            # Mock token exchange response
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'refresh_token': 'google_refresh_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()

            # Mock user info response with same Google ID but different email
            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_789',
                'email': 'newemail@example.com',
                'name': 'Updated Google User',
                'verified_email': True,
            }
            mock_userinfo_response.raise_for_status = Mock()

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_post.return_value = mock_token_response
                mock_get.return_value = mock_userinfo_response

                with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                    mock_get_tokens.return_value = {
                        'access': 'jwt_access_token',
                        'refresh': 'jwt_refresh_token',
                    }

                    response = client.post(
                        '/api/auth/google/callback',
                        data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                        content_type='application/json',
                    )

                    assert response.status_code == 200

                    # Verify user email was not changed (security feature)
                    existing_user.refresh_from_db()
                    assert (
                        existing_user.email == 'googleuser@example.com'
                    )  # Email should not change
                    assert existing_user.google_id == 'google_789'


@pytest.mark.django_db
class TestAdditionalCoverage:
    """Additional tests to improve code coverage"""

    @pytest.fixture
    def client(self):
        return Client()

    def test_password_reset_with_email_send_failure(self, client):
        """Test password reset when email sending fails"""
        user = User.objects.create_user(email='resetemailfail@example.com', password='password123')

        with patch('accounts.api.api.send_mail') as mock_send_mail:
            mock_send_mail.side_effect = Exception('Email service error')

            response = client.post(
                '/api/auth/password-reset',
                data=json.dumps({'email': 'resetemailfail@example.com'}),
                content_type='application/json',
            )

            # Password reset request should still succeed
            assert response.status_code == 200
            data = json.loads(response.content)
            assert data['message'] == 'If the email exists, a reset link has been sent'

            # Token should still be generated
            user.refresh_from_db()
            assert user.password_reset_token is not None

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_general_exception(self, client, valid_state):
        """Test Google OAuth callback with general exception"""
        with patch('accounts.api.api.requests.post') as mock_post:
            mock_post.side_effect = Exception('Unexpected error')

            response = client.post(
                '/api/auth/google/callback',
                data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                content_type='application/json',
            )

            assert response.status_code == 400
            data = json.loads(response.content)
            assert 'Authentication error' in data['detail']

    @override_settings(
        GOOGLE_CLIENT_ID='test_client_id',
        GOOGLE_CLIENT_SECRET='test_client_secret',
        GOOGLE_REDIRECT_URI='http://localhost:5173/auth/google/callback',
    )
    def test_google_callback_updates_unverified_user(self, client, valid_state):
        """Test Google OAuth callback updates email_verified for existing user"""
        # Create user with Google ID but unverified email
        existing_user = User.objects.create_user(
            email='unverifiedgoogle@example.com',
            password='password123',
            google_id='google_unverified_123',
            oauth_provider='google',
            email_verified=False,  # Not verified yet
        )

        with patch('accounts.api.api.requests.post') as mock_post:
            # Mock token exchange response
            mock_token_response = Mock()
            mock_token_response.json.return_value = {
                'access_token': 'google_access_token',
                'refresh_token': 'google_refresh_token',
                'token_type': 'Bearer',
            }
            mock_token_response.raise_for_status = Mock()

            # Mock user info response with verified email
            mock_userinfo_response = Mock()
            mock_userinfo_response.json.return_value = {
                'id': 'google_unverified_123',
                'email': 'unverifiedgoogle@example.com',
                'name': 'Now Verified User',
                'verified_email': True,  # Google says email is verified
            }
            mock_userinfo_response.raise_for_status = Mock()

            with patch('accounts.api.api.requests.get') as mock_get:
                mock_post.return_value = mock_token_response
                mock_get.return_value = mock_userinfo_response

                with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
                    mock_get_tokens.return_value = {
                        'access': 'jwt_access_token',
                        'refresh': 'jwt_refresh_token',
                    }

                    response = client.post(
                        '/api/auth/google/callback',
                        data=json.dumps({'code': 'fake_auth_code', 'state': valid_state}),
                        content_type='application/json',
                    )

                    assert response.status_code == 200

                    # Verify user's email_verified was updated
                    existing_user.refresh_from_db()
                    assert existing_user.email_verified is True


@pytest.mark.django_db
class TestMFALoginEndpoint:
    @pytest.fixture
    def client(self):
        return TestClient(router)

    @pytest.fixture
    def user_with_mfa(self):
        user = User.objects.create_user(
            email='mfauser@example.com', password='password123', email_verified=True
        )

        secret = pyotp.random_base32()
        mfa_settings = MFASettings(user=user, is_enabled=True)
        mfa_settings.set_encrypted_secret(secret)
        mfa_settings.save()
        # バックアップコードを生成（ハッシュ化される）
        plain_backup_codes = mfa_settings.generate_backup_codes()
        # テスト用に最初の平文コードを保存
        user._test_backup_code = plain_backup_codes[0]

        return user

    @pytest.fixture
    def cache_data(self, user_with_mfa):
        temp_token = secrets.token_urlsafe(32)
        set_mfa_temp_cache_data(
            temp_token,
            {'user_id': str(user_with_mfa.id), 'attempts': 0},
            timeout=300,
        )

        return temp_token

    def test_mfa_login_success_with_totp(self, client, user_with_mfa, cache_data):
        """Test successful MFA login with TOTP code"""
        # Generate valid TOTP code
        secret = user_with_mfa.mfa_settings.get_decrypted_secret()
        totp = pyotp.TOTP(secret)
        valid_code = totp.now()

        with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
            mock_get_tokens.return_value = {
                'access': 'mfa_access_token',
                'refresh': 'mfa_refresh_token',
            }

            response = client.post(
                '/mfa-login',
                data=json.dumps({'temp_token': cache_data, 'code': valid_code}),
                content_type='application/json',
            )

            assert response.status_code == 200
            data = json.loads(response.content)
            assert 'access' in data
            assert 'refresh' in data
            assert data['access'] == 'mfa_access_token'
            assert data['refresh'] == 'mfa_refresh_token'

    def test_mfa_login_success_with_backup_code(self, client, user_with_mfa, cache_data):
        """Test successful MFA login with backup code"""
        with patch('accounts.api.api.get_tokens_for_user') as mock_get_tokens:
            mock_get_tokens.return_value = {
                'access': 'backup_access_token',
                'refresh': 'backup_refresh_token',
            }

            response = client.post(
                '/mfa-login',
                data=json.dumps(
                    {
                        'temp_token': cache_data,
                        'code': user_with_mfa._test_backup_code,  # Use saved plain backup code
                    }
                ),
                content_type='application/json',
            )

            assert response.status_code == 200
            data = json.loads(response.content)
            assert 'access' in data
            assert 'refresh' in data

            # Verify backup code was consumed
            user_with_mfa.mfa_settings.refresh_from_db()
            assert 'ABC123DEF' not in user_with_mfa.mfa_settings.backup_codes

    def test_mfa_login_invalid_temp_token(self, client, user_with_mfa):
        """Test MFA login with invalid temp token"""
        response = client.post(
            '/mfa-login',
            data=json.dumps({'temp_token': 'invalid_token', 'code': '123456'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        assert 'Invalid or expired token' in response.json()['detail']

    def test_mfa_login_invalid_code(self, client, user_with_mfa, cache_data):
        """Test MFA login with invalid code"""
        response = client.post(
            '/mfa-login',
            data=json.dumps(
                {
                    'temp_token': cache_data,
                    'code': '999999',  # Invalid code
                }
            ),
            content_type='application/json',
        )

        assert response.status_code == 401
        assert 'Invalid verification code' in response.json()['detail']

    def test_mfa_login_too_many_attempts(self, client, user_with_mfa):
        """Test MFA login blocks after too many attempts"""
        # Set up cache with 3 attempts already made
        temp_token = secrets.token_urlsafe(32)
        set_mfa_temp_cache_data(
            temp_token,
            {
                'user_id': str(user_with_mfa.id),
                'attempts': 3,  # Already at limit
            },
            timeout=300,
        )

        response = client.post(
            '/mfa-login',
            data=json.dumps({'temp_token': temp_token, 'code': '123456'}),
            content_type='application/json',
        )

        assert response.status_code == 401
        assert 'Too many attempts' in response.json()['detail']
