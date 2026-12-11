"""accounts アプリの Celery タスク。

定期実行の配線（beat / cron）は環境側の責務とし、ここでは
:func:`accounts.account_deletion.perform_due_account_deletions` を呼ぶ
薄いラッパーだけを提供する。同じ処理は management command
``delete_due_accounts`` からも呼べる。
"""

import logging

from celery import shared_task

from .account_deletion import perform_due_account_deletions

logger = logging.getLogger(__name__)


@shared_task(name='accounts.purge_due_accounts')
def purge_due_accounts() -> dict:
    """削除予定日時を過ぎた予約アカウント（猶予期間方式だった頃の予約）を物理削除する。"""
    summary = perform_due_account_deletions()
    logger.info('purge_due_accounts summary: %s', summary)
    return summary
