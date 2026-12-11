import logging
import secrets
import urllib.parse
from datetime import timedelta

import pyotp
import requests
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from ninja import Body, Router, Schema, Status
from ninja.errors import HttpError
from ninja.throttling import AnonRateThrottle
from ninja_jwt.exceptions import TokenError
from ninja_jwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from ninja_jwt.tokens import RefreshToken

from billing.services import has_renewing_subscription

from ..account_deletion import (
    AccountDeletionError,
    AccountPurgeFailed,
    DeletionResendTooSoon,
    DeletionTokenWrongUser,
    delete_account_now,
    invalidate_request,
    is_account_purged,
    record_audit,
    request_deletion_email,
    verify_deletion_token,
)
from ..auth import AuthBearer, blacklist_refresh_token, get_tokens_for_user
from ..mfa_temp_tokens import (
    delete_mfa_temp_cache_data,
    get_mfa_temp_cache_data,
    set_mfa_temp_cache_data,
)
from ..models import AccountDeletionAuditLog, CustomUser, MFASettings
from ..origin_guard import reject_cross_site_request
from ..schemas import (
    ErrorSchema,
    GoogleAuthSchema,
    GoogleCallbackSchema,
    MFARequiredSchema,
    PasswordChangeSchema,
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    TokenSchema,
    UserDeleteConfirmSchema,
    UserDeleteSchema,
    UserLoginSchema,
    UserSchema,
    UserUpdateSchema,
)
from .api_key_api import router as api_key_router

logger = logging.getLogger(__name__)

SUBSCRIPTION_ACTIVE_DELETION_MESSAGE = (
    'サブスクリプションが継続中です。課金画面の「サブスクリプションの管理」から解約してから、'
    'アカウントを削除してください。'
)

router = Router()
router.add_router('/api-keys', api_key_router, tags=['API Keys'])
auth_bearer = AuthBearer()


# Brute-force / abuse protection for unauthenticated auth endpoints.
# Throttling is keyed per client IP and backed by the configured cache
# (Redis in production, in-memory locally). Rates come from settings so they
# can be tuned via environment variables. An empty rate disables throttling
# (the default outside production), which keeps the test suite unaffected.
def _ip_throttle(rate: str):
    return [AnonRateThrottle(rate)] if rate else []


login_throttle = _ip_throttle(settings.THROTTLE_LOGIN_RATE)
password_reset_throttle = _ip_throttle(settings.THROTTLE_PASSWORD_RESET_RATE)
refresh_throttle = _ip_throttle(settings.THROTTLE_REFRESH_RATE)


def _refresh_cookie_max_age() -> int:
    return int(settings.NINJA_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())


def _set_refresh_cookie(response: HttpResponse, refresh: str) -> None:
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        refresh,
        max_age=_refresh_cookie_max_age(),
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.ENV == 'PROD',
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def _delete_refresh_cookie(response: HttpResponse) -> None:
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def _token_response(response: HttpResponse, tokens: dict) -> dict:
    _set_refresh_cookie(response, tokens['refresh'])
    return tokens


def _refresh_from_request(request, data: dict | None) -> str:
    if isinstance(data, dict) and data.get('refresh'):
        return data['refresh']
    return request.COOKIES.get(settings.REFRESH_COOKIE_NAME, '')


def _client_ip(request) -> str | None:
    """クライアント IP を解決する。

    用途は audit log の参考情報のみ。``X-Forwarded-For`` は信頼できるリバースプロキシ
    （nginx）の背後にいる前提で先頭要素を採用する。前段が無い経路では詐称されうるため、
    アクセス制御などのセキュリティ判断には使わない。
    """
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def _send_templated_email(
    *,
    subject: str,
    template_base: str,
    context: dict,
    recipient_email: str,
) -> None:
    send_mail(
        subject=subject,
        message=render_to_string(f'{template_base}.txt', context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient_email],
        fail_silently=False,
        html_message=render_to_string(f'{template_base}.html', context),
    )


