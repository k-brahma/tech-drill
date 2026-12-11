"""アカウント削除フローのドメインロジックを集約するモジュール。

このモジュールは API / management command / celery task の 3 経路から共通で呼ばれる。
責務境界は以下のとおり。

- 削除確認トークンの生成・保存（ハッシュのみ）・検証・無効化
- 確認トークンを消費したうえでのアカウントの即時物理削除（猶予期間は設けない）
- 物理削除に伴うストレージファイルの削除（DB の commit 後）
- 監査ログ（:class:`AccountDeletionAuditLog`）の記録

``CustomUser.deletion_scheduled_for`` が入ったアカウント（猶予期間方式だった頃の予約）は、
定期ジョブ :func:`perform_due_account_deletions` が引き続き物理削除する。新しい予約は作らない。
"""

import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256

from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from .models import AccountDeletionAuditLog, AccountDeletionRequest, CustomUser

logger = logging.getLogger(__name__)

#: 削除確認リンクの有効期限
TOKEN_TTL = timedelta(minutes=15)
#: 削除確認メールの再送を許可するまでの最小間隔
RESEND_INTERVAL = timedelta(minutes=5)


class AccountDeletionError(Exception):
    """削除フローの入力・状態が不正なときに送出する。API 層で 400 に変換する。"""


class DeletionResendTooSoon(AccountDeletionError):
    """再送制限中に削除確認メールを再要求したときに送出する。API 層で 429 に変換する。"""


class DeletionTokenWrongUser(AccountDeletionError):
    """削除確認トークンが現在のログインユーザー向けではない場合に送出する。"""


class AccountPurgeFailed(Exception):
    """物理削除の途中で失敗した。DB は巻き戻り、``purge_failed`` を監査に残してある。"""


@dataclass(frozen=True)
class DeletedAccount:
    """即時削除したアカウントについて、削除後の通知に使う最小限の情報。"""

    user_id_text: str
    email: str
    full_name: str


def hash_token(token: str) -> str:
    """確認トークンを DB 保存・照合用のハッシュへ変換する。"""
    return sha256(token.encode()).hexdigest()


def record_audit(user_id_text: str, event_type: str, detail: dict | None = None) -> None:
    """削除フローの監査ログを 1 件記録する。

    ``CustomUser`` への FK を持たないため、物理削除後でも記録・参照できる。
    生メールアドレスやトークンは ``detail`` に含めない。
    """
    AccountDeletionAuditLog.objects.create(
        user_id_text=user_id_text,
        event_type=event_type,
        detail=detail or {},
    )


def is_account_purged(user_id) -> bool:
    """指定ユーザー ID の物理削除成功監査ログが存在するかを返す。"""
    return AccountDeletionAuditLog.objects.filter(
        user_id_text=str(user_id),
        event_type=AccountDeletionAuditLog.PURGE_SUCCEEDED,
    ).exists()


def seconds_until_resend_allowed(user: CustomUser, now=None) -> int:
    """削除確認メールの再送がまだ制限中なら残り秒数を、許可済みなら 0 を返す。

    対象は「送信済みでまだ確認待ち」のリクエスト（未使用かつ未無効化）だけにする。
    無効化済み（メール送信に失敗したケースなど）はすぐ再試行できるようにする。
    """
    now = now or timezone.now()
    latest = (
        user.deletion_requests.filter(used_at__isnull=True, invalidated_at__isnull=True)
        .order_by('-created_at')
        .first()
    )
    if latest is None:
        return 0
    allowed_at = latest.created_at + RESEND_INTERVAL
    if allowed_at <= now:
        return 0
    return int((allowed_at - now).total_seconds())


def request_deletion_email(
    user: CustomUser,
    *,
    ip: str | None = None,
    user_agent: str = '',
    now=None,
) -> tuple[str, AccountDeletionRequest]:
    """削除確認メール用のトークンを発行する API 向けの入口。

    ``CustomUser`` 行を ``select_for_update`` でロックし、再送制限の判定・旧トークン無効化・
    新規発行を 1 トランザクションにまとめる。これにより並行 POST でも再送制限をすり抜けたり、
    有効トークンが複数残ったりしない。

    再送制限中は :class:`DeletionResendTooSoon` を送出する。

    :return: ``(生トークン, 作成した AccountDeletionRequest)``
    """
    now = now or timezone.now()
    token = secrets.token_urlsafe(32)

    with transaction.atomic():
        locked = CustomUser.objects.select_for_update().get(pk=user.pk)
        if seconds_until_resend_allowed(locked, now=now) > 0:
            raise DeletionResendTooSoon('Please wait before requesting another confirmation email')
        request = _build_request(locked, token, ip=ip, user_agent=user_agent, now=now)

    record_audit(str(user.id), AccountDeletionAuditLog.REQUESTED, _request_context(ip, user_agent))
    return token, request


