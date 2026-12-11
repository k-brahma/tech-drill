import importlib
import sys


def reload_settings_module():
    sys.modules.pop('core.settings', None)
    settings = importlib.import_module('core.settings')
    return importlib.reload(settings)


def test_prod_defaults_to_amazon_ses(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', 'test-secret')
    monkeypatch.setenv('FIELD_ENCRYPTION_KEY', 'test-field-key')
    monkeypatch.setenv('ENV', 'PROD')
    monkeypatch.delenv('EMAIL_SERVICE_PROVIDER', raising=False)
    monkeypatch.delenv('AWS_SES_REGION', raising=False)
    monkeypatch.delenv('AWS_SES_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('AWS_SES_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('AWS_SES_SESSION_TOKEN', raising=False)
    monkeypatch.delenv('AWS_REGION', raising=False)
    monkeypatch.delenv('AWS_DEFAULT_REGION', raising=False)

    settings = reload_settings_module()

    assert settings.EMAIL_SERVICE_PROVIDER == 'amazon_ses'
    assert settings.EMAIL_BACKEND == 'anymail.backends.amazon_ses.EmailBackend'
    assert 'AMAZON_SES_CLIENT_PARAMS' not in settings.ANYMAIL


def test_prod_uses_amazon_ses_region_when_present(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', 'test-secret')
    monkeypatch.setenv('FIELD_ENCRYPTION_KEY', 'test-field-key')
    monkeypatch.setenv('ENV', 'PROD')
    monkeypatch.setenv('EMAIL_SERVICE_PROVIDER', 'amazon_ses')
    monkeypatch.setenv('AWS_SES_REGION', 'ap-northeast-1')
    monkeypatch.delenv('AWS_SES_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('AWS_SES_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('AWS_SES_SESSION_TOKEN', raising=False)

    settings = reload_settings_module()

    assert settings.ANYMAIL['AMAZON_SES_CLIENT_PARAMS'] == {
        'region_name': 'ap-northeast-1'
    }


def test_prod_uses_dedicated_amazon_ses_credentials_when_present(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', 'test-secret')
    monkeypatch.setenv('FIELD_ENCRYPTION_KEY', 'test-field-key')
    monkeypatch.setenv('ENV', 'PROD')
    monkeypatch.setenv('EMAIL_SERVICE_PROVIDER', 'amazon_ses')
    monkeypatch.setenv('AWS_SES_REGION', 'ap-northeast-1')
    monkeypatch.setenv('AWS_SES_ACCESS_KEY_ID', 'ses-key')
    monkeypatch.setenv('AWS_SES_SECRET_ACCESS_KEY', 'ses-secret')

    settings = reload_settings_module()

    assert settings.ANYMAIL['AMAZON_SES_CLIENT_PARAMS'] == {
        'region_name': 'ap-northeast-1',
        'aws_access_key_id': 'ses-key',
        'aws_secret_access_key': 'ses-secret',
    }


def test_prod_preserves_sendgrid_config_when_selected(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', 'test-secret')
    monkeypatch.setenv('FIELD_ENCRYPTION_KEY', 'test-field-key')
    monkeypatch.setenv('ENV', 'PROD')
    monkeypatch.setenv('EMAIL_SERVICE_PROVIDER', 'sendgrid')
    monkeypatch.setenv('SENDGRID_API_KEY', 'test-key')

    settings = reload_settings_module()

    assert settings.EMAIL_BACKEND == 'anymail.backends.sendgrid.EmailBackend'
    assert settings.ANYMAIL['SENDGRID_API_KEY'] == 'test-key'
