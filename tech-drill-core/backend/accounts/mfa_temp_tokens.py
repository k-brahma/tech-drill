from hashlib import sha256
from typing import Any

from django.core.cache import cache


def build_mfa_temp_cache_key(temp_token: str) -> str:
    """MFA 一時トークン用の cache key を安全な形式へ正規化する。

    任意入力をそのまま cache key に使うと、backend 実装によっては
    文字種や長さの制約 warning が出るため、常に SHA-256 へ変換する。

    :param temp_token: API で払い出した一時トークン。
    :return: cache backend に渡せる固定長 key。
    """
    token_digest = sha256(temp_token.encode('utf-8')).hexdigest()
    return f'mfa_temp:{token_digest}'


def get_mfa_temp_cache_data(temp_token: str) -> Any:
    """MFA 一時トークンに紐づく cache payload を取得する。"""
    return cache.get(build_mfa_temp_cache_key(temp_token))


def set_mfa_temp_cache_data(temp_token: str, data: Any, *, timeout: int) -> None:
    """MFA 一時トークンに紐づく cache payload を保存する。

    :param temp_token: API で払い出した一時トークン。
    :param data: user_id や attempts を含む payload。
    :param timeout: cache timeout 秒数。
    """
    cache.set(build_mfa_temp_cache_key(temp_token), data, timeout=timeout)


def delete_mfa_temp_cache_data(temp_token: str) -> None:
    """MFA 一時トークンに紐づく cache payload を削除する。"""
    cache.delete(build_mfa_temp_cache_key(temp_token))
