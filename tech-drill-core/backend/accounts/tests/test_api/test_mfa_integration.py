"""MFA 認証フローの統合動作を検証する。"""

import pyotp
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from ninja.testing import TestClient

from accounts.api.api import router as auth_router
from accounts.api.mfa_api import router as mfa_router
from accounts.auth import get_tokens_for_user
from accounts.mfa_temp_tokens import delete_mfa_temp_cache_data
from accounts.models import MFASettings

User = get_user_model()
auth_client = TestClient(auth_router)
mfa_client = TestClient(mfa_router)


@pytest.fixture
def verified_user():
    """メール認証済みユーザー"""
    return User.objects.create_user(
        email='test@example.com', password='testpassword123', email_verified=True
    )


@pytest.fixture
def user_with_mfa_setup(verified_user):
    """MFA設定済み（未有効化）ユーザー"""
    secret = pyotp.random_base32()
    mfa_settings = MFASettings(user=verified_user, is_enabled=False)
    mfa_settings.set_encrypted_secret(secret)
    mfa_settings.save()
    plain_backup_codes = mfa_settings.generate_backup_codes()
    mfa_settings._plain_backup_codes = plain_backup_codes  # テスト用に平文を保持
    return verified_user, mfa_settings


@pytest.fixture
def user_with_mfa_enabled(verified_user):
    """MFA有効化済みユーザー"""
    secret = pyotp.random_base32()
    mfa_settings = MFASettings(user=verified_user, is_enabled=True)
    mfa_settings.set_encrypted_secret(secret)
    mfa_settings.save()
    plain_backup_codes = mfa_settings.generate_backup_codes()
    mfa_settings._plain_backup_codes = plain_backup_codes  # テスト用に平文を保持
    return verified_user, mfa_settings


@pytest.mark.django_db
class TestMFALoginFlow:
    """MFAを使った完全なログインフローのテスト"""

    def test_normal_user_login_no_mfa(self, verified_user):
        """MFA未設定ユーザーの通常ログイン"""
        response = auth_client.post(
            '/login', json={'email': verified_user.email, 'password': 'testpassword123'}
        )

        assert response.status_code == 200
        assert 'access' in response.json()
        assert 'refresh' in response.json()
        assert 'user' in response.json()

    def test_mfa_user_login_two_step(self, user_with_mfa_enabled):
        """MFA有効ユーザーの2段階ログイン"""
        user, mfa_settings = user_with_mfa_enabled

        # ステップ1: 通常のログイン（MFA必要のレスポンス）
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )

        assert login_response.status_code == 202
        data = login_response.json()
        assert data['requires_mfa'] is True
        assert 'temp_token' in data
        assert data['message'] == 'Please enter your 2FA code'

        # ステップ2: MFA認証
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        code = totp.now()

        mfa_response = auth_client.post(
            '/mfa-login', json={'temp_token': data['temp_token'], 'code': code}
        )

        assert mfa_response.status_code == 200
        mfa_data = mfa_response.json()
        assert 'access' in mfa_data
        assert 'refresh' in mfa_data
        # Note: user field is optional in MFA login response

    def test_mfa_user_login_with_backup_code(self, user_with_mfa_enabled):
        """バックアップコードを使ったログイン"""
        user, mfa_settings = user_with_mfa_enabled
        backup_code = mfa_settings._plain_backup_codes[0]

        # ステップ1: 通常のログイン
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # ステップ2: バックアップコードで認証
        mfa_response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': backup_code}
        )

        assert mfa_response.status_code == 200
        response_data = mfa_response.json()
        assert 'access' in response_data
        assert 'refresh' in response_data
        # Note: warning field might not be included in schema response

        # バックアップコードが消費されていることを確認
        mfa_settings.refresh_from_db()
        assert backup_code not in mfa_settings.backup_codes

    def test_mfa_setup_disabled_user_login(self, user_with_mfa_setup):
        """MFA設定済みだが未有効化ユーザーのログイン"""
        user, mfa_settings = user_with_mfa_setup

        # MFA設定はあるが未有効化なので通常ログイン
        response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )

        assert response.status_code == 200
        assert 'access' in response.json()

    def test_wrong_password_with_mfa_user(self, user_with_mfa_enabled):
        """MFAユーザーの間違ったパスワードでのログイン試行"""
        user, _ = user_with_mfa_enabled

        response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'wrongpassword'}
        )

        assert response.status_code == 401
        assert 'Invalid credentials' in response.json()['detail']

    def test_unverified_email_with_mfa_user(self):
        """メール未認証のMFAユーザーのログイン試行"""
        user = User.objects.create_user(
            email='unverified@example.com', password='testpassword123', email_verified=False
        )
        secret = pyotp.random_base32()
        mfa = MFASettings(user=user, is_enabled=True)
        mfa.set_encrypted_secret(secret)
        mfa.save()

        response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )

        assert response.status_code == 401
        assert 'verify your email' in response.json()['detail']


