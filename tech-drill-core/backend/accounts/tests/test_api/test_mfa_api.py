"""MFA API エンドポイントの基本挙動を検証する。"""

import pyotp
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from ninja.testing import TestClient

from accounts.api.api import router as auth_router
from accounts.api.mfa_api import router
from accounts.auth import get_tokens_for_user
from accounts.models import MFASettings

User = get_user_model()
client = TestClient(router)
auth_client = TestClient(auth_router)


@pytest.fixture
def authenticated_user():
    """認証済みユーザーのフィクスチャ"""
    user = User.objects.create_user(
        email='test@example.com', password='testpassword123', email_verified=True
    )
    return user


@pytest.fixture
def auth_headers(authenticated_user):
    """認証ヘッダーのフィクスチャ"""
    # JWTトークンの生成
    tokens = get_tokens_for_user(authenticated_user)
    return {'Authorization': f'Bearer {tokens["access"]}'}


@pytest.fixture
def user_with_mfa(authenticated_user):
    """MFA設定済みユーザーのフィクスチャ"""
    secret = pyotp.random_base32()
    mfa_settings = MFASettings(user=authenticated_user, is_enabled=True)
    mfa_settings.set_encrypted_secret(secret)
    mfa_settings.save()
    # バックアップコード生成（平文を保存）
    plain_backup_codes = mfa_settings.generate_backup_codes()
    mfa_settings._plain_backup_codes = plain_backup_codes  # テスト用に平文を保持
    return authenticated_user, mfa_settings


@pytest.mark.django_db
class TestMFASetupAPI:
    def test_setup_mfa_success(self, authenticated_user, auth_headers):
        response = client.post('/setup', headers=auth_headers)

        assert response.status_code == 200
        assert 'qr_code' in response.json()
        assert 'secret' in response.json()
        assert 'backup_codes' in response.json()

        # QRコードの形式確認
        qr_code = response.json()['qr_code']
        assert qr_code.startswith('data:image/png;base64,')

        # シークレットキーの形式確認
        secret = response.json()['secret']
        assert len(secret) == 32
        assert secret.isupper()

        # バックアップコードの確認
        backup_codes = response.json()['backup_codes']
        assert len(backup_codes) == 8
        for code in backup_codes:
            assert len(code) == 9
            assert code[4] == '-'

        # MFASettings が作成されているか確認
        assert MFASettings.objects.filter(user=authenticated_user).exists()
        mfa_settings = authenticated_user.mfa_settings
        assert mfa_settings.is_enabled is False  # まだ有効化されていない

    def test_setup_mfa_replaces_existing(self, user_with_mfa, auth_headers):
        user, old_mfa = user_with_mfa
        old_secret = old_mfa.secret_key

        response = client.post('/setup', headers=auth_headers)

        assert response.status_code == 200

        # 新しいMFA設定が作成されている
        new_mfa = MFASettings.objects.get(user=user)
        assert new_mfa.secret_key != old_secret
        assert new_mfa.is_enabled is False  # リセットされている

    def test_setup_mfa_unauthenticated(self):
        response = client.post('/setup')
        assert response.status_code == 401


