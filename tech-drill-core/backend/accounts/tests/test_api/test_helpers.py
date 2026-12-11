"""accounts API helper 関数の挙動を検証する。"""

from unittest.mock import patch

import pytest
from django.conf import settings
from ninja.errors import HttpError

from accounts.api.api import _resolve_google_redirect_uri, _send_templated_email


def test_send_templated_email_renders_text_and_html_templates():
    with patch(
        'accounts.api.api.render_to_string',
        side_effect=['text body', '<p>html body</p>'],
    ) as mock_render:
        with patch('accounts.api.api.send_mail') as mock_send_mail:
            _send_templated_email(
                subject='Subject',
                template_base='emails/test_template',
                context={'name': 'User'},
                recipient_email='user@example.com',
            )

    assert mock_render.call_count == 2
    mock_send_mail.assert_called_once_with(
        subject='Subject',
        message='text body',
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=['user@example.com'],
        fail_silently=False,
        html_message='<p>html body</p>',
    )


@pytest.mark.parametrize(
    ('redirect_uri', 'expected'),
    [
        (None, 'http://localhost:5173/auth/google/callback'),
        ('com.techdrill.app://auth/google/callback', 'com.techdrill.app://auth/google/callback'),
    ],
)
def test_resolve_google_redirect_uri_accepts_allowed_values(settings, redirect_uri, expected):
    settings.GOOGLE_REDIRECT_URI = 'http://localhost:5173/auth/google/callback'
    settings.GOOGLE_ALLOWED_REDIRECT_URIS = [
        'http://localhost:5173/auth/google/callback',
        'com.techdrill.app://auth/google/callback',
    ]

    assert _resolve_google_redirect_uri(redirect_uri) == expected


def test_resolve_google_redirect_uri_rejects_unsupported_value(settings):
    settings.GOOGLE_REDIRECT_URI = 'http://localhost:5173/auth/google/callback'
    settings.GOOGLE_ALLOWED_REDIRECT_URIS = ['http://localhost:5173/auth/google/callback']

    with pytest.raises(HttpError) as exc_info:
        _resolve_google_redirect_uri('https://malicious.example.com/callback')

    assert exc_info.value.status_code == 400