def create_deletion_request(
    user: CustomUser,
    *,
    ip: str | None = None,
    user_agent: str = '',
    now=None,
) -> str:
    """削除確認トークンを発行し、生トークンを返す低レベル関数。

    再送制限やユーザー行ロックは行わない。API 経路では :func:`request_deletion_email` を使う。

    - 同じユーザーの未使用トークンはすべて無効化してから新規発行する。
    - DB にはハッシュのみ保存する。生トークンは戻り値でのみ呼び出し側に渡す。
    - 監査ログに ``requested`` を記録する。
    """
    now = now or timezone.now()
    token = secrets.token_urlsafe(32)

    with transaction.atomic():
        _build_request(user, token, ip=ip, user_agent=user_agent, now=now)

    record_audit(str(user.id), AccountDeletionAuditLog.REQUESTED, _request_context(ip, user_agent))
    return token


def _build_request(
    user: CustomUser, token: str, *, ip: str | None, user_agent: str, now
) -> AccountDeletionRequest:
    """未使用トークンを無効化し、新しい :class:`AccountDeletionRequest` を作成する。"""
    _invalidate_unused_requests(user, now=now)
    return AccountDeletionRequest.objects.create(
        user=user,
        token_hash=hash_token(token),
        created_at=now,
        expires_at=now + TOKEN_TTL,
        requested_ip=ip,
        requested_user_agent=user_agent or '',
    )


def invalidate_unused_requests(user: CustomUser, now=None) -> None:
    """ユーザーの未使用トークンをすべて無効化する。"""
    _invalidate_unused_requests(user, now=now or timezone.now())


def invalidate_request(request: AccountDeletionRequest, now=None) -> None:
    """指定の 1 リクエストだけを無効化する。

    メール送信に失敗したときのロールバック用。並行する別リクエストが作った
    新しいトークンを巻き込まないよう、対象を pk で限定する。
    """
    AccountDeletionRequest.objects.filter(
        pk=request.pk, used_at__isnull=True, invalidated_at__isnull=True
    ).update(invalidated_at=now or timezone.now())


def verify_deletion_token(token: str, user: CustomUser, now=None) -> AccountDeletionRequest:
    """確認トークンを検証し、対象の :class:`AccountDeletionRequest` を返す。

    以下をすべて満たさない場合は :class:`AccountDeletionError` を送出する。

    - トークンが存在する
    - トークンがログイン中ユーザー（``user``）に発行されたものである
    - 未使用・未無効化・期限内である
    """
    now = now or timezone.now()
    request = AccountDeletionRequest.objects.filter(token_hash=hash_token(token)).first()

    if request is None:
        raise AccountDeletionError('Invalid or expired token')
    if not request.is_consumable(now):
        raise AccountDeletionError('Invalid or expired token')
    if request.user_id != user.id:
        raise DeletionTokenWrongUser('Token does not belong to the current account')

    return request


def delete_account_now(
    user: CustomUser, request: AccountDeletionRequest, *, now=None
) -> DeletedAccount:
    """確認トークンを消費し、アカウントをその場で物理削除する。

    transaction 内で ``CustomUser`` 行 → トークン行 の順にロックする（ロック順は
    全経路でこの順にそろえてデッドロックを避ける）。ロック後にトークンが使用可能かを
    再確認するので、同じトークンの並行 POST でも削除は 1 回だけになる
    （後発はユーザー行が消えているか、トークンが使えないため弾かれる）。

    削除本体は定期ジョブと同じ :func:`_purge_locked_user`（監査ログ・DB 削除・
    commit 後のストレージファイル削除）を使う。

    - トークンが使えない / ユーザーがすでに存在しない: :class:`AccountDeletionError`
    - 削除の途中で失敗: DB を巻き戻し、``purge_failed`` を記録して :class:`AccountPurgeFailed`
    """
    now = now or timezone.now()
    deleted = DeletedAccount(
        user_id_text=str(user.id), email=user.email, full_name=user.full_name or ''
    )

    try:
        with transaction.atomic():
            locked_user = CustomUser.objects.select_for_update().filter(pk=user.pk).first()
            if locked_user is None:
                raise AccountDeletionError('Invalid or expired token')
            locked_request = (
                AccountDeletionRequest.objects.select_for_update().filter(pk=request.pk).first()
            )
            # ロック獲得後に再確認。先行リクエストが使用済みにしていれば弾く。
            if locked_request is None or not locked_request.is_consumable(now):
                raise AccountDeletionError('Invalid or expired token')
            # トークン行はユーザーと一緒に CASCADE で消えるので、使用済みにする更新は要らない。
            _purge_locked_user(locked_user, deleted.user_id_text)
    except AccountDeletionError:
        raise
    except Exception as exc:
        logger.exception('Failed to delete account %s', deleted.user_id_text)
        record_audit(
            deleted.user_id_text,
            AccountDeletionAuditLog.PURGE_FAILED,
            {'error': str(exc)},
        )
        raise AccountPurgeFailed(str(exc)) from exc

    return deleted


