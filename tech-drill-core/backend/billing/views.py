from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .webhooks import (
    StripeWebhookConfigurationError,
    StripeWebhookProcessingError,
    StripeWebhookSignatureError,
    process_stripe_webhook,
)


@csrf_exempt
@require_POST
def stripe_webhook_view(request):
    """Stripe 署名で検証する webhook endpoint。

    Stripe はサーバー間で直接 POST し、CSRF cookie / Origin を送らない。
    そのため Django の CSRF 対象から外し、認証 API 用の ``origin_guard`` も通さない。
    代わりに ``Stripe-Signature`` と ``STRIPE_WEBHOOK_SECRET`` の検証を必須にする。
    """
    try:
        result = process_stripe_webhook(
            payload=request.body, signature=request.headers.get('stripe-signature', '')
        )
    except StripeWebhookConfigurationError as exc:
        return JsonResponse({'detail': str(exc)}, status=503)
    except StripeWebhookSignatureError as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    except StripeWebhookProcessingError as exc:
        return JsonResponse({'detail': str(exc)}, status=500)
    return JsonResponse({'received': True, 'action': result.action})
