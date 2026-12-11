import logging

import jwt
from django.conf import settings
from ninja.errors import HttpError
from ninja.security import HttpBearer
from ninja_jwt.authentication import JWTAuth
from ninja_jwt.exceptions import TokenError
from ninja_jwt.tokens import RefreshToken

from .account_deletion import is_account_purged

logger = logging.getLogger(__name__)


def _is_purged_account_token(token) -> bool:
    try:
        payload = jwt.decode(
            token,
            settings.NINJA_JWT.get('SIGNING_KEY', settings.SECRET_KEY),
            algorithms=[settings.NINJA_JWT.get('ALGORITHM', 'HS256')],
            options={'verify_exp': False},
        )
    except jwt.PyJWTError:
        return False

    user_id = payload.get('user_id')
    if not user_id:
        return False

    return is_account_purged(user_id)


class AuthBearer(HttpBearer):
    def authenticate(self, request, token):
        logger.debug('Auth attempt')
        jwt_auth = JWTAuth()
        try:
            user = jwt_auth.authenticate(request, token)
            logger.debug('Auth successful for user: %s', user.email if user else 'None')
            return user
        except Exception as e:
            logger.debug('Auth failed with error: %s', str(e))
            if _is_purged_account_token(token):
                raise HttpError(401, 'account_deleted')
            return None


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        'refresh': str(refresh),
        'access': str(refresh.access_token),
    }


def blacklist_refresh_token(raw_refresh: str) -> bool:
    """渡された refresh トークンを blacklist し、以後の再利用を無効化する。

    ``ninja_jwt.token_blacklist`` を用いてサーバー側で失効させる。ログアウトと
    リフレッシュ時のローテーションの両方から使う共通の失効手段であり、これが
    存在しないと漏洩・使い回された refresh トークンを自然失効まで止められない。

    :param raw_refresh: クライアントから提示された raw な refresh トークン文字列。
    :return: 実際に blacklist できたら ``True``。既に無効・期限切れ・blacklist 済み
        などで対象にできなければ ``False``（冪等に扱えるよう例外にしない）。
    """
    try:
        RefreshToken(raw_refresh).blacklist()
    except TokenError:
        return False
    return True
