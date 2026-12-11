from datetime import datetime

import pytest
from pydantic import ValidationError

from accounts.schemas import (
    ErrorSchema,
    GoogleAuthSchema,
    PasswordChangeSchema,
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    TokenSchema,
    UserLoginSchema,
    UserSchema,
)


class TestUserLoginSchema:
    def test_valid_user_login_schema(self):
        data = {'email': 'test@example.com', 'password': 'StrongPassword123!'}
        schema = UserLoginSchema(**data)

        assert schema.email == 'test@example.com'
        assert schema.password == 'StrongPassword123!'

    def test_user_login_schema_invalid_email(self):
        data = {'email': 'not-an-email', 'password': 'StrongPassword123!'}

        with pytest.raises(ValidationError) as exc_info:
            UserLoginSchema(**data)

        errors = exc_info.value.errors()
        assert any(error['loc'] == ('email',) for error in errors)

    def test_user_login_schema_missing_fields(self):
        with pytest.raises(ValidationError):
            UserLoginSchema()


class TestTokenSchema:
    def test_valid_token_schema(self):
        data = {
            'access': 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...',
            'refresh': 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...',
        }
        schema = TokenSchema(**data)

        assert schema.access == data['access']
        assert schema.refresh == data['refresh']

    def test_token_schema_missing_fields(self):
        with pytest.raises(ValidationError) as exc_info:
            TokenSchema()

        errors = exc_info.value.errors()
        assert any(error['loc'] == ('access',) for error in errors)
        assert any(error['loc'] == ('refresh',) for error in errors)


class TestUserSchema:
    def test_valid_user_schema_with_avatar(self):
        data = {
            'id': '123e4567-e89b-12d3-a456-426614174000',
            'email': 'test@example.com',
            'full_name': 'Test User',
            'email_verified': True,
            'date_joined': datetime(2025, 1, 1, 12, 0, 0),
            'avatar': 'https://example.com/avatar.jpg',
            'timezone': 'UTC',
            'locale': 'ja',
        }
        schema = UserSchema(**data)

        assert schema.id == data['id']
        assert schema.email == data['email']
        assert schema.full_name == data['full_name']
        assert schema.email_verified == data['email_verified']
        assert schema.date_joined == data['date_joined']
        assert schema.avatar == data['avatar']
        assert schema.locale == 'ja'

    def test_valid_user_schema_without_avatar(self):
        data = {
            'id': '123e4567-e89b-12d3-a456-426614174000',
            'email': 'test@example.com',
            'full_name': 'Test User',
            'email_verified': False,
            'date_joined': datetime(2025, 1, 1, 12, 0, 0),
            'timezone': 'UTC',
            'locale': 'en',
        }
        schema = UserSchema(**data)

        assert schema.avatar is None
        assert schema.locale == 'en'

    def test_user_schema_missing_required_fields(self):
        with pytest.raises(ValidationError) as exc_info:
            UserSchema()

        errors = exc_info.value.errors()
        required_fields = [
            'id',
            'email',
            'full_name',
            'email_verified',
            'date_joined',
            'timezone',
            'locale',
        ]
        for field in required_fields:
            assert any(error['loc'] == (field,) for error in errors)


class TestGoogleAuthSchema:
    def test_valid_google_auth_schema(self):
        data = {
            'credential': (
                'eyJhbGciOiJSUzI1NiIsImtpZCI6IjI4YTQyMWNhZmJlM2RkODg5MjcxZGY5MDBmNDE0ZDFi'
                'MDI5ZGIyZTQiLCJ0eXAiOiJKV1QifQ...'
            )
        }
        schema = GoogleAuthSchema(**data)

        assert schema.credential == data['credential']

    def test_google_auth_schema_missing_credential(self):
        with pytest.raises(ValidationError):
            GoogleAuthSchema()


class TestPasswordResetRequestSchema:
    def test_valid_password_reset_request_schema(self):
        data = {'email': 'test@example.com'}
        schema = PasswordResetRequestSchema(**data)

        assert schema.email == 'test@example.com'

    def test_password_reset_request_schema_invalid_email(self):
        data = {'email': 'invalid-email-format'}

        with pytest.raises(ValidationError) as exc_info:
            PasswordResetRequestSchema(**data)

        errors = exc_info.value.errors()
        assert any(error['loc'] == ('email',) for error in errors)


class TestPasswordResetConfirmSchema:
    def test_valid_password_reset_confirm_schema(self):
        data = {'token': 'test_reset_token_123', 'new_password': 'NewStrongPassword123!'}
        schema = PasswordResetConfirmSchema(**data)

        assert schema.token == 'test_reset_token_123'
        assert schema.new_password == 'NewStrongPassword123!'

    def test_password_reset_confirm_schema_missing_fields(self):
        with pytest.raises(ValidationError) as exc_info:
            PasswordResetConfirmSchema()

        errors = exc_info.value.errors()
        assert any(error['loc'] == ('token',) for error in errors)
        assert any(error['loc'] == ('new_password',) for error in errors)


class TestPasswordChangeSchema:
    def test_valid_password_change_schema(self):
        data = {'current_password': 'CurrentPassword123!', 'new_password': 'NewStrongPassword123!'}
        schema = PasswordChangeSchema(**data)

        assert schema.current_password == 'CurrentPassword123!'
        assert schema.new_password == 'NewStrongPassword123!'

    def test_password_change_schema_missing_fields(self):
        with pytest.raises(ValidationError) as exc_info:
            PasswordChangeSchema()

        errors = exc_info.value.errors()
        assert any(error['loc'] == ('current_password',) for error in errors)
        assert any(error['loc'] == ('new_password',) for error in errors)


class TestErrorSchema:
    def test_valid_error_schema(self):
        data = {'detail': 'An error occurred'}
        schema = ErrorSchema(**data)

        assert schema.detail == 'An error occurred'

    def test_error_schema_missing_detail(self):
        with pytest.raises(ValidationError):
            ErrorSchema()
