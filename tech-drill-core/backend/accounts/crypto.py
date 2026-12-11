from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _build_fernet() -> MultiFernet:
    keys = [key.encode() for key in settings.FIELD_ENCRYPTION_KEYS if key]
    if not keys:
        raise ImproperlyConfigured('FIELD_ENCRYPTION_KEY must be set')
    return MultiFernet([Fernet(key) for key in keys])


def encrypt_secret(value: str) -> str:
    if not value:
        return ''
    return _build_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str | None:
    if not value:
        return None

    try:
        return _build_fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ValueError('Invalid encrypted TOTP secret') from exc
