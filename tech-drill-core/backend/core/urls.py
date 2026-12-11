"""
URL configuration for techdrill project.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.urls import path, re_path
from ninja import NinjaAPI

from accounts.api.api import router as accounts_router
from accounts.api.mfa_api import router as mfa_router
from billing.api import router as billing_router
from billing.services import InsufficientCreditsError
from billing.views import stripe_webhook_view
from drill.api import router as drill_router


def get_api_schema_urls():
    """API docs と OpenAPI schema の公開 URL を環境から決める。"""
    if settings.DEBUG and settings.ENV.upper() != 'PROD':
        return {'docs_url': '/docs', 'openapi_url': '/openapi.json'}

    return {'docs_url': None, 'openapi_url': None}


api = NinjaAPI(
    title='TechDrill API',
    version='1.0.0',
    description='API for TechDrill - Flashcard drills with AI tutoring',
    **get_api_schema_urls(),
)


@api.exception_handler(InsufficientCreditsError)
def insufficient_credits_handler(request, exc: InsufficientCreditsError):
    """AI 呼び出し前の残高不足を 402 と購入導線用の payload に変換する。"""
    return api.create_response(request, exc.to_payload(), status=402)


def health_check(request):
    """コンテナ healthcheck 用の軽量 endpoint を返す。"""
    return JsonResponse({'status': 'ok'})


# Register routers
api.add_router('/auth/', accounts_router)
api.add_router('/auth/mfa/', mfa_router)
api.add_router('/drill/', drill_router)
api.add_router('/billing/', billing_router)

urlpatterns = [
    path('health/', health_check, name='health-check'),
    # Stripe からのサーバー間 POST。NinjaAPI（JWT 認証）の外に置き、末尾スラッシュ有無の両方を受ける
    re_path(r'^api/billing/stripe/webhook/?$', stripe_webhook_view, name='stripe-webhook'),
    path('api/', api.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
