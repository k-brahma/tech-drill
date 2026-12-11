"""Google ログインによるアカウント乗っ取り対策（_resolve_google_user）を検証する。

medical-receipt-ai の Google 連携修正（``dcad097``）と同じ規則を、tech-drill の事情
（公開登録が無効で、Google ログインも新規アカウントを作らない）に合わせて確認する。
"""

import json
from unittest.mock import Mock, patch

import pytest
from django.core.cache import cache
from django.test import Client
from ninja_jwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from accounts.api.api import GOOGLE_OAUTH_STATE_COOKIE_NAME, GOOGLE_OAUTH_STATE_PREFIX
from accounts.auth import get_tokens_for_user
from accounts.models import CustomUser

PASSWORD = 'Attacker-set-pass-1'
GOOGLE_SETTINGS = {
    'GOOGLE_CLIENT_ID': 'test_client_id',
    'GOOGLE_CLIENT_SECRET': 'test_client_secret',
    'GOOGLE_REDIRECT_URI': 'http://localhost:5173/auth/google/callback',
}


@pytest.fixture
def client() -> Client:
    return Client()


@pytest.fixture
def google_settings(settings):
    for name, value in GOOGLE_SETTINGS.items():
        setattr(settings, name, value)


def _id_token_login(client: Client, claims: dict):
    with patch('accounts.api.api.id_token.verify_oauth2_token', return_value=claims):
        return client.post(
            '/api/auth/google',
            data=json.dumps({'credential': 'fake'}),
            content_type='application/json',
        )


def _callback_login(client: Client, userinfo: dict):
    state = 'linking-state'
    cache.set(f'{GOOGLE_OAUTH_STATE_PREFIX}{state}', True, timeout=600)
    client.cookies[GOOGLE_OAUTH_STATE_COOKIE_NAME] = state
    token_response = Mock(raise_for_status=Mock())
    token_response.json.return_value = {'access_token': 'google-access'}
    userinfo_response = Mock(raise_for_status=Mock())
    userinfo_response.json.return_value = userinfo
    with (
        patch('accounts.api.api.requests.post', return_value=token_response),
        patch('accounts.api.api.requests.get', return_value=userinfo_response),
    ):
        return client.post(
            '/api/auth/google/callback',
            data=json.dumps({'code': 'code', 'state': state}),
            content_type='application/json',
        )


def _claims(email='victim@example.com', sub='google-victim', verified=True):
    return {'email': email, 'sub': sub, 'name': 'Victim', 'email_verified': verified}


def _userinfo(email='victim@example.com', sub='google-victim', verified=True):
    return {'id': sub, 'email': email, 'name': 'Victim', 'verified_email': verified}


def _password_login(client: Client, email: str, password: str):
    return client.post(
        '/api/auth/login',
        data=json.dumps({'email': email, 'password': password}),
        content_type='application/json',
    )