# Google OAuth の CSRF 対策用 state（RFC 6749 §10.12）。/google/login で発行して
# キャッシュに載せ、同じ値を httpOnly Cookie にも入れてフローを始めたブラウザに結び付ける。
# コールバックでは「送られた state が Cookie と一致し、かつサーバーが発行した未使用の
# state か」を確かめてから 1 回だけ消費する。キャッシュだけだと、攻撃者が自分で得た
# code と state を被害者のブラウザに踏ませて、攻撃者のアカウントでログインさせられる。
GOOGLE_OAUTH_STATE_PREFIX = 'google_oauth_state:'
GOOGLE_OAUTH_STATE_TTL_SECONDS = 600
GOOGLE_OAUTH_STATE_COOKIE_NAME = 'google_oauth_state'
# SvelteKit の /auth/google/callback ページがこの API に code と state を POST する。
# Cookie はその POST にだけ付けばよい。
GOOGLE_OAUTH_STATE_COOKIE_PATH = '/api/auth/google/callback'
# Google からの戻りはサイトを跨ぐトップレベル遷移なので、Strict ではなく Lax にする。
GOOGLE_OAUTH_STATE_COOKIE_SAMESITE = 'Lax'


def _issue_google_oauth_state() -> str:
    """Google OAuth 用の state を発行し、単回使用でキャッシュに保存する。"""
    state = secrets.token_urlsafe(32)
    cache.set(f'{GOOGLE_OAUTH_STATE_PREFIX}{state}', True, timeout=GOOGLE_OAUTH_STATE_TTL_SECONDS)
    return state


def _set_google_oauth_state_cookie(response: HttpResponse, state: str) -> None:
    """発行した state を、フローを始めたブラウザの httpOnly Cookie に結び付ける。"""
    response.set_cookie(
        GOOGLE_OAUTH_STATE_COOKIE_NAME,
        state,
        max_age=GOOGLE_OAUTH_STATE_TTL_SECONDS,
        path=GOOGLE_OAUTH_STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.ENV == 'PROD',
        samesite=GOOGLE_OAUTH_STATE_COOKIE_SAMESITE,
    )


def _delete_google_oauth_state_cookie(response: HttpResponse) -> None:
    response.delete_cookie(
        GOOGLE_OAUTH_STATE_COOKIE_NAME,
        path=GOOGLE_OAUTH_STATE_COOKIE_PATH,
        samesite=GOOGLE_OAUTH_STATE_COOKIE_SAMESITE,
    )


def _consume_google_oauth_state(state: str | None, bound_state: str | None) -> bool:
    """コールバックで受け取った state を検証し、単回使用で消費する。

    :param state: コールバックが受け取った state。
    :param bound_state: フローを始めたブラウザの Cookie に入っている state。
    :return: Cookie と一致し、サーバーが発行済みで未使用の state なら ``True``。
        Cookie が無い・一致しない・未知・期限切れ・使用済みなら ``False``。
        Cookie と一致しないときはキャッシュを消費しない（同じブラウザで進行中の
        正規のフローを、踏まされた URL で潰さないため）。
    """
    if not state or not bound_state:
        return False
    if not secrets.compare_digest(state.encode(), bound_state.encode()):
        return False
    key = f'{GOOGLE_OAUTH_STATE_PREFIX}{state}'
    if cache.get(key) is None:
        return False
    cache.delete(key)
    return True


def _resolve_google_redirect_uri(redirect_uri: str | None) -> str:
    resolved_redirect_uri = redirect_uri or settings.GOOGLE_REDIRECT_URI
    allowed_redirect_uris = set(settings.GOOGLE_ALLOWED_REDIRECT_URIS)
    allowed_redirect_uris.add(settings.GOOGLE_REDIRECT_URI)

    if resolved_redirect_uri not in allowed_redirect_uris:
        raise HttpError(400, 'Unsupported Google redirect URI')

    return resolved_redirect_uri


def _grant_initial_credits_if_verified(user: CustomUser) -> None:
    """何もしない。

    初期クレジットはメール認証の有無に関係なく ``billing`` 側で付与する
    （新規ユーザーは作成時の signal、既存ユーザーは残高を最初に参照したとき）。
    """


def _revoke_all_refresh_tokens(user: CustomUser) -> None:
    """ユーザーに発行済みの refresh トークンをすべて blacklist する（全端末のセッション失効）。"""
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


