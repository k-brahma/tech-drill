"""accounts.crypto モジュールの直接テスト"""

import pytest
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from accounts.crypto import decrypt_secret, encrypt_secret


class TestEncryptSecret:
    def test_returns_non_plaintext(self):
        plaintext = 'JBSWY3DPEHPK3PXP'
        result = encrypt_secret(plaintext)
        assert result != plaintext
        assert result != ''

    def test_empty_string_returns_empty(self):
        assert encrypt_secret('') == ''

    def test_result_is_valid_fernet_token(self):
        plaintext = 'TESTVALUE'
        encrypted = encrypt_secret(plaintext)
        fernet = Fernet(settings.FIELD_ENCRYPTION_KEY.encode())
        assert fernet.decrypt(encrypted.encode()).decode() == plaintext

    def test_same_value_produces_different_tokens(self):
        """Fernet はランダム nonce を使うので同じ入力でも毎回異なるトークンになる"""
        value = 'JBSWY3DPEHPK3PXP'
        assert encrypt_secret(value) != encrypt_secret(value)

    def test_raises_when_no_key_configured(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[]):
            with pytest.raises(ImproperlyConfigured):
                encrypt_secret('anyvalue')

    def test_raises_when_all_keys_are_empty_string(self):
        """空文字列キーはフィルタされ、結果として鍵がない状態になる"""
        with override_settings(FIELD_ENCRYPTION_KEYS=['']):
            with pytest.raises(ImproperlyConfigured):
                encrypt_secret('anyvalue')


class TestDecryptSecret:
    def test_empty_string_returns_none(self):
        assert decrypt_secret('') is None

    def test_invalid_token_raises_value_error(self):
        with pytest.raises(ValueError, match='Invalid encrypted TOTP secret'):
            decrypt_secret('not-a-fernet-token')

    def test_plaintext_base32_raises_value_error(self):
        """平文の TOTP シークレット（Base32）は Fernet トークンとして無効"""
        with pytest.raises(ValueError, match='Invalid encrypted TOTP secret'):
            decrypt_secret('JBSWY3DPEHPK3PXP')

    def test_roundtrip(self):
        plaintext = 'JBSWY3DPEHPK3PXP'
        assert decrypt_secret(encrypt_secret(plaintext)) == plaintext

    def test_raises_when_no_key_configured(self):
        encrypted = encrypt_secret('SOMEVALUE')
        with override_settings(FIELD_ENCRYPTION_KEYS=[]):
            with pytest.raises(ImproperlyConfigured):
                decrypt_secret(encrypted)


class TestKeyRotation:
    """MultiFernet によるキーローテーションのテスト"""

    def test_data_encrypted_with_old_key_decryptable_via_fallback(self):
        """旧キーで暗号化されたデータを、新キー＋旧キー(フォールバック)の構成で復号できる"""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()
        plaintext = 'JBSWY3DPEHPK3PXP'

        encrypted_with_old = Fernet(old_key.encode()).encrypt(plaintext.encode()).decode()

        with override_settings(FIELD_ENCRYPTION_KEYS=[new_key, old_key]):
            assert decrypt_secret(encrypted_with_old) == plaintext

    def test_new_key_encrypts_data_after_rotation(self):
        """ローテーション後、新キーで暗号化されたデータを新キーのみで復号できる"""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()
        plaintext = 'JBSWY3DPEHPK3PXP'

        with override_settings(FIELD_ENCRYPTION_KEYS=[new_key, old_key]):
            encrypted_with_new = encrypt_secret(plaintext)

        with override_settings(FIELD_ENCRYPTION_KEYS=[new_key]):
            assert decrypt_secret(encrypted_with_new) == plaintext

    def test_old_key_alone_cannot_decrypt_without_fallback(self):
        """フォールバックなしでは旧キーで暗号化したデータを新キーのみでは復号できない"""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()
        plaintext = 'JBSWY3DPEHPK3PXP'

        encrypted_with_old = Fernet(old_key.encode()).encrypt(plaintext.encode()).decode()

        with override_settings(FIELD_ENCRYPTION_KEYS=[new_key]):
            with pytest.raises(ValueError, match='Invalid encrypted TOTP secret'):
                decrypt_secret(encrypted_with_old)