@pytest.mark.django_db
@pytest.mark.usefixtures('google_settings')
class TestGoogleAuthLinking:
    """``/api/auth/google``（ID トークン経路）を検証する。"""

    def test_rejects_token_whose_email_is_not_verified(self, client: Client):
        """ID トークンの email_verified が真でなければ、連携もサインインもしないこと。"""
        existing = CustomUser.objects.create_user(email='victim@example.com', password=PASSWORD)

        for verified in (False, None):
            claims = _claims(verified=verified)
            if verified is None:
                claims.pop('email_verified')
            resp = _id_token_login(client, claims)
            assert resp.status_code == 400

        existing.refresh_from_db()
        assert existing.google_id is None
        assert existing.check_password(PASSWORD)

    def test_linking_unverified_account_disables_password_and_sessions(self, client: Client):
        """未確認の既存アカウントに連携するとき、先回り登録者のパスワードとセッションを無効にすること。"""
        squatter = CustomUser.objects.create_user(
            email='victim@example.com', password=PASSWORD, email_verification_token='tok'
        )
        squatter_refresh = get_tokens_for_user(squatter)['refresh']

        resp = _id_token_login(client, _claims())

        assert resp.status_code == 200
        squatter.refresh_from_db()
        assert squatter.google_id == 'google-victim'
        assert squatter.oauth_provider == 'google'
        assert squatter.email_verified is True
        assert squatter.email_verification_token is None
        assert squatter.has_usable_password() is False
        outstanding = OutstandingToken.objects.get(token=squatter_refresh)
        assert BlacklistedToken.objects.filter(token=outstanding).exists()
        assert _password_login(client, 'victim@example.com', PASSWORD).status_code == 401

    def test_linking_verified_account_keeps_password(self, client: Client):
        """確認済みの既存アカウントは、パスワードを残したまま連携すること。"""
        owner = CustomUser.objects.create_user(
            email='victim@example.com', password=PASSWORD, email_verified=True
        )

        resp = _id_token_login(client, _claims())

        assert resp.status_code == 200
        owner.refresh_from_db()
        assert owner.google_id == 'google-victim'
        assert owner.check_password(PASSWORD)

    def test_rejects_email_already_linked_to_another_google_account(self, client: Client):
        """同じメールでも、別の Google アカウント（sub）に連携済みならログインさせないこと。"""
        CustomUser.objects.create_user(
            email='victim@example.com',
            password=None,
            google_id='google-original',
            oauth_provider='google',
            email_verified=True,
        )

        resp = _id_token_login(client, _claims(sub='google-other'))

        assert resp.status_code == 400
        assert 'refresh_token' not in resp.cookies

    def test_matches_existing_link_by_google_id_first(self, client: Client):
        """連携済みユーザーは sub で見つけ、メール表記が変わっていてもログインできること。"""
        linked = CustomUser.objects.create_user(
            email='old@example.com',
            password=None,
            google_id='google-victim',
            oauth_provider='google',
            email_verified=True,
        )

        resp = _id_token_login(client, _claims(email='new@example.com'))

        assert resp.status_code == 200
        linked.refresh_from_db()
        assert linked.email == 'old@example.com'

    def test_rejects_unregistered_email_without_creating_account(self, client: Client):
        """tech-drill は公開登録が無効なので、未登録メールは新規作成せず拒否すること。"""
        resp = _id_token_login(client, _claims(email='unknown@example.com'))

        assert resp.status_code == 403
        assert not CustomUser.objects.filter(email='unknown@example.com').exists()


@pytest.mark.django_db
@pytest.mark.usefixtures('google_settings')
class TestGoogleCallbackLinking:
    """``/api/auth/google/callback``（認可コード経路）を検証する。"""

    def test_rejects_userinfo_whose_email_is_not_verified(self, client: Client):
        """userinfo の verified_email が真でなければ、連携もサインインもしないこと。"""
        existing = CustomUser.objects.create_user(email='victim@example.com', password=PASSWORD)

        resp = _callback_login(client, _userinfo(verified=False))

        assert resp.status_code == 400
        existing.refresh_from_db()
        assert existing.google_id is None
        assert existing.check_password(PASSWORD)

    def test_linking_unverified_account_disables_password_and_sessions(self, client: Client):
        """未確認の既存アカウントに連携するとき、パスワードとセッションを無効にすること。"""
        squatter = CustomUser.objects.create_user(
            email='victim@example.com', password=PASSWORD, password_reset_token='tok'
        )
        squatter_refresh = get_tokens_for_user(squatter)['refresh']

        resp = _callback_login(client, _userinfo())

        assert resp.status_code == 200
        squatter.refresh_from_db()
        assert squatter.google_id == 'google-victim'
        assert squatter.email_verified is True
        assert squatter.password_reset_token is None
        assert squatter.has_usable_password() is False
        outstanding = OutstandingToken.objects.get(token=squatter_refresh)
        assert BlacklistedToken.objects.filter(token=outstanding).exists()
        assert _password_login(client, 'victim@example.com', PASSWORD).status_code == 401

    def test_rejects_email_already_linked_to_another_google_account(self, client: Client):
        """同じメールでも、別の Google アカウント（sub）に連携済みなら拒否すること。"""
        CustomUser.objects.create_user(
            email='victim@example.com',
            password=None,
            google_id='google-original',
            oauth_provider='google',
            email_verified=True,
        )

        resp = _callback_login(client, _userinfo(sub='google-other'))

        assert resp.status_code == 400