def _resolve_google_user(*, google_id: str, email: str, email_verified: bool) -> CustomUser:
    """Google で確認できた本人に対応する既存ユーザーを返す（新規作成はしない）。

    tech-drill は公開登録を止めているため、Google ログインも新規アカウントは作らず、
    既存アカウントへのサインイン／連携だけを行う。乗っ取り対策の規則は
    medical-receipt-ai の Google 連携修正（``dcad097``）と同じ:

    - Google がメールアドレスを確認していなければ、連携もサインインもしない。
    - 連携済みのユーザーは Google の ``sub`` で探す（メールは再割り当てされうるため）。
    - メールが一致しても、別の ``sub`` に連携済みのアカウントには入れない。
    - メール未確認の既存アカウントに連携するときは、そのアカウントのパスワードと
      発行済みセッション（refresh トークン）を無効にする。未確認のアカウントは、
      メールの持ち主ではない第三者が先回りで登録したものかもしれず、パスワードを
      残したまま連携すると、その第三者が被害者になりすませてしまうため。

    :raises HttpError: メール未確認（400）、対応する登録済みアカウントが無い（403）、
        別の Google アカウントへ連携済みのメール（400）のいずれか。
    """
    if email_verified is not True:
        raise HttpError(400, 'Google account email is not verified')

    user = CustomUser.objects.filter(google_id=google_id).first()
    if user:
        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=['email_verified'])
        return user

    user = CustomUser.objects.filter(email=email).first()
    if user is None:
        raise HttpError(403, 'Account registration is disabled')
    if user.google_id:
        raise HttpError(400, 'This email is linked to a different Google account')

    with transaction.atomic():
        user.google_id = google_id
        user.oauth_provider = 'google'
        if not user.email_verified:
            user.set_unusable_password()
            user.email_verification_token = None
            user.password_reset_token = None
            user.email_verified = True
            _revoke_all_refresh_tokens(user)
            logger.warning(
                'Linked Google to an unverified account; password and sessions revoked: user_id=%s',
                user.id,
            )
        user.save()
    return user


def _google_oauth_error_payload(response) -> dict:
    """Google OAuth 失敗レスポンスからログに残してよい要素だけを抜き出す。"""

    if response is None:
        return {}

    payload = {'status_code': response.status_code}
    try:
        body = response.json()
    except ValueError:
        payload['body'] = response.text[:300]
        return payload

    for key in ('error', 'error_description'):
        if key in body:
            payload[key] = body[key]
    return payload


@router.post('/register', response={403: ErrorSchema})
def register(request):
    """公開アカウント登録を拒否する。"""
    raise HttpError(403, 'Account registration is disabled')


@router.post(
    '/login',
    response={200: TokenSchema, 202: MFARequiredSchema, 401: ErrorSchema},
    throttle=login_throttle,
)
def login(request, response: HttpResponse, data: UserLoginSchema):
    reject_cross_site_request(request)
    user = authenticate(request, username=data.email, password=data.password)

    if not user:
        raise HttpError(401, 'Invalid credentials')

    if not user.is_active:
        raise HttpError(401, 'Account is inactive')

    if not user.email_verified:
        raise HttpError(401, 'Please verify your email before logging in')

    # MFAチェック
    try:
        mfa_settings = user.mfa_settings
        if mfa_settings.is_enabled:
            # 一時トークン生成
            temp_token = secrets.token_urlsafe(32)

            # キャッシュに保存（5分間）
            set_mfa_temp_cache_data(
                temp_token,
                {'user_id': str(user.id), 'attempts': 0},
                timeout=300,
            )

            return Status(
                202,
                {
                    'requires_mfa': True,
                    'temp_token': temp_token,
                    'message': 'Please enter your 2FA code',
                },
            )
    except MFASettings.DoesNotExist:
        pass

    # 通常のログイン処理
    return _token_response(response, get_tokens_for_user(user))


class MFALoginRequest(Schema):
    temp_token: str
    code: str


