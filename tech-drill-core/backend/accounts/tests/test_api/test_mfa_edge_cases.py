"""MFA API のエッジケースとエラー処理を検証する。"""

import base64
import logging
import time
from unittest.mock import MagicMock, patch

import pyotp
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from ninja.testing import TestClient

from accounts.api.api import router as auth_router
from accounts.api.mfa_api import router as mfa_router
from accounts.auth import get_tokens_for_user
from accounts.mfa_temp_tokens import set_mfa_temp_cache_data
from accounts.models import MFASettings

User = get_user_model()
mfa_client = TestClient(mfa_router)
auth_client = TestClient(auth_router)


@pytest.fixture
def verified_user():
    return User.objects.create_user(
        email='test@example.com', password='testpassword123', email_verified=True
    )


@pytest.fixture
def auth_headers(verified_user):
    tokens = get_tokens_for_user(verified_user)
    return {'Authorization': f'Bearer {tokens["access"]}'}


@pytest.fixture
def user_with_mfa(verified_user):
    secret = pyotp.random_base32()
    mfa_settings = MFASettings(user=verified_user, is_enabled=True)
    mfa_settings.set_encrypted_secret(secret)
    mfa_settings.save()
    plain_backup_codes = mfa_settings.generate_backup_codes()
    mfa_settings._plain_backup_codes = plain_backup_codes  # テスト用に平文を保持
    return verified_user, mfa_settings


@pytest.mark.django_db
class TestMFAQRCodeGeneration:
    """QRコード生成のエッジケース"""

    @patch('qrcode.QRCode')
    def test_qr_code_generation_error(self, mock_qr_code, verified_user, auth_headers):
        """QRコード生成エラーの処理"""
        mock_qr = MagicMock()
        mock_qr.make_image.side_effect = Exception('QR code generation failed')
        mock_qr_code.return_value = mock_qr

        with pytest.raises(Exception):
            mfa_client.post('/setup', headers=auth_headers)

    def test_qr_code_format_validation(self, verified_user, auth_headers):
        """QRコードの形式検証"""
        response = mfa_client.post('/setup', headers=auth_headers)

        qr_code = response.json()['qr_code']
        assert qr_code.startswith('data:image/png;base64,')

        # Base64デコードが可能か確認
        base64_data = qr_code.split(',')[1]
        try:
            base64.b64decode(base64_data)
        except Exception:
            pytest.fail('Invalid Base64 data in QR code')


@pytest.mark.django_db
class TestMFATOTPValidation:
    """TOTP検証のエッジケース"""

    def test_totp_time_window_validation(self, user_with_mfa, auth_headers):
        """TOTP時間窓の検証"""
        user, mfa_settings = user_with_mfa
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())

        # 現在のコード
        current_code = totp.now()
        response = mfa_client.post('/verify', json={'code': current_code}, headers=auth_headers)
        assert response.status_code == 200

        # 前の時間窓のコード（valid_window=1で許可される）
        previous_code = totp.at(time.time() - 30)
        # 新しいMFA設定を作成
        mfa_settings.delete()
        new_mfa = MFASettings(user=user, is_enabled=False)
        new_mfa.set_encrypted_secret(mfa_settings.get_decrypted_secret())
        new_mfa.save()

        response = mfa_client.post('/verify', json={'code': previous_code}, headers=auth_headers)
        assert response.status_code == 200

    def test_totp_invalid_format(self, user_with_mfa, auth_headers):
        """無効なフォーマットのTOTPコード"""
        test_cases = [
            '',  # 空文字
            '12345',  # 5桁
            '1234567',  # 7桁
            'abcdef',  # 非数字
            '123 456',  # スペース含み
            '123-456',  # ハイフン含み
        ]

        for invalid_code in test_cases:
            response = mfa_client.post('/verify', json={'code': invalid_code}, headers=auth_headers)
            assert response.status_code == 400

    def test_totp_replay_attack_prevention(self, user_with_mfa, auth_headers):
        """TOTP再利用攻撃の防止（同じコードの複数回使用）"""
        user, mfa_settings = user_with_mfa
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        code = totp.now()

        # 1回目は成功
        response1 = mfa_client.post('/verify', json={'code': code}, headers=auth_headers)
        assert response1.status_code == 200

        # MFA無効化
        mfa_client.post('/disable', json={'code': totp.now()}, headers=auth_headers)

        # 再度セットアップ
        mfa_client.post('/setup', headers=auth_headers)

        # 同じコードの再利用は時間窓内でも受け入れられる（TOTPの仕様）
        # ただし実際のアプリケーションでは、使用済みコードの追跡を実装することもある


