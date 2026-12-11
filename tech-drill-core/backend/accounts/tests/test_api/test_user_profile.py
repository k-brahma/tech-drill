"""ユーザープロフィール API を検証する。"""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from ninja.testing import TestClient

from accounts.api.api import router

User = get_user_model()


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email='test@example.com',
        password='testpass123',
        full_name='Test User',
        email_verified=True,
        timezone='Asia/Tokyo',
        locale='ja',
    )


@pytest.fixture
def client():
    return TestClient(router)


class TestUserProfileUpdate:
    def test_update_profile_full_name(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.patch(
                '/me',
                json={'full_name': 'Updated Name'},
                headers={'Authorization': 'Bearer fake_token'},
            )

            assert response.status_code == 200
            data = response.json()
            assert data['full_name'] == 'Updated Name'
            assert data['timezone'] == 'Asia/Tokyo'
            assert data['locale'] == 'ja'

            # Verify database update
            user.refresh_from_db()
            assert user.full_name == 'Updated Name'

    def test_update_profile_timezone(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.patch(
                '/me',
                json={'timezone': 'America/New_York'},
                headers={'Authorization': 'Bearer fake_token'},
            )

            assert response.status_code == 200
            data = response.json()
            assert data['timezone'] == 'America/New_York'
            assert data['full_name'] == 'Test User'
            assert data['locale'] == 'ja'

            # Verify database update
            user.refresh_from_db()
            assert user.timezone == 'America/New_York'

    def test_update_profile_both_fields(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.patch(
                '/me',
                json={'full_name': 'New Name', 'timezone': 'Europe/London'},
                headers={'Authorization': 'Bearer fake_token'},
            )

            assert response.status_code == 200
            data = response.json()
            assert data['full_name'] == 'New Name'
            assert data['timezone'] == 'Europe/London'
            assert data['locale'] == 'ja'

            # Verify database update
            user.refresh_from_db()
            assert user.full_name == 'New Name'
            assert user.timezone == 'Europe/London'

    def test_update_profile_locale(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.patch(
                '/me', json={'locale': 'en'}, headers={'Authorization': 'Bearer fake_token'}
            )

            assert response.status_code == 200
            data = response.json()
            assert data['locale'] == 'en'
            assert data['timezone'] == 'Asia/Tokyo'

            user.refresh_from_db()
            assert user.locale == 'en'

    def test_update_profile_rejects_unsupported_locale(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.patch(
                '/me', json={'locale': 'es'}, headers={'Authorization': 'Bearer fake_token'}
            )

            assert response.status_code == 400

    def test_update_profile_unauthenticated(self, client):
        response = client.patch(
            '/me',
            json={'full_name': 'Should Fail'},
        )
        assert response.status_code == 401

    def test_get_user_includes_timezone(self, client, user):
        with patch('accounts.api.api.auth_bearer.authenticate') as mock_auth:
            mock_auth.return_value = user

            response = client.get('/me', headers={'Authorization': 'Bearer fake_token'})

            assert response.status_code == 200
            data = response.json()
            assert 'timezone' in data
            assert data['timezone'] == 'Asia/Tokyo'
            assert data['locale'] == 'ja'