@router.post(
    '/mfa-login',
    response={200: TokenSchema, 400: ErrorSchema, 401: ErrorSchema},
    throttle=login_throttle,
)
def mfa_login(request, response: HttpResponse, data: MFALoginRequest):
    """MFA認証でログインを完了する。

    ログイン段階で発行した一時トークンに紐づくユーザーを特定し、TOTP または
    バックアップコードを検証して本物の JWT を払い出す。

    - 一時トークンは検証成功（バックアップコード使用を含む）で必ず破棄し、再利用を防ぐ。
    - 失敗時は一時トークン単位で試行回数を加算し、上限に達したら破棄する。
    - 一時トークンやコード値はログへ出さない（漏洩防止）。
    """
    reject_cross_site_request(request)
    cached_data = get_mfa_temp_cache_data(data.temp_token)

    # 未発行・期限切れ・破損データ（dict 以外）はすべて無効トークン扱いにする。
    if not isinstance(cached_data, dict):
        if cached_data is not None:
            delete_mfa_temp_cache_data(data.temp_token)
        raise HttpError(401, 'Invalid or expired token')

    # 試行回数制限
    if cached_data.get('attempts', 0) >= 3:
        delete_mfa_temp_cache_data(data.temp_token)
        logger.warning('Too many MFA attempts for user_id: %s', cached_data.get('user_id'))
        raise HttpError(401, 'Too many attempts')

    # ユーザー取得
    try:
        user = CustomUser.objects.get(id=cached_data['user_id'])
        mfa_settings = user.mfa_settings
    except (CustomUser.DoesNotExist, MFASettings.DoesNotExist):
        raise HttpError(401, 'Invalid request')

    # TOTP を優先検証し、無効なときのみバックアップコードを消費する（短絡評価）。
    # 先にバックアップコードを評価すると、正しい TOTP でもコードを無駄消費してしまう。
    totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
    is_totp_valid = totp.verify(data.code, valid_window=1)
    is_backup_valid = False
    if not is_totp_valid:
        is_backup_valid = mfa_settings.consume_backup_code(data.code)

    if is_totp_valid or is_backup_valid:
        # 成功：キャッシュクリアしてトークン返却
        delete_mfa_temp_cache_data(data.temp_token)
        tokens = get_tokens_for_user(user)

        # userフィールドを追加（通常のログインと一致させるため）
        tokens['user'] = UserSchema(
            id=str(user.id),
            email=user.email,
            full_name=user.full_name or '',
            email_verified=user.email_verified,
            date_joined=user.date_joined,
            avatar=user.avatar.url if user.avatar else None,
            timezone=user.timezone,
            locale=user.locale,
        ).dict()

        # バックアップコード使用時の警告
        if is_backup_valid:
            tokens['warning'] = 'Backup code used. Consider regenerating codes.'

        return _token_response(response, tokens)

    # 失敗：試行回数を増やす（一時トークンの有効期限は延長しない）
    cached_data['attempts'] = cached_data.get('attempts', 0) + 1
    set_mfa_temp_cache_data(data.temp_token, cached_data, timeout=300)

    logger.warning(
        'MFA validation failed for user %s. attempts=%s',
        user.email,
        cached_data['attempts'],
    )

    raise HttpError(401, 'Invalid verification code')


@router.post('/refresh', response={200: TokenSchema, 401: ErrorSchema}, throttle=refresh_throttle)
def refresh_token(request, response: HttpResponse, data: dict | None = Body(None)):
    """access トークンを refresh トークンで再発行し、提示された refresh をローテーションする。

    セキュリティ上の要点:

    - 提示された refresh トークンは新ペア発行後に必ず blacklist し、**同じ refresh の
      再利用（リプレイ）を封じる**。これが無いと漏洩トークンを自然失効まで止められない。
    - トークンの検証失敗（署名不正・期限切れ・blacklist 済み）は内部例外文字列を
      返さず、一律 ``Invalid refresh token`` に丸める（情報漏洩防止）。
    """
    reject_cross_site_request(request)
    raw_refresh = _refresh_from_request(request, data)
    if not raw_refresh:
        raise HttpError(401, 'No refresh token')

    try:
        incoming = RefreshToken(raw_refresh)
    except TokenError:
        raise HttpError(401, 'Invalid refresh token')

    user_id = incoming.get('user_id')
    try:
        user = CustomUser.objects.get(id=user_id)
    except CustomUser.DoesNotExist:
        if is_account_purged(user_id):
            raise HttpError(401, 'account_deleted')
        raise HttpError(401, 'Invalid refresh token')

    # 先に新ペアを発行し、その後で旧トークンを失効させる（ローテーション）。
    new_tokens = get_tokens_for_user(user)
    blacklist_refresh_token(raw_refresh)

    result = TokenSchema(
        access=new_tokens['access'],
        refresh=new_tokens['refresh'],
        user=UserSchema(
            id=str(user.id),
            email=user.email,
            full_name=user.full_name or '',
            email_verified=user.email_verified,
            date_joined=user.date_joined,
            avatar=user.avatar.url if user.avatar else None,
            timezone=user.timezone,
            locale=user.locale,
        ),
    )
    _set_refresh_cookie(response, new_tokens['refresh'])
    return result


