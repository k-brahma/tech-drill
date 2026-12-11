"""バックアップコードのハッシュ化機能のテスト"""

import pytest
from django.contrib.auth.hashers import check_password, make_password

from accounts.models import CustomUser, MFASettings


@pytest.mark.django_db
class TestBackupCodeHashing:
    """バックアップコードのハッシュ化機能をテスト"""

    def test_generate_backup_codes_returns_plain_codes(self):
        """generate_backup_codesが平文コードを返すことを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('TESTSECRET123')
        mfa_settings.save()

        # バックアップコード生成
        plain_codes = mfa_settings.generate_backup_codes(count=5)

        # 返されたコードが平文であることを確認
        assert len(plain_codes) == 5
        for code in plain_codes:
            assert isinstance(code, str)
            assert len(code) == 9  # XXXX-XXXX format
            assert code[4] == '-'

    def test_backup_codes_stored_as_hashes(self):
        """データベースにハッシュ化されて保存されることを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('TESTSECRET123')
        mfa_settings.save()

        # バックアップコード生成
        plain_codes = mfa_settings.generate_backup_codes(count=3)

        # データベースから再取得
        mfa_settings.refresh_from_db()

        # 保存されたコードがハッシュ化されていることを確認
        assert len(mfa_settings.backup_codes) == 3
        for i, hashed_code in enumerate(mfa_settings.backup_codes):
            # ハッシュは平文とは異なる
            assert hashed_code != plain_codes[i]
            # ハッシュは通常pbkdf2_sha256$で始まる
            assert hashed_code.startswith('pbkdf2_sha256$') or hashed_code.startswith('argon2')

    def test_consume_backup_code_with_valid_code(self):
        """正しいバックアップコードで認証できることを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('TESTSECRET123')
        mfa_settings.save()

        # バックアップコード生成
        plain_codes = mfa_settings.generate_backup_codes(count=3)
        initial_count = len(mfa_settings.backup_codes)

        # 正しいコードで検証
        result = mfa_settings.consume_backup_code(plain_codes[0])

        assert result is True
        assert len(mfa_settings.backup_codes) == initial_count - 1

        # 使用済みのコードは再利用できない
        result = mfa_settings.consume_backup_code(plain_codes[0])
        assert result is False

    def test_consume_backup_code_with_invalid_code(self):
        """間違ったバックアップコードでは認証できないことを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('TESTSECRET123')
        mfa_settings.save()

        # バックアップコード生成
        mfa_settings.generate_backup_codes(count=3)
        initial_count = len(mfa_settings.backup_codes)

        # 間違ったコードで検証
        result = mfa_settings.consume_backup_code('9999-9999')

        assert result is False
        assert len(mfa_settings.backup_codes) == initial_count

    def test_multiple_backup_codes_independent(self):
        """複数のバックアップコードが独立して動作することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('TESTSECRET123')
        mfa_settings.save()

        # バックアップコード生成
        plain_codes = mfa_settings.generate_backup_codes(count=5)

        # 2番目のコードを使用
        result = mfa_settings.consume_backup_code(plain_codes[1])
        assert result is True
        assert len(mfa_settings.backup_codes) == 4

        # 1番目のコードはまだ使える
        result = mfa_settings.consume_backup_code(plain_codes[0])
        assert result is True
        assert len(mfa_settings.backup_codes) == 3

        # 3番目のコードもまだ使える
        result = mfa_settings.consume_backup_code(plain_codes[2])
        assert result is True
        assert len(mfa_settings.backup_codes) == 2

    def test_hash_verification_direct(self):
        """Djangoのハッシュ関数が正しく動作することを確認（デバッグ用）"""
        test_code = '1234-5678'

        # ハッシュ化
        hashed = make_password(test_code)

        # 検証
        assert check_password(test_code, hashed) is True
        assert check_password('9999-9999', hashed) is False

        # 同じコードでも異なるハッシュが生成される（saltのため）
        hashed2 = make_password(test_code)
        assert hashed != hashed2
        assert check_password(test_code, hashed2) is True
