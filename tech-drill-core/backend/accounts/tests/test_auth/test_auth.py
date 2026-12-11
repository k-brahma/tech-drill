from unittest.mock import Mock, patch

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from ninja.errors import HttpError
from ninja_jwt.tokens import RefreshToken

from accounts.auth import AuthBearer, get_tokens_for_user
from accounts.models import AccountDeletionAuditLog

User = get_user_model()


@pytest.mark.django_db
class TestAuthBearer:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='test@example.com', password='testpassword123')

    @pytest.fixture
    def request_factory(self):
        return RequestFactory()

    @pytest.fixture
    def auth_bearer(self):
        return AuthBearer()

    def test_authenticate_with_valid_token(self, user, request_factory, auth_bearer):
        request = request_factory.get('/test')
        token = RefreshToken.for_user(user).access_token

        with patch('ninja_jwt.authentication.JWTAuth.authenticate') as mock_authenticate:
            mock_authenticate.return_value = user

            result = auth_bearer.authenticate(request, str(token))

            assert result == user
            mock_authenticate.assert_called_once_with(request, str(token))

    def test_authenticate_with_invalid_token(self, request_factory, auth_bearer):
        request = request_factory.get('/test')
        invalid_token = 'invalid.token.here'

        with patch('ninja_jwt.authentication.JWTAuth.authenticate') as mock_authenticate:
            mock_authenticate.side_effect = Exception('Invalid token')

            result = auth_bearer.authenticate(request, invalid_token)

            assert result is None
            mock_authenticate.assert_called_once_with(request, invalid_token)

    def test_authenticate_creates_jwt_auth_instance(self, request_factory, auth_bearer):
        request = request_factory.get('/test')
        token = 'some.token.here'

        with patch('accounts.auth.JWTAuth') as MockJWTAuth:
            mock_jwt_auth_instance = Mock()
            MockJWTAuth.return_value = mock_jwt_auth_instance
            mock_jwt_auth_instance.authenticate.return_value = Mock()

            auth_bearer.authenticate(request, token)

            MockJWTAuth.assert_called_once()
            mock_jwt_auth_instance.authenticate.assert_called_once_with(request, token)

    def test_authenticate_reports_deleted_account_token(self, user, request_factory, auth_bearer):
        request = request_factory.get('/test')
        token = str(RefreshToken.for_user(user).access_token)
        user_id = str(user.id)
        user.delete()
        AccountDeletionAuditLog.objects.create(
            user_id_text=user_id,
            event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED,
        )

        with pytest.raises(HttpError) as exc_info:
            auth_bearer.authenticate(request, token)

        assert exc_info.value.status_code == 401
        assert exc_info.value.message == 'account_deleted'


@pytest.mark.django_db
class TestGetTokensForUser:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='test@example.com', password='testpassword123')

    def test_get_tokens_for_user_returns_dict(self, user):
        tokens = get_tokens_for_user(user)

        assert isinstance(tokens, dict)
        assert 'refresh' in tokens
        assert 'access' in tokens

    def test_get_tokens_for_user_returns_valid_tokens(self, user):
        tokens = get_tokens_for_user(user)

        assert isinstance(tokens['refresh'], str)
        assert isinstance(tokens['access'], str)
        assert len(tokens['refresh']) > 0
        assert len(tokens['access']) > 0

    def test_get_tokens_for_user_creates_valid_refresh_token(self, user):
        tokens = get_tokens_for_user(user)

        refresh_token = RefreshToken(tokens['refresh'])
        assert refresh_token['user_id'] == str(user.id)

    def test_get_tokens_for_user_creates_different_tokens_for_different_users(self):
        user1 = User.objects.create_user(email='user1@example.com', password='password123')
        user2 = User.objects.create_user(email='user2@example.com', password='password123')

        tokens1 = get_tokens_for_user(user1)
        tokens2 = get_tokens_for_user(user2)

        assert tokens1['refresh'] != tokens2['refresh']
        assert tokens1['access'] != tokens2['access']

    def test_get_tokens_for_user_with_mock(self, user):
        with patch('accounts.auth.RefreshToken.for_user') as mock_for_user:
            mock_refresh = Mock()
            mock_access = Mock()
            mock_refresh.access_token = mock_access
            mock_for_user.return_value = mock_refresh

            mock_refresh.__str__ = Mock(return_value='mock_refresh_token')
            mock_access.__str__ = Mock(return_value='mock_access_token')

            tokens = get_tokens_for_user(user)

            assert tokens == {'refresh': 'mock_refresh_token', 'access': 'mock_access_token'}
            mock_for_user.assert_called_once_with(user)