@router.post('/logout', response={200: dict}, auth=None, throttle=refresh_throttle)
def logout(request, response: HttpResponse, data: dict | None = Body(None)):
    """提示された refresh トークンをサーバー側で失効（blacklist）させる。

    JWT はステートレスなので、ログアウトを「トークンを捨てるだけ」で終わらせると
    漏洩済みトークンが自然失効まで有効なままになる。ここで blacklist することで、
    ログアウト後の refresh 再利用を確実に無効化する。

    - 認証は要求しない（access が既に失効していてもログアウトできるようにするため）。
    - 冪等: 無効・失効済みトークンでも 200 を返す（列挙を避け、二重ログアウトも許容）。
    """
    reject_cross_site_request(request)
    raw_refresh = _refresh_from_request(request, data)
    if raw_refresh:
        blacklist_refresh_token(raw_refresh)
    _delete_refresh_cookie(response)
    return {'message': 'Logged out'}


@router.post('/google', response={200: TokenSchema, 400: ErrorSchema, 403: ErrorSchema})
def google_auth(request, response: HttpResponse, data: GoogleAuthSchema):
    reject_cross_site_request(request)
    try:
        # Verify the Google ID token
        idinfo = id_token.verify_oauth2_token(
            data.credential, google_requests.Request(), settings.GOOGLE_CLIENT_ID
        )

        user = _resolve_google_user(
            google_id=idinfo['sub'],
            email=idinfo['email'],
            email_verified=idinfo.get('email_verified') is True,
        )
        return _token_response(response, get_tokens_for_user(user))

    except ValueError:
        raise HttpError(400, 'Invalid Google token')


@router.get('/me', auth=auth_bearer, response=UserSchema)
def get_current_user(request):
    return UserSchema(
        id=str(request.auth.id),
        email=request.auth.email,
        full_name=request.auth.full_name,
        email_verified=request.auth.email_verified,
        date_joined=request.auth.date_joined,
        avatar=request.auth.avatar.url if request.auth.avatar else None,
        timezone=request.auth.timezone,
        locale=request.auth.locale,
        oauth_provider=request.auth.oauth_provider,
        has_usable_password=request.auth.has_usable_password(),
    )


@router.patch('/me', auth=auth_bearer, response=UserSchema)
def update_current_user(request, data: UserUpdateSchema):
    user = request.auth

    if data.full_name is not None:
        user.full_name = data.full_name

    if data.timezone is not None:
        user.timezone = data.timezone

    if data.locale is not None:
        if data.locale not in {'ja', 'en'}:
            raise HttpError(400, 'Unsupported locale')
        user.locale = data.locale

    user.save()

    return UserSchema(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        email_verified=user.email_verified,
        date_joined=user.date_joined,
        avatar=user.avatar.url if user.avatar else None,
        timezone=user.timezone,
        locale=user.locale,
        oauth_provider=user.oauth_provider,
        has_usable_password=user.has_usable_password(),
    )