@pytest.mark.django_db
class TestMFAVerifyAPI:
    def test_verify_mfa_success(self, authenticated_user, auth_headers):
        # まずセットアップ
        setup_response = client.post('/setup', headers=auth_headers)
        secret = setup_response.json()['secret']

        # 正しいTOTPコードを生成
        totp = pyotp.TOTP(secret)
        code = totp.now()

        # 検証
        response = client.post('/verify', json={'code': code}, headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['success'] is True
        assert response.json()['message'] == 'MFA has been enabled successfully'

        # MFAが有効化されているか確認
        mfa_settings = authenticated_user.mfa_settings
        assert mfa_settings.is_enabled is True

    def test_verify_mfa_invalid_code(self, authenticated_user, auth_headers):
        # セットアップ
        client.post('/setup', headers=auth_headers)

        # 無効なコードで検証
        response = client.post('/verify', json={'code': '999999'}, headers=auth_headers)

        assert response.status_code == 400
        assert 'Invalid code' in response.json()['detail']

    def test_verify_mfa_no_setup(self, authenticated_user, auth_headers):
        # セットアップなしで検証
        response = client.post('/verify', json={'code': '123456'}, headers=auth_headers)

        assert response.status_code == 400
        assert 'MFA setup not found' in response.json()['detail']


@pytest.mark.django_db
class TestMFADisableAPI:
    def test_disable_mfa_with_totp(self, user_with_mfa, auth_headers):
        user, mfa_settings = user_with_mfa

        # 正しいTOTPコードを生成
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        code = totp.now()

        response = client.post('/disable', json={'code': code}, headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['success'] is True

        # MFA設定が削除されているか確認
        assert not MFASettings.objects.filter(user=user).exists()

    def test_disable_mfa_with_backup_code(self, user_with_mfa, auth_headers):
        user, mfa_settings = user_with_mfa
        # テスト用に保存された平文バックアップコードを使用
        backup_code = mfa_settings._plain_backup_codes[0]

        response = client.post('/disable', json={'code': backup_code}, headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['success'] is True

        # MFA設定が削除されているか確認
        assert not MFASettings.objects.filter(user=user).exists()

    def test_disable_mfa_invalid_code(self, user_with_mfa, auth_headers):
        response = client.post('/disable', json={'code': '999999'}, headers=auth_headers)

        assert response.status_code == 401
        assert 'Invalid code' in response.json()['detail']

    def test_disable_mfa_not_enabled(self, authenticated_user, auth_headers):
        response = client.post('/disable', json={'code': '123456'}, headers=auth_headers)

        assert response.status_code == 400
        assert 'MFA not enabled' in response.json()['detail']


@pytest.mark.django_db
class TestMFAStatusAPI:
    def test_get_mfa_status_enabled(self, user_with_mfa, auth_headers):
        user, mfa_settings = user_with_mfa

        response = client.get('/status', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['enabled'] is True
        assert response.json()['backup_codes_remaining'] == 8

    def test_get_mfa_status_disabled(self, authenticated_user, auth_headers):
        response = client.get('/status', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['enabled'] is False
        assert response.json()['backup_codes_remaining'] == 0

    def test_get_mfa_status_after_backup_code_use(self, user_with_mfa, auth_headers):
        user, mfa_settings = user_with_mfa

        # バックアップコードを1つ使用（平文を使用）
        mfa_settings.consume_backup_code(mfa_settings._plain_backup_codes[0])

        response = client.get('/status', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['backup_codes_remaining'] == 7


@pytest.mark.django_db
class TestRegenerateBackupCodesAPI:
    def test_regenerate_backup_codes_success(self, user_with_mfa, auth_headers):
        user, mfa_settings = user_with_mfa
        old_codes = mfa_settings.backup_codes.copy()

        # TOTPコードで認証
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        code = totp.now()

        response = client.post(
            '/regenerate-backup-codes', json={'code': code}, headers=auth_headers
        )

        assert response.status_code == 200
        assert response.json()['success'] is True

        new_codes = response.json()['backup_codes']
        assert len(new_codes) == 8
        assert new_codes != old_codes

        # データベースが更新されているか確認（ハッシュ化されているので数だけ確認）
        mfa_settings.refresh_from_db()
        assert len(mfa_settings.backup_codes) == 8
        # 新しいコードはハッシュ化されているため、直接比較はできない

    def test_regenerate_backup_codes_invalid_code(self, user_with_mfa, auth_headers):
        response = client.post(
            '/regenerate-backup-codes', json={'code': '999999'}, headers=auth_headers
        )

        assert response.status_code == 401
        assert 'Invalid code' in response.json()['detail']

    def test_regenerate_backup_codes_no_mfa(self, authenticated_user, auth_headers):
        response = client.post(
            '/regenerate-backup-codes', json={'code': '123456'}, headers=auth_headers
        )

        assert response.status_code == 400
        assert 'MFA not enabled' in response.json()['detail']


@pytest.mark.django_db
class TestMFAIntegration:
    """MFA機能の統合テスト"""

    def test_complete_mfa_flow(self, authenticated_user):
        # Generate fresh auth headers for each request
        tokens = get_tokens_for_user(authenticated_user)
        auth_headers = {'Authorization': f'Bearer {tokens["access"]}'}

        # 1. MFAセットアップ
        setup_response = client.post('/setup', headers=auth_headers)
        assert setup_response.status_code == 200
        secret = setup_response.json()['secret']
        backup_codes = setup_response.json()['backup_codes']

        # 2. MFA有効化 - Generate fresh token
        tokens = get_tokens_for_user(authenticated_user)
        auth_headers = {'Authorization': f'Bearer {tokens["access"]}'}
        totp = pyotp.TOTP(secret)
        verify_response = client.post('/verify', json={'code': totp.now()}, headers=auth_headers)
        assert verify_response.status_code == 200

        # 3. ステータス確認
        status_response = client.get('/status', headers=auth_headers)
        assert status_response.json()['enabled'] is True
        assert status_response.json()['backup_codes_remaining'] == 8

        # 4. ログインフロー
        login_response = auth_client.post(
            '/login', json={'email': authenticated_user.email, 'password': 'testpassword123'}
        )
        assert login_response.status_code == 202
        temp_token = login_response.json()['temp_token']

        # 5. MFA認証でログイン完了（auth ルーターの /mfa-login に一本化済み）
        mfa_login_response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': totp.now()}
        )
        assert mfa_login_response.status_code == 200
        assert 'access' in mfa_login_response.json()

        # 6. バックアップコード再生成 - Generate fresh token
        tokens = get_tokens_for_user(authenticated_user)
        auth_headers = {'Authorization': f'Bearer {tokens["access"]}'}
        regen_response = client.post(
            '/regenerate-backup-codes', json={'code': totp.now()}, headers=auth_headers
        )
        assert regen_response.status_code == 200
        new_backup_codes = regen_response.json()['backup_codes']
        assert new_backup_codes != backup_codes

        # 7. MFA無効化 - Generate fresh token
        tokens = get_tokens_for_user(authenticated_user)
        auth_headers = {'Authorization': f'Bearer {tokens["access"]}'}
        disable_response = client.post('/disable', json={'code': totp.now()}, headers=auth_headers)
        assert disable_response.status_code == 200

        # 8. 通常ログインが可能になっているか確認
        final_login_response = auth_client.post(
            '/login', json={'email': authenticated_user.email, 'password': 'testpassword123'}
        )
        assert final_login_response.status_code == 200
        assert 'access' in final_login_response.json()


# キャッシュのクリーンアップ
@pytest.fixture(autouse=True)
def clear_cache():
    yield
    cache.clear()
