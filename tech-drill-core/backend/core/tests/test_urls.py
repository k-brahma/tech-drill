from django.conf import settings
from django.test import override_settings

from core.urls import api, get_api_schema_urls, urlpatterns


class TestCoreUrlsApi:
    def test_api_imports_with_current_django_ninja_signature(self):
        """現在の django-ninja で API 初期化が import できる。"""
        assert api.version == '1.0.0'

    @override_settings(DEBUG=True, ENV='DEV')
    def test_api_schema_urls_are_enabled_in_development(self):
        """開発環境では API docs と OpenAPI schema を公開する。"""
        assert get_api_schema_urls() == {
            'docs_url': '/docs',
            'openapi_url': '/openapi.json',
        }

    @override_settings(DEBUG=False, ENV='PROD')
    def test_api_schema_urls_are_disabled_in_production(self):
        """本番環境では API docs と OpenAPI schema を公開しない。"""
        assert get_api_schema_urls() == {'docs_url': None, 'openapi_url': None}

    @override_settings(DEBUG=True, ENV='PROD')
    def test_api_schema_urls_are_disabled_when_env_is_production(self):
        """DEBUG が誤って有効でも ENV=PROD なら公開しない。"""
        assert get_api_schema_urls() == {'docs_url': None, 'openapi_url': None}

    def test_health_check_returns_ok(self, client):
        """healthcheck endpoint が DB に依存せず応答する。"""
        response = client.get('/health/')

        assert response.status_code == 200
        assert response.json() == {'status': 'ok'}


class TestCoreUrlsAdmin:
    def test_admin_url_is_not_registered(self):
        """Django admin の URL を公開しない。"""
        assert all(str(pattern.pattern) != 'admin/' for pattern in urlpatterns)

    def test_admin_app_is_not_installed(self):
        """Django admin 自体を有効化しない。"""
        assert 'django.contrib.admin' not in settings.INSTALLED_APPS

    def test_admin_login_url_returns_not_found(self, client):
        """既知の admin login URL が 404 になる。"""
        response = client.get('/admin/login/?next=/admin/')

        assert response.status_code == 404
