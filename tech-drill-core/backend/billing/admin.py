from django.contrib import admin

from .models import (
    CreditBalance,
    CreditLedgerEntry,
    PurchaseTransaction,
    StripeCheckoutSession,
    StripeCustomer,
    StripeWebhookEvent,
    Subscription,
)


@admin.register(CreditLedgerEntry)
class CreditLedgerEntryAdmin(admin.ModelAdmin):
    """台帳は追記専用。管理画面からは閲覧のみ（付与は grant_credits コマンドで行う）。"""

    list_display = ('created_at', 'user_id_snapshot', 'kind', 'amount', 'source_type')
    list_filter = ('kind',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(
    [
        CreditBalance,
        StripeCustomer,
        Subscription,
        StripeCheckoutSession,
        PurchaseTransaction,
        StripeWebhookEvent,
    ]
)