@router.post(
    '/me/delete-request',
    auth=auth_bearer,
    response={200: dict, 400: ErrorSchema, 429: ErrorSchema},
)
def request_current_user_deletion(request, data: UserDeleteSchema):
    """削除確認メールを送る。ログイン必須。この時点ではまだ削除しない。

    - 確認用に登録メールアドレスの再入力を求める（誤操作防止）。
    - 直近の確認メール送信から一定時間内は再送しない（簡易レート制限）。

    パスワードや MFA は要求しない（仕様: パスワード / OAuth で分岐しない）。
    本人確認はメールで届くリンク（確認トークン）で行う。
    """
    user = request.auth

    # 大文字小文字差で弾かれないよう casefold で比較する（確認用の誤操作防止チェック）。
    if data.confirmation_email.casefold() != user.email.casefold():
        raise HttpError(400, 'Confirmation email does not match')
    # 削除後も Stripe の請求が続かないよう、更新が続くサブスクリプションは先に解約してもらう
    if has_renewing_subscription(user):
        raise HttpError(400, SUBSCRIPTION_ACTIVE_DELETION_MESSAGE)

    # ユーザー行をロックして再送判定とトークン発行を直列化する（並行 POST 対策）。
    try:
        token, deletion_request = request_deletion_email(
            user,
            ip=_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
        )
    except DeletionResendTooSoon:
        record_audit(
            str(user.id),
            AccountDeletionAuditLog.RATE_LIMITED,
            {'ip': _client_ip(request)},
        )
        raise HttpError(429, 'Please wait before requesting another confirmation email')

    delete_url = f'{settings.FRONTEND_URL}/account/delete/confirm/{token}'

    try:
        _send_templated_email(
            subject='Confirm account deletion for TechDrill',
            template_base='accounts/account_delete',
            context={
                'full_name': user.full_name,
                'delete_url': delete_url,
            },
            recipient_email=user.email,
        )
        # 生トークンを含む URL はログに残さない（削除リンクの実質的な永続化を避ける）。
        logger.info('Account deletion confirmation email sent for user %s', user.id)
    except Exception as e:
        # メール未達なのに有効トークンと再送制限だけが残らないよう、発行した1件だけ無効化する。
        logger.error('Failed to send account deletion confirmation email: %s', str(e))
        invalidate_request(deletion_request)
        raise HttpError(400, 'Failed to send confirmation email')

    return {'message': 'Account deletion confirmation email sent'}


@router.post(
    '/me/delete-confirm/validate',
    auth=auth_bearer,
    response={200: dict, 403: ErrorSchema, 404: ErrorSchema},
)
def validate_current_user_deletion_token(request, data: UserDeleteConfirmSchema):
    """削除確認トークンが現在のログインユーザーで利用可能かを確認する。"""
    try:
        verify_deletion_token(data.token, request.auth)
    except DeletionTokenWrongUser as e:
        raise HttpError(403, str(e))
    except AccountDeletionError as e:
        raise HttpError(404, str(e))

    return {'valid': True}


@router.post(
    '/me/delete-confirm',
    auth=auth_bearer,
    response={200: dict, 400: ErrorSchema, 403: ErrorSchema, 500: ErrorSchema},
)
def confirm_current_user_deletion(request, response: HttpResponse, data: UserDeleteConfirmSchema):
    """確認トークンを消費し、アカウントを即時に物理削除する。ログイン必須。

    トークンが正しくても、ログイン中ユーザーがトークン発行先と一致しなければ拒否する。
    確認メールの送信後にサブスクリプションへ加入した場合もあるため、更新が続く
    サブスクリプションの有無をここでも確かめる。削除後は refresh Cookie も消す。
    """
    user = request.auth

    try:
        deletion_request = verify_deletion_token(data.token, user)
    except DeletionTokenWrongUser as e:
        raise HttpError(403, str(e))
    except AccountDeletionError as e:
        raise HttpError(400, str(e))

    if has_renewing_subscription(user):
        raise HttpError(400, SUBSCRIPTION_ACTIVE_DELETION_MESSAGE)

    try:
        deleted = delete_account_now(user, deletion_request)
    except AccountDeletionError as e:
        raise HttpError(400, str(e))
    except AccountPurgeFailed:
        raise HttpError(500, 'Failed to delete account')

    try:
        _send_templated_email(
            subject='Your TechDrill account has been deleted',
            template_base='accounts/account_deleted',
            context={'full_name': deleted.full_name},
            recipient_email=deleted.email,
        )
    except Exception as e:
        # 削除自体は確定済み。通知メールの失敗は記録だけする。
        logger.error('Failed to send account deleted email: %s', str(e))

    _delete_refresh_cookie(response)
    return {'message': 'Account deleted'}


