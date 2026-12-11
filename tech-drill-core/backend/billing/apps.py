from django.apps import AppConfig


class BillingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'billing'

    def ready(self):
        # signal receiver の登録はアプリ読み込み完了後でないと User model を解決できない
        from . import signals  # noqa: F401, PLC0415
