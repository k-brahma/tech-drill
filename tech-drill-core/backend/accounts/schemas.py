import uuid
from datetime import datetime
from typing import Optional

from ninja import Schema
from pydantic import EmailStr


class UserLoginSchema(Schema):
    email: EmailStr
    password: str


class TokenSchema(Schema):
    access: str
    refresh: str
    user: Optional['UserSchema'] = None


class UserSchema(Schema):
    id: str
    email: str
    full_name: str
    email_verified: bool
    date_joined: datetime
    avatar: Optional[str] = None
    timezone: str
    locale: str
    oauth_provider: Optional[str] = None
    has_usable_password: bool = False


class GoogleAuthSchema(Schema):
    credential: str


class RefreshTokenSchema(Schema):
    refresh: str


class GoogleCallbackSchema(Schema):
    code: str
    state: Optional[str] = None
    redirect_uri: Optional[str] = None


class PasswordResetRequestSchema(Schema):
    email: EmailStr


class PasswordResetConfirmSchema(Schema):
    token: str
    new_password: str


class PasswordChangeSchema(Schema):
    current_password: str
    new_password: str


class UserUpdateSchema(Schema):
    full_name: Optional[str] = None
    timezone: Optional[str] = None
    locale: Optional[str] = None


class UserDeleteSchema(Schema):
    confirmation_email: EmailStr


class UserDeleteConfirmSchema(Schema):
    token: str


class MFARequiredSchema(Schema):
    requires_mfa: bool
    temp_token: str
    message: str


class ErrorSchema(Schema):
    detail: str


class APIKeySchema(Schema):
    id: uuid.UUID
    name: str
    suffix: str
    is_active: bool
    created_at: datetime
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class APIKeyCreateSchema(Schema):
    name: str
    expires_at: Optional[datetime] = None