@router.post('/verify-email/{token}', response={200: dict, 400: ErrorSchema})
def verify_email(request, token: str):
    user = CustomUser.objects.filter(email_verification_token=token, email_verified=False).first()

    if not user:
        raise HttpError(400, 'Invalid or expired token')

    # Check if token is expired (24 hours)
    if user.email_verification_sent_at + timedelta(hours=24) < timezone.now():
        raise HttpError(400, 'Token expired')

    user.email_verified = True
    user.email_verification_token = None
    user.save(update_fields=['email_verified', 'email_verification_token'])
    _grant_initial_credits_if_verified(user)

    return {'message': 'Email verified successfully'}


@router.post(
    '/password-reset', response={200: dict, 400: ErrorSchema}, throttle=password_reset_throttle
)
def request_password_reset(request, data: PasswordResetRequestSchema):
    user = CustomUser.objects.filter(email=data.email).first()

    if user:
        # Generate reset token
        user.password_reset_token = secrets.token_urlsafe(32)
        user.password_reset_sent_at = timezone.now()
        user.save()

        # Send password reset email
        reset_url = f'{settings.FRONTEND_URL}/reset-password/{user.password_reset_token}'

        try:
            _send_templated_email(
                subject='Reset your password for TechDrill',
                template_base='accounts/password_reset',
                context={
                    'full_name': user.full_name,
                    'reset_url': reset_url,
                },
                recipient_email=user.email,
            )

            # For development, log to console
            logger.info('Password reset email sent to: %s', user.email)
            logger.info('Reset link: %s', reset_url)

        except Exception as e:
            logger.error('Failed to send password reset email: %s', str(e))
            # Don't fail the request if email fails
            pass

    # Always return success to prevent email enumeration
    return {'message': 'If the email exists, a reset link has been sent'}


@router.post(
    '/password-reset-confirm',
    response={200: dict, 400: ErrorSchema},
    throttle=password_reset_throttle,
)
def confirm_password_reset(request, data: PasswordResetConfirmSchema):
    """リセットトークンを検証し、新しいパスワードを設定する。

    ``validate_password()`` で ``AUTH_PASSWORD_VALIDATORS`` を適用し、リセット経由で
    弱いパスワードが設定されるのを防ぐ。トークン総当たり対策として throttle も
    付与する。
    """
    user = CustomUser.objects.filter(password_reset_token=data.token).first()

    if not user:
        raise HttpError(400, 'Invalid or expired token')

    # Check if token is expired (1 hour)
    if user.password_reset_sent_at + timedelta(hours=1) < timezone.now():
        raise HttpError(400, 'Token expired')

    try:
        validate_password(data.new_password, user)
    except ValidationError as e:
        raise HttpError(400, ' '.join(e.messages))

    user.set_password(data.new_password)
    user.password_reset_token = None
    user.save()

    return {'message': 'Password reset successfully'}


@router.post(
    '/password-change', auth=auth_bearer, response={200: dict, 400: ErrorSchema, 401: ErrorSchema}
)
def change_password(request, data: PasswordChangeSchema):
    user = request.auth

    # OAuth認証ユーザーのチェック
    if user.oauth_provider:
        raise HttpError(
            400,
            f'{user.oauth_provider}アカウントでログインしているため、パスワード変更はできません',
        )

    # 現在のパスワードの確認
    if not user.check_password(data.current_password):
        raise HttpError(400, '現在のパスワードが正しくありません')

    # パスワードの強度チェック
    if len(data.new_password) < 8:
        raise HttpError(400, '新しいパスワードは8文字以上にしてください')

    # 同じパスワードかチェック
    if data.current_password == data.new_password:
        raise HttpError(400, '新しいパスワードは現在のパスワードと異なるものにしてください')

    try:
        user.set_password(data.new_password)
        user.save()
        return {'message': 'パスワードを変更しました'}
    except Exception as e:
        logger.error('Password change failed for user %s: %s', user.email, str(e))
        raise HttpError(500, 'パスワードの変更中にエラーが発生しました')


