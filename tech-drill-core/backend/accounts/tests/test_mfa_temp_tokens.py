import secrets

from accounts.mfa_temp_tokens import (
    build_mfa_temp_cache_key,
    delete_mfa_temp_cache_data,
    get_mfa_temp_cache_data,
    set_mfa_temp_cache_data,
)


class TestBuildMfaTempCacheKey:
    def test_build_mfa_temp_cache_key_hashes_raw_input(self):
        """任意入力をそのまま cache key に露出させない。"""
        temp_token = 'invalid token with spaces and : colons' * 4

        cache_key = build_mfa_temp_cache_key(temp_token)

        assert cache_key.startswith('mfa_temp:')
        assert temp_token not in cache_key
        assert len(cache_key) == len('mfa_temp:') + 64


class TestMfaTempCacheDataHelpers:
    def test_cache_helpers_round_trip_with_long_token(self):
        """長い入力でも helper 経由で保存と削除ができる。"""
        temp_token = secrets.token_urlsafe(96)
        payload = {'user_id': 'user-1', 'attempts': 2}

        set_mfa_temp_cache_data(temp_token, payload, timeout=300)
        assert get_mfa_temp_cache_data(temp_token) == payload

        delete_mfa_temp_cache_data(temp_token)
        assert get_mfa_temp_cache_data(temp_token) is None
