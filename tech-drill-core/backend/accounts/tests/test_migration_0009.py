"""migration 0009 (signing → Fernet 再暗号化) のロジックテスト"""

import importlib
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet
from django.apps import apps as django_apps
from django.conf import settings
from django.core import signing

from accounts.models import CustomUser, MFASettings

_migration = importlib.import_module('accounts.migrations.0009_reencrypt_totp_secrets_with_fernet')
reencrypt_existing_secrets = _migration.reencrypt_existing_secrets
restore_signed_secrets = _migration.restore_signed_secrets
_get_plaintext_secret = _migration._get_plaintext_secret


def _fernet():
    return Fernet(settings.FIELD_ENCRYPTION_KEY.encode())


def _schema_editor():
    return MagicMock()


def _user(email):
    return CustomUser.objects.create_user(email=email, password='pass123')


@pytest.mark.django_db
class TestReencryptExistingSecrets:
    """reencrypt_existing_secrets の変換パターンを網羅する"""

    def test_signing_format_converted_to_fernet(self):
        """signing.dumps() 形式 → Fernet に再暗号化される"""
        plaintext = 'JBSWY3DPEHPK3PXP'
        mfa = MFASettings.objects.create(
            user=_user('mig1@example.com'),
            secret_key=signing.dumps(plaintext),
            is_enabled=True,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert _fernet().decrypt(mfa.secret_key.encode()).decode() == plaintext

    def test_plaintext_converted_to_fernet(self):
        """平文のシークレット → Fernet で暗号化される"""
        plaintext = 'ABCDEFGHIJKLMNOP'
        mfa = MFASettings.objects.create(
            user=_user('mig2@example.com'),
            secret_key=plaintext,
            is_enabled=True,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert _fernet().decrypt(mfa.secret_key.encode()).decode() == plaintext

    def test_already_fernet_encrypted_is_skipped(self):
        """Fernet 暗号化済みのデータは二重暗号化されずそのまま"""
        plaintext = 'ALREADYENCRYPTED1'
        original_fernet_value = _fernet().encrypt(plaintext.encode()).decode()
        mfa = MFASettings.objects.create(
            user=_user('mig3@example.com'),
            secret_key=original_fernet_value,
            is_enabled=True,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert mfa.secret_key == original_fernet_value

    def test_empty_secret_key_is_skipped(self):
        """空文字列の secret_key はスキップされ変化しない"""
        mfa = MFASettings.objects.create(
            user=_user('mig4@example.com'),
            secret_key='',
            is_enabled=False,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert mfa.secret_key == ''

    def test_multiple_records_all_converted(self):
        """複数レコードが混在する場合、それぞれ正しく変換される"""
        plain1 = 'PLAINTEXT1234567'
        plain2 = 'ANOTHERSECRET123'

        mfa1 = MFASettings.objects.create(
            user=_user('mig5a@example.com'),
            secret_key=signing.dumps(plain1),
            is_enabled=True,
        )
        mfa2 = MFASettings.objects.create(
            user=_user('mig5b@example.com'),
            secret_key=plain2,
            is_enabled=True,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())

        mfa1.refresh_from_db()
        mfa2.refresh_from_db()
        assert _fernet().decrypt(mfa1.secret_key.encode()).decode() == plain1
        assert _fernet().decrypt(mfa2.secret_key.encode()).decode() == plain2


@pytest.mark.django_db
class TestRestoreSignedSecrets:
    """restore_signed_secrets（ロールバック関数）のテスト"""

    def test_fernet_converted_back_to_signing(self):
        """Fernet 暗号化済み → signing.dumps() 形式に戻される"""
        plaintext = 'ROLLBACKTEST1234'
        fernet_value = _fernet().encrypt(plaintext.encode()).decode()
        mfa = MFASettings.objects.create(
            user=_user('rb1@example.com'),
            secret_key=fernet_value,
            is_enabled=True,
        )

        restore_signed_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert signing.loads(mfa.secret_key) == plaintext

    def test_reencrypt_then_restore_roundtrip(self):
        """reencrypt → restore で元の値に戻ることを確認（ロールバック完全性）"""
        plaintext = 'ROUNDTRIPTEST123'
        signed_value = signing.dumps(plaintext)
        mfa = MFASettings.objects.create(
            user=_user('rb2@example.com'),
            secret_key=signed_value,
            is_enabled=True,
        )

        reencrypt_existing_secrets(django_apps, _schema_editor())
        restore_signed_secrets(django_apps, _schema_editor())

        mfa.refresh_from_db()
        assert signing.loads(mfa.secret_key) == plaintext


class TestGetPlaintextSecret:
    """_get_plaintext_secret のユニットテスト（DB不要）"""

    def test_signing_format_decoded(self):
        plaintext = 'TESTVALUE'
        assert _get_plaintext_secret(signing.dumps(plaintext)) == plaintext

    def test_plaintext_returned_as_is(self):
        plaintext = 'RAWPLAINVALUE'
        assert _get_plaintext_secret(plaintext) == plaintext

    def test_invalid_signing_value_returned_as_is(self):
        """署名が壊れている値はそのまま返される"""
        invalid = 'abc:def:invalid_signature'
        assert _get_plaintext_secret(invalid) == invalid

    def test_empty_string_returned_as_is(self):
        assert _get_plaintext_secret('') == ''
