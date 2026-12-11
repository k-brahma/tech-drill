"""Cookie を発行・消費する認証エンドポイント向けの、クロスサイト要求の拒否。

refresh トークンの Cookie は ``SameSite=Strict`` だが、それだけでは次の 2 つを防げない。

- **兄弟サブドメインからの要求**: 同じ登録可能ドメインの別サブドメインは「同一サイト」なので、
  そこから送られた POST には Strict の Cookie も付く（強制ローテーション、強制ログアウト）。
- **ログイン CSRF**: login / mfa-login / google / refresh（本文トークン）は Cookie を*書き込む*側。
  攻撃者が自分の資格情報を ``text/plain`` のフォーム POST で被害者のブラウザから送らせると、
  被害者のブラウザに攻撃者アカウントの refresh Cookie が入る。

django-ninja のビューは Django の ``CsrfViewMiddleware`` から除外されているため、ここで
``Origin``（無ければ Fetch Metadata の ``Sec-Fetch-Site``）を見て、自オリジンと
``CSRF_TRUSTED_ORIGINS`` 以外から来たブラウザ要求を拒否する。

Origin も ``Sec-Fetch-Site`` も付かない要求（Capacitor のネイティブ HTTP、CLI、サーバー間通信）は
ブラウザが被害者の資格情報を載せて送る経路ではないので、CSRF の対象外として通す。
"""

from urllib.parse import urlsplit

from django.conf import settings
from ninja.errors import HttpError

_CROSS_SITE_FETCH = {'cross-site', 'same-site'}


def _is_trusted_origin(request, origin: str) -> bool:
    if origin == f'{request.scheme}://{request.get_host()}':
        return True

    trusted = getattr(settings, 'CSRF_TRUSTED_ORIGINS', [])
    if origin in trusted:
        return True

    # Django と同じく ``https://*.example.com`` 形式のワイルドカードも受け付ける
    parsed = urlsplit(origin)
    for entry in trusted:
        if '*' not in entry:
            continue
        entry_parsed = urlsplit(entry)
        suffix = entry_parsed.netloc.removeprefix('*')
        if (
            parsed.scheme == entry_parsed.scheme
            and suffix.startswith('.')
            and parsed.netloc.endswith(suffix)
        ):
            return True
    return False


def reject_cross_site_request(request) -> None:
    """自サイトと信頼済みオリジン以外から来たブラウザ要求なら 403 を送出する。"""
    origin = request.headers.get('Origin')
    if origin is not None:
        # ``null`` は sandbox iframe や no-referrer 経由などの不透明オリジン。常に拒否する
        if origin == 'null' or not _is_trusted_origin(request, origin):
            raise HttpError(403, 'Cross-site request rejected')
        return

    if request.headers.get('Sec-Fetch-Site', '').lower() in _CROSS_SITE_FETCH:
        raise HttpError(403, 'Cross-site request rejected')
