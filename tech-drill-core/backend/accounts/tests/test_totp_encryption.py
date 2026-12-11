"""TOTP秘密鍵の暗号化機能のテスト"""

import pyotp
import pytest
from cryptography.fernet import Fernet
from django.conf import settings

from accounts.models import CustomUser, MFASettings


def _test_fernet() -> Fernet:
    return Fernet(settings.FIELD_ENCRYPTION_KEY.encode())


@pytest.mark.django_db
class TestTOTPEncryption:
    """TOTP秘密鍵の暗号化・復号化機能のテスト"""

    def test_set_encrypted_secret_encrypts_plaintext(self):
        """set_encrypted_secret()が平文を暗号化することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        # 平文のシークレット
        plaintext_secret = 'JBSWY3DPEHPK3PXP'

        # 暗号化メソッドを呼び出す
        mfa_settings.set_encrypted_secret(plaintext_secret)

        # secret_keyフィールドに暗号化された値が設定される
        assert mfa_settings.secret_key != plaintext_secret
        assert mfa_settings.secret_key != ''

        # Fernetトークンとして復号できることを確認
        decrypted = _test_fernet().decrypt(mfa_settings.secret_key.encode()).decode()
        assert decrypted == plaintext_secret

    def test_set_encrypted_secret_handles_none(self):
        """set_encrypted_secret()がNoneを適切に処理することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        # Noneを設定
        mfa_settings.set_encrypted_secret(None)

        # secret_keyフィールドが空文字列になる
        assert mfa_settings.secret_key == ''

    def test_get_decrypted_secret_decrypts_encrypted_value(self):
        """get_decrypted_secret()が暗号化された値を復号化することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        # 暗号化された値を直接設定
        plaintext_secret = 'JBSWY3DPEHPK3PXP'
        mfa_settings.secret_key = _test_fernet().encrypt(plaintext_secret.encode()).decode()

        # 復号化メソッドを呼び出す
        decrypted = mfa_settings.get_decrypted_secret()

        # 元の平文が返される
        assert decrypted == plaintext_secret

    def test_get_decrypted_secret_handles_empty_value(self):
        """get_decrypted_secret()が空の値を適切に処理することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        # 空文字列を設定
        mfa_settings.secret_key = ''

        # 復号化メソッドを呼び出す
        decrypted = mfa_settings.get_decrypted_secret()

        # Noneが返される
        assert decrypted is None

    def test_get_decrypted_secret_handles_none_value(self):
        """get_decrypted_secret()がNone値を適切に処理することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        # フィールドが初期化されていない状態をシミュレート
        mfa_settings.secret_key = None

        # 復号化メソッドを呼び出す
        decrypted = mfa_settings.get_decrypted_secret()

        # Noneが返される
        assert decrypted is None

    def test_encryption_decryption_roundtrip(self):
        """暗号化→保存→取得→復号化の完全なフローをテスト"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')

        # MFA設定を作成して暗号化
        original_secret = pyotp.random_base32()
        mfa_settings = MFASettings(user=user)
        mfa_settings.set_encrypted_secret(original_secret)
        mfa_settings.save()

        # データベースから再取得
        mfa_settings.refresh_from_db()

        # 暗号化されていることを確認
        assert mfa_settings.secret_key != original_secret

        # 復号化して元の値と一致することを確認
        decrypted = mfa_settings.get_decrypted_secret()
        assert decrypted == original_secret

        # TOTPコードが生成できることを確認
        totp = pyotp.TOTP(decrypted)
        code = totp.now()
        assert len(code) == 6
        assert code.isdigit()

    def test_encryption_produces_valid_fernet_token(self):
        """暗号化が有効なFernet形式を生成することを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')

        plaintext_secret = 'JBSWY3DPEHPK3PXP'

        # MFA設定で暗号化
        mfa = MFASettings(user=user)
        mfa.set_encrypted_secret(plaintext_secret)
        encrypted = mfa.secret_key

        # Fernetトークンとして復号できることを確認
        decrypted = _test_fernet().decrypt(encrypted.encode())
        assert decrypted.decode() == plaintext_secret

        # 復号化できることを確認
        assert mfa.get_decrypted_secret() == plaintext_secret

        # 別のインスタンスで読み込んでも復号化できる
        mfa2 = MFASettings(user=user)
        mfa2.secret_key = encrypted
        assert mfa2.get_decrypted_secret() == plaintext_secret

    def test_invalid_encrypted_data_raises_error(self):
        """無効な暗号化データは復号エラーになることを確認"""
        user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')
        mfa_settings = MFASettings(user=user)

        invalid_encrypted = 'NOTENCRYPTEDDATA123'
        mfa_settings.secret_key = invalid_encrypted

        with pytest.raises(ValueError, match='Invalid encrypted TOTP secret'):
            mfa_settings.get_decrypted_secret()