# Google OAuth endpoints
@router.get('/google/login', response=dict)
def google_login(request, response: HttpResponse, redirect_uri: str | None = None):
    """Google OAuth を開始する。

    state を発行し、同じ値を httpOnly Cookie にも入れて、このブラウザに結び付ける。
    """
    auth_url = 'https://accounts.google.com/o/oauth2/v2/auth'

    # Check if Google OAuth is configured
    if not settings.GOOGLE_CLIENT_ID:
        return {'error': 'Google OAuth not configured'}

    resolved_redirect_uri = _resolve_google_redirect_uri(redirect_uri)

    state = _issue_google_oauth_state()
    params = {
        'client_id': settings.GOOGLE_CLIENT_ID,
        'redirect_uri': resolved_redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'access_type': 'offline',
        'prompt': 'select_account',
        'state': state,
    }

    url = f'{auth_url}?{urllib.parse.urlencode(params)}'
    _set_google_oauth_state_cookie(response, state)
    return {'auth_url': url, 'state': state}


@router.post(
    '/google/callback',
    response={200: TokenSchema, 400: ErrorSchema, 403: ErrorSchema},
    auth=None,
)
def google_callback(request, response: HttpResponse, data: GoogleCallbackSchema):
    """Google OAuth コールバックを処理する。

    認可コードを交換する前に、``/google/login`` で発行した state を、フローを始めた
    ブラウザの Cookie と照合してから消費し、ログイン CSRF を防ぐ。state 検証は try の外で
    行い、専用のエラーメッセージを返す。
    """
    reject_cross_site_request(request)
    bound_state = request.COOKIES.get(GOOGLE_OAUTH_STATE_COOKIE_NAME)
    if not _consume_google_oauth_state(data.state, bound_state):
        raise HttpError(400, 'Invalid or expired OAuth state')
    # state は消費済みなので、この後のコード交換が失敗しても Cookie は不要になる。
    _delete_google_oauth_state_cookie(response)

    try:
        resolved_redirect_uri = _resolve_google_redirect_uri(data.redirect_uri)

        # Exchange authorization code for tokens
        token_url = 'https://oauth2.googleapis.com/token'
        token_data = {
            'code': data.code,
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
            'redirect_uri': resolved_redirect_uri,
            'grant_type': 'authorization_code',
        }

        token_response = requests.post(token_url, data=token_data, timeout=10)
        token_response.raise_for_status()
        tokens = token_response.json()

        # Get user info from Google
        userinfo_url = 'https://www.googleapis.com/oauth2/v2/userinfo'
        headers = {'Authorization': f'Bearer {tokens["access_token"]}'}
        userinfo_response = requests.get(userinfo_url, headers=headers, timeout=10)
        userinfo_response.raise_for_status()
        userinfo = userinfo_response.json()

        # Existing accounts may use Google login, but OAuth must never create an account.
        user = _resolve_google_user(
            google_id=userinfo['id'],
            email=userinfo['email'],
            email_verified=userinfo.get('verified_email') is True,
        )
        user.last_login = timezone.now()
        user.save(update_fields=['last_login'])

        # Generate JWT tokens
        jwt_tokens = get_tokens_for_user(user)

        return _token_response(
            response,
            {
                'access': jwt_tokens['access'],
                'refresh': jwt_tokens['refresh'],
                'user': UserSchema(
                    id=str(user.id),
                    email=user.email,
                    full_name=user.full_name,
                    email_verified=user.email_verified,
                    date_joined=user.date_joined,
                    avatar=user.avatar.url if user.avatar else None,
                    timezone=user.timezone,
                    locale=user.locale,
                ),
            },
        )

    except requests.RequestException as e:
        logger.warning(
            'Google OAuth callback request failed: %s',
            _google_oauth_error_payload(getattr(e, 'response', None)) or str(e),
        )
        raise HttpError(400, 'Failed to complete Google authentication')
    except HttpError:
        raise
    except Exception:
        logger.exception('Google OAuth callback failed')
        raise HttpError(400, 'Authentication error')
