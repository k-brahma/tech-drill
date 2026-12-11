from ninja.security import APIKeyHeader

from accounts.models import APIKey


class APIKeyAuth(APIKeyHeader):
    param_name = 'X-API-Key'

    def authenticate(self, request, key):
        try:
            api_key = APIKey.objects.select_related('user').get(key=key)
            if not api_key.is_valid():
                return None
            return api_key.user
        except APIKey.DoesNotExist:
            return None