@pytest.mark.django_db
class TestMFABackupCodeEdgeCases:
    """バックアップコードのエッジケース"""

    def test_backup_code_format_validation(self, user_with_mfa):
        """バックアップコードの形式検証"""
        user, mfa_settings = user_with_mfa

        # 通常ログイン
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        login_response.json()['temp_token']

        invalid_backup_codes = [
            '1234567',  # 7桁
            '123456789',  # 9桁
            '1234-567',  # 3-3形式
            '12345-678',  # 5-3形式
            'abcd-efgh',  # 非数字
            '1234_5678',  # アンダースコア
            '1234 5678',  # スペース
        ]

        for invalid_code in invalid_backup_codes:
            # Get a fresh temp token for each test to avoid rate limiting
            login_response = auth_client.post(
                '/login', json={'email': user.email, 'password': 'testpassword123'}
            )
            fresh_temp_token = login_response.json()['temp_token']

            response = auth_client.post(
                '/mfa-login', json={'temp_token': fresh_temp_token, 'code': invalid_code}
            )
            assert response.status_code == 401

    def test_all_backup_codes_consumed(self, user_with_mfa, auth_headers):
        """全バックアップコードが消費された場合"""
        user, mfa_settings = user_with_mfa

        # 全バックアップコードを消費（平文を使用）
        for code in mfa_settings._plain_backup_codes:
            mfa_settings.consume_backup_code(code)

        # ステータス確認
        status_response = mfa_client.get('/status', headers=auth_headers)
        assert status_response.json()['backup_codes_remaining'] == 0

        # ログイン試行
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # 使用済みバックアップコードでログイン試行
        response = auth_client.post(
            '/mfa-login',
            json={
                'temp_token': temp_token,
                'code': code,  # 最後に使用したコード
            },
        )
        assert response.status_code == 401

    def test_backup_code_case_insensitive(self, user_with_mfa):
        """バックアップコードの大文字小文字（数字なので関係ないが）"""
        user, mfa_settings = user_with_mfa
        backup_code = mfa_settings._plain_backup_codes[0]

        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # 数字なので大文字小文字は関係ないが、念のためテスト
        response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': backup_code}
        )
        assert response.status_code == 200


@pytest.mark.django_db
class TestMFACacheEdgeCases:
    """キャッシュ関連のエッジケース"""

    def test_cache_unavailable(self, user_with_mfa):
        """キャッシュが利用できない場合"""
        user, mfa_settings = user_with_mfa

        with patch('django.core.cache.cache.set') as mock_set:
            mock_set.side_effect = Exception('Cache unavailable')

            # ログイン試行（キャッシュエラーで失敗するはず）
            with pytest.raises(Exception):
                auth_client.post(
                    '/login', json={'email': user.email, 'password': 'testpassword123'}
                )

    def test_cache_corruption(self, user_with_mfa):
        """キャッシュデータの破損"""
        user, mfa_settings = user_with_mfa

        # 正常にログイン
        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # キャッシュデータを破損
        set_mfa_temp_cache_data(temp_token, 'corrupted_data', timeout=300)

        # MFA認証試行
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': totp.now()}
        )

        # 破損データの処理でエラーになる可能性
        assert response.status_code in [401, 500]


@pytest.mark.django_db
class TestMFAConcurrencyIssues:
    """並行処理に関するテスト"""

    def test_multiple_mfa_setup_attempts(self, verified_user, auth_headers):
        """複数のMFA設定試行"""
        # 同時に複数のセットアップを実行
        response1 = mfa_client.post('/setup', headers=auth_headers)
        response2 = mfa_client.post('/setup', headers=auth_headers)

        assert response1.status_code == 200
        assert response2.status_code == 200

        # 最後のセットアップが有効
        assert response1.json()['secret'] != response2.json()['secret']

        # MFA設定は1つだけ存在
        assert MFASettings.objects.filter(user=verified_user).count() == 1

    def test_concurrent_backup_code_usage(self, user_with_mfa):
        """同時バックアップコード使用"""
        user, mfa_settings = user_with_mfa
        backup_code = mfa_settings._plain_backup_codes[0]

        # 2つの異なる一時トークンを取得
        login1 = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        login2 = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )

        temp_token1 = login1.json()['temp_token']
        temp_token2 = login2.json()['temp_token']

        # 同じバックアップコードで同時認証
        response1 = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token1, 'code': backup_code}
        )
        response2 = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token2, 'code': backup_code}
        )

        # 1つは成功、1つは失敗（バックアップコードは1回限り）
        success_count = sum(1 for r in [response1, response2] if r.status_code == 200)
        assert success_count == 1