@pytest.mark.django_db
class TestMFASetupFlow:
    """MFA設定の完全なフローテスト"""

    def test_complete_mfa_setup_flow(self, verified_user):
        """MFA設定から有効化までの完全フロー"""
        # 認証トークン取得
        tokens = get_tokens_for_user(verified_user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        # 1. 初期状態確認
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['enabled'] is False

        # 2. MFAセットアップ
        setup_response = mfa_client.post('/setup', headers=headers)
        assert setup_response.status_code == 200

        setup_data = setup_response.json()
        secret = setup_data['secret']
        backup_codes = setup_data['backup_codes']
        assert len(backup_codes) == 8
        assert setup_data['qr_code'].startswith('data:image/png;base64,')

        # 3. セットアップ後のステータス確認（まだ無効）
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['enabled'] is False

        # 4. MFA有効化
        totp = pyotp.TOTP(secret)
        verify_response = mfa_client.post('/verify', json={'code': totp.now()}, headers=headers)
        assert verify_response.status_code == 200

        # 5. 有効化後のステータス確認
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['enabled'] is True
        assert status_response.json()['backup_codes_remaining'] == 8

        # 6. MFA必須ログインの確認
        login_response = auth_client.post(
            '/login', json={'email': verified_user.email, 'password': 'testpassword123'}
        )
        assert login_response.status_code == 202
        assert login_response.json()['requires_mfa'] is True

    def test_mfa_setup_twice_replaces_previous(self, verified_user):
        """MFA設定を2回実行すると前の設定が置き換えられる"""
        tokens = get_tokens_for_user(verified_user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        # 1回目のセットアップ
        setup1_response = mfa_client.post('/setup', headers=headers)
        secret1 = setup1_response.json()['secret']

        # 2回目のセットアップ
        setup2_response = mfa_client.post('/setup', headers=headers)
        secret2 = setup2_response.json()['secret']

        # 異なるシークレットが生成される
        assert secret1 != secret2

        # MFA設定は1つだけ存在
        assert MFASettings.objects.filter(user=verified_user).count() == 1

        # 新しいシークレットが保存されている（暗号化されているので復号化して確認）
        mfa_settings = MFASettings.objects.get(user=verified_user)
        assert mfa_settings.get_decrypted_secret() == secret2


@pytest.mark.django_db
class TestMFAErrorCases:
    """MFAのエラーケーステスト"""

    def test_mfa_login_invalid_temp_token(self):
        """無効な一時トークンでのMFA認証"""
        response = auth_client.post(
            '/mfa-login', json={'temp_token': 'invalid_token', 'code': '123456'}
        )

        assert response.status_code == 401
        assert 'Invalid or expired token' in response.json()['detail']

    def test_mfa_login_expired_temp_token(self, user_with_mfa_enabled):
        """期限切れ一時トークンでのMFA認証"""
        user, mfa_settings = user_with_mfa_enabled

        # 通常ログインで一時トークン取得
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # キャッシュから一時トークンを削除（期限切れをシミュレート）
        delete_mfa_temp_cache_data(temp_token)

        # MFA認証を試行
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': totp.now()}
        )

        assert response.status_code == 401
        assert 'Invalid or expired token' in response.json()['detail']

    def test_mfa_login_attempt_limit(self, user_with_mfa_enabled):
        """MFA認証の試行回数制限"""
        user, mfa_settings = user_with_mfa_enabled

        # 通常ログインで一時トークン取得
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # 3回間違ったコードで試行してブロックされることを確認
        for i in range(3):
            response = auth_client.post(
                '/mfa-login',
                json={
                    'temp_token': temp_token,
                    'code': '000000',  # 間違ったコード
                },
            )
            assert response.status_code == 401

        # 4回目の試行で試行回数制限エラーが出ることを確認
        response = auth_client.post('/mfa-login', json={'temp_token': temp_token, 'code': '000000'})
        assert response.status_code == 401
        assert 'Too many attempts' in response.json()['detail']

    def test_mfa_verify_without_setup(self, verified_user):
        """MFA設定なしでの有効化試行"""
        tokens = get_tokens_for_user(verified_user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        response = mfa_client.post('/verify', json={'code': '123456'}, headers=headers)

        assert response.status_code == 400
        assert 'MFA setup not found' in response.json()['detail']

    def test_mfa_disable_without_setup(self, verified_user):
        """MFA設定なしでの無効化試行"""
        tokens = get_tokens_for_user(verified_user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        response = mfa_client.post('/disable', json={'code': '123456'}, headers=headers)

        assert response.status_code == 400
        assert 'MFA not enabled' in response.json()['detail']


@pytest.mark.django_db
class TestMFABackupCodes:
    """バックアップコードの詳細テスト"""

    def test_backup_code_consumption_tracking(self, user_with_mfa_enabled):
        """バックアップコードの消費追跡"""
        user, mfa_settings = user_with_mfa_enabled
        tokens = get_tokens_for_user(user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        initial_count = len(mfa_settings.backup_codes)

        # ステータス確認
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['backup_codes_remaining'] == initial_count

        # バックアップコードでログイン
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        backup_code = mfa_settings._plain_backup_codes[0]
        mfa_response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': backup_code}
        )
        assert mfa_response.status_code == 200

        # ステータス確認（1つ減っている）
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['backup_codes_remaining'] == initial_count - 1

    def test_backup_code_regeneration(self, user_with_mfa_enabled):
        """バックアップコード再生成"""
        user, mfa_settings = user_with_mfa_enabled
        tokens = get_tokens_for_user(user)
        headers = {'Authorization': f'Bearer {tokens["access"]}'}

        old_codes = mfa_settings.backup_codes.copy()

        # TOTP認証で再生成
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        response = mfa_client.post(
            '/regenerate-backup-codes', json={'code': totp.now()}, headers=headers
        )

        assert response.status_code == 200
        new_codes = response.json()['backup_codes']

        # 新しいコードが生成されている
        assert len(new_codes) == 8
        assert new_codes != old_codes

        # ステータス確認（リセットされている）
        status_response = mfa_client.get('/status', headers=headers)
        assert status_response.json()['backup_codes_remaining'] == 8


# テスト後のクリーンアップ
@pytest.fixture(autouse=True)
def cleanup_cache():
    yield
    cache.clear()
