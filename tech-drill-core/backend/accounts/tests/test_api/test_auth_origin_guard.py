"""Cookie を発行・消費する認証エンドポイントのクロスサイト防御を検証する。

refresh トークンは ``SameSite=Strict`` の httpOnly Cookie だが、SameSite は
「同一サイト（同じ登録可能ドメインの兄弟サブドメイン）」からのリクエストを止めない。
また login / refresh（本文トークン）/ mfa-login / google は Cookie を**書き込む**側なので、
攻撃者が自分の資格情報を被害者のブラウザから送らせると、被害者を攻撃者のアカウントに
ログインさせられる（ログイン CSRF）。本文は ``text/plain`` でも JSON として解釈されるため、
事前確認（preflight）なしのフォーム POST で成立する。

そこで ``Origin``（無ければ ``Sec-Fetch-Site``）で、自サイトと信頼済みオリジン以外からの
ブラウザ由来リクエストを拒否する。Origin を送らない非ブラウザ（Capacitor のネイティブ HTTP、
CLI など）は CSRF の対象にならないので従来どおり通す。
"""

import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from ninja_jwt.exceptions import TokenError
from ninja_jwt.tokens import RefreshToken

from accounts.auth import get_tokens_for_user
from accounts.mfa_temp_tokens import set_mfa_temp_cache_data

User = get_user_model()

EVIL = 'https://evil.example'
SIBLING = 'https://sibling.example.com'
TRUSTED = 'https://app.example.com'
PASSWORD = 'password123'


@pytest.fixture(autouse=True)
def trusted_origins(settings):
    settings.CSRF_TRUSTED_ORIGINS = [TRUSTED]


@pytest.fixture
def client():
    # 本物のブラウザ経路に合わせ、Django の CSRF 免除を外したクライアントを使う
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def user():
    user = User.objects.create_user(email='origin@example.com', password=PASSWORD)
    user.email_verified = True
    user.save()
    return user


def _is_blacklisted(raw_refresh: str) -> bool:
    try:
        RefreshToken(raw_refresh).check_blacklist()
    except TokenError:
        return True
    return False


def _login_body():
    return json.dumps({'email': 'origin@example.com', 'password': PASSWORD})


@pytest.mark.django_db
class TestCrossSiteRequestsAreRejected:
    def test_cross_site_login_with_text_plain_body_is_rejected(self, client, user):
        response = client.post(
            '/api/auth/login', _login_body(), content_type='text/plain', HTTP_ORIGIN=EVIL
        )

        assert response.status_code == 403
        assert 'refresh_token' not in response.cookies

    def test_sibling_subdomain_refresh_with_cookie_is_rejected_without_rotation(self, client, user):
        refresh = get_tokens_for_user(user)['refresh']
        client.cookies['refresh_token'] = refresh

        response = client.post(
            '/api/auth/refresh', '', content_type='text/plain', HTTP_ORIGIN=SIBLING
        )

        assert response.status_code == 403
        assert 'refresh_token' not in response.cookies
        assert not _is_blacklisted(refresh)

    def test_cross_site_refresh_with_attacker_body_token_does_not_plant_cookie(self, client, user):
        attacker_refresh = get_tokens_for_user(user)['refresh']

        response = client.post(
            '/api/auth/refresh',
            json.dumps({'refresh': attacker_refresh}),
            content_type='text/plain',
            HTTP_ORIGIN=EVIL,
        )

        assert response.status_code == 403
        assert 'refresh_token' not in response.cookies

    def test_sibling_subdomain_logout_is_rejected_and_keeps_session(self, client, user):
        refresh = get_tokens_for_user(user)['refresh']
        client.cookies['refresh_token'] = refresh

        response = client.post(
            '/api/auth/logout', '', content_type='text/plain', HTTP_ORIGIN=SIBLING
        )

        assert response.status_code == 403
        assert 'refresh_token' not in response.cookies
        assert not _is_blacklisted(refresh)

    def test_opaque_null_origin_is_rejected(self, client, user):
        response = client.post(
            '/api/auth/login', _login_body(), content_type='text/plain', HTTP_ORIGIN='null'
        )

        assert response.status_code == 403

    def test_cross_site_fetch_metadata_without_origin_is_rejected(self, client, user):
        response = client.post(
            '/api/auth/login',
            _login_body(),
            content_type='text/plain',
            HTTP_SEC_FETCH_SITE='same-site',
        )

        assert response.status_code == 403

    def test_cross_site_mfa_login_is_rejected(self, client, user):
        set_mfa_temp_cache_data('tmp-token', {'user_id': str(user.id), 'attempts': 0}, timeout=300)

        response = client.post(
            '/api/auth/mfa-login',
            json.dumps({'temp_token': 'tmp-token', 'code': '000000'}),
            content_type='text/plain',
            HTTP_ORIGIN=EVIL,
        )

        assert response.status_code == 403

    def test_cross_site_google_endpoints_are_rejected_before_any_exchange(self, client):
        with (
            patch('accounts.api.api.requests.post') as token_exchange,
            patch('accounts.api.api.id_token.verify_oauth2_token') as verify,
        ):
            callback = client.post(
                '/api/auth/google/callback',
                json.dumps({'code': 'attacker-code', 'state': 'attacker-state'}),
                content_type='text/plain',
                HTTP_ORIGIN=EVIL,
            )
            google = client.post(
                '/api/auth/google',
                json.dumps({'credential': 'attacker-id-token'}),
                content_type='text/plain',
                HTTP_ORIGIN=EVIL,
            )

        assert callback.status_code == 403
        assert google.status_code == 403
        token_exchange.assert_not_called()
        verify.assert_not_called()


@pytest.mark.django_db
class TestLegitimateClientsStillWork:
    def test_same_origin_cookie_refresh_succeeds(self, client, user):
        client.cookies['refresh_token'] = get_tokens_for_user(user)['refresh']

        response = client.post(
            '/api/auth/refresh',
            '',
            content_type='application/json',
            HTTP_ORIGIN='http://testserver',
            HTTP_SEC_FETCH_SITE='same-origin',
        )

        assert response.status_code == 200
        assert response.cookies['refresh_token'].value

    def test_trusted_origin_cookie_refresh_succeeds(self, client, user):
        # 開発時の別ポートのフロントなど、CSRF_TRUSTED_ORIGINS に載ったオリジン
        client.cookies['refresh_token'] = get_tokens_for_user(user)['refresh']

        response = client.post(
            '/api/auth/refresh',
            '',
            content_type='application/json',
            HTTP_ORIGIN=TRUSTED,
            HTTP_SEC_FETCH_SITE='same-site',
        )

        assert response.status_code == 200

    def test_same_origin_login_and_logout_succeed(self, client, user):
        login = client.post(
            '/api/auth/login',
            _login_body(),
            content_type='application/json',
            HTTP_ORIGIN='http://testserver',
        )
        assert login.status_code == 200

        logout = client.post(
            '/api/auth/logout', '', content_type='application/json', HTTP_ORIGIN='http://testserver'
        )
        assert logout.status_code == 200
        assert _is_blacklisted(login.json()['refresh'])

    def test_non_browser_body_refresh_without_origin_succeeds(self, client, user):
        # Capacitor のネイティブ HTTP や CLI は Origin を送らない。CSRF の対象外なので通す
        response = client.post(
            '/api/auth/refresh',
            json.dumps({'refresh': get_tokens_for_user(user)['refresh']}),
            content_type='application/json',
        )

        assert response.status_code == 200