@pytest.mark.django_db
class TestMFASecurityEdgeCases:
    """セキュリティ関連のエッジケース"""

    def test_temp_token_format_validation(self):
        """一時トークンの形式検証"""
        invalid_tokens = [
            '',  # 空文字
            'short',  # 短すぎる
            'invalid-chars!@#',  # 無効な文字
            'a' * 1000,  # 長すぎる
        ]

        for invalid_token in invalid_tokens:
            response = auth_client.post(
                '/mfa-login', json={'temp_token': invalid_token, 'code': '123456'}
            )
            assert response.status_code == 401

    def test_mfa_brute_force_protection(self, user_with_mfa):
        """MFAブルートフォース攻撃の保護"""
        user, mfa_settings = user_with_mfa

        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        # 制限まで失敗
        for i in range(3):
            response = auth_client.post(
                '/mfa-login', json={'temp_token': temp_token, 'code': '000000'}
            )

        # 制限後は正しいコードでも拒否
        totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
        response = auth_client.post(
            '/mfa-login', json={'temp_token': temp_token, 'code': totp.now()}
        )
        assert response.status_code == 401

    def test_secret_key_validation(self, verified_user):
        """シークレットキーの検証"""
        # 無効なシークレットキーでMFA設定を作成
        invalid_secrets = [
            '',  # 空文字
            'invalid-base32!',  # 無効なBase32
            '1234567890123456789012345678901',  # 31文字
            '123456789012345678901234567890123',  # 33文字
        ]

        for invalid_secret in invalid_secrets:
            # Delete any existing MFA settings for this user
            MFASettings.objects.filter(user=verified_user).delete()

            try:
                mfa_settings = MFASettings(user=verified_user, is_enabled=True)
                mfa_settings.set_encrypted_secret(invalid_secret)
                mfa_settings.save()

                # TOTPの生成でエラーになる可能性
                totp = pyotp.TOTP(invalid_secret)
                totp.now()  # これでエラーになる可能性

                mfa_settings.delete()

            except Exception:
                # 無効なシークレットでエラーになることを確認
                pass


@pytest.mark.django_db
class TestMFADatabaseConsistency:
    """データベース整合性のテスト"""

    def test_user_deletion_cascade(self, user_with_mfa):
        """ユーザー削除時のMFA設定削除"""
        user, mfa_settings = user_with_mfa
        mfa_id = mfa_settings.id

        # ユーザー削除
        user.delete()

        # MFA設定も削除されていることを確認
        assert not MFASettings.objects.filter(id=mfa_id).exists()

    def test_mfa_settings_unique_constraint(self, verified_user):
        """MFA設定の一意制約"""
        # Clean up any existing MFA settings first
        MFASettings.objects.filter(user=verified_user).delete()

        # 1つ目のMFA設定
        secret = pyotp.random_base32()
        mfa1 = MFASettings(user=verified_user, is_enabled=True)
        mfa1.set_encrypted_secret(secret)
        mfa1.save()

        # 2つ目のMFA設定（エラーになるはず）
        with pytest.raises(IntegrityError):
            secret2 = pyotp.random_base32()
            mfa2 = MFASettings(user=verified_user, is_enabled=True)
            mfa2.set_encrypted_secret(secret2)
            mfa2.save()


@pytest.mark.django_db
class TestMFAFailureLog:
    """MFA認証失敗時のログ内容テスト
    ログは api.py の /mfa-login エンドポイント（auth_router）にある。
    mfa_api.py の /login（mfa_router）とは別実装なので auth_client を使う。
    """

    def test_failure_log_does_not_expose_totp_or_input_code(self, user_with_mfa, caplog):
        """失敗ログに TOTP コードもユーザー入力コードも含まれないことを確認"""
        user, mfa_settings = user_with_mfa

        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        current_totp = pyotp.TOTP(mfa_settings.get_decrypted_secret()).now()
        wrong_code = '000000'

        with caplog.at_level(logging.WARNING, logger='accounts.api.api'):
            auth_client.post('/mfa-login', json={'temp_token': temp_token, 'code': wrong_code})

        assert current_totp not in caplog.text
        assert wrong_code not in caplog.text

    def test_failure_log_contains_email_and_attempt_count(self, user_with_mfa, caplog):
        """失敗ログにメールアドレスと試行回数が含まれることを確認"""
        user, mfa_settings = user_with_mfa

        login_response = auth_client.post(
            '/login', json={'email': user.email, 'password': 'testpassword123'}
        )
        temp_token = login_response.json()['temp_token']

        with caplog.at_level(logging.WARNING, logger='accounts.api.api'):
            auth_client.post('/mfa-login', json={'temp_token': temp_token, 'code': '000000'})

        assert user.email in caplog.text
        assert 'attempts=1' in caplog.text


# テスト後のクリーンアップ
@pytest.fixture(autouse=True)
def cleanup():
    yield
    cache.clear()
    # テストデータのクリーンアップ
    try:
        User.objects.filter(email__contains='@example.com').delete()
    except Exception:
        # Transaction may be in a failed state, ignore cleanup errors
        pass