def collect_account_file_names(user: CustomUser) -> list[str]:
    """物理削除時にストレージから消すファイル名（storage key）を収集する。

    現状ユーザー紐付きのファイルはアバターのみ。ファイルを持つモデルを
    追加したら、ここに収集対象を足すこと。

    DB レコード自体は ``CASCADE`` で消えるため、ここではファイル名だけを返す。
    """
    file_names: list[str] = []

    if user.avatar:
        file_names.append(user.avatar.name)

    return file_names


def delete_storage_files(file_names: list[str]) -> list[str]:
    """ストレージからファイルを削除し、削除に失敗したファイル名一覧を返す。

    一部失敗しても残りの削除は続行する。DB 物理削除の commit 後に呼ぶ前提。
    """
    failed: list[str] = []
    for file_name in file_names:
        try:
            default_storage.delete(file_name)
        except Exception:
            logger.exception('Failed to delete account file from storage: %s', file_name)
            failed.append(file_name)
    return failed


def perform_due_account_deletions(now=None) -> dict:
    """削除予定日時を過ぎた予約アカウントを物理削除する。

    定期ジョブ（management command / celery task）から呼ぶ入口。削除は確認直後に即時
    行うので、対象になるのは猶予期間方式だった頃に予約されたアカウントだけ（通常は 0 件）。
    ユーザーごとに独立した transaction で処理し、1 件の失敗が他に波及しないようにする。

    :return: ``{'purged': int, 'skipped': int, 'failed': int}``
    """
    now = now or timezone.now()
    due_ids = list(
        CustomUser.objects.filter(deletion_scheduled_for__lte=now).values_list('id', flat=True)
    )

    purged = skipped = failed = 0
    for user_id in due_ids:
        result = _purge_single_account(user_id, now)
        if result == 'purged':
            purged += 1
        elif result == 'skipped':
            skipped += 1
        else:
            failed += 1

    return {'purged': purged, 'skipped': skipped, 'failed': failed}


def _purge_single_account(user_id, now) -> str:
    """予約済みの 1 ユーザーを物理削除する。行ロック後に予約状態を再確認する。

    ジョブが対象を取得した直後に予約状態が変わった場合に削除しないよう、
    ``select_for_update`` でロックした上で ``deletion_scheduled_for`` を読み直して判定する。

    :return: ``'purged'`` / ``'skipped'`` / ``'failed'``
    """
    user_id_text = str(user_id)
    try:
        with transaction.atomic():
            user = CustomUser.objects.select_for_update().filter(id=user_id).first()
            if user is None:
                return 'skipped'
            # ロック後に再確認。予約解除 / 未到来なら削除しない。
            if user.deletion_scheduled_for is None or user.deletion_scheduled_for > now:
                return 'skipped'
            _purge_locked_user(user, user_id_text)
        return 'purged'
    except Exception as exc:
        logger.exception('Failed to purge account %s', user_id_text)
        record_audit(
            user_id_text,
            AccountDeletionAuditLog.PURGE_FAILED,
            {'error': str(exc)},
        )
        return 'failed'


def _purge_locked_user(user: CustomUser, user_id_text: str) -> None:
    """ロック済みのユーザーを物理削除する。呼び出し側の transaction 内で呼ぶこと。

    関連 DB レコードは ``CASCADE`` / ``SET_NULL`` で処理される。ストレージのファイルは
    DB 削除が commit されてから消す（ロールバック時にファイルだけ消えるのを防ぐ）。
    """
    record_audit(user_id_text, AccountDeletionAuditLog.PURGE_STARTED)
    file_names = collect_account_file_names(user)
    user.delete()
    record_audit(user_id_text, AccountDeletionAuditLog.PURGE_SUCCEEDED)
    transaction.on_commit(lambda: _post_commit_file_cleanup(user_id_text, file_names))


def _post_commit_file_cleanup(user_id_text: str, file_names: list[str]) -> None:
    """DB 物理削除の commit 後にストレージファイルを削除し、失敗を監査する。"""
    failed = delete_storage_files(file_names)
    if failed:
        record_audit(
            user_id_text,
            AccountDeletionAuditLog.FILE_DELETE_FAILED,
            {'files': failed},
        )


def _invalidate_unused_requests(user: CustomUser, *, now) -> None:
    """ユーザーの未使用・未無効化トークンをすべて無効化する。"""
    user.deletion_requests.filter(used_at__isnull=True, invalidated_at__isnull=True).update(
        invalidated_at=now
    )


def _request_context(ip: str | None, user_agent: str) -> dict:
    """監査ログ ``detail`` 用に IP / UA を最小情報で組み立てる。"""
    context: dict = {}
    if ip:
        context['ip'] = ip
    if user_agent:
        context['user_agent'] = user_agent[:512]
    return context
