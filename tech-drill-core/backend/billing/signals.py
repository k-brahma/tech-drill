import logging

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .services import grant_initial_credits_once

logger = logging.getLogger(__name__)


@receiver(post_save, sender=get_user_model())
def grant_new_user_credits(sender, instance, created, **kwargs):
    """新規ユーザーへ初期クレジットを付与する（既存ユーザーは残高参照時に遅延付与）。"""
    if not created:
        return
    try:
        grant_initial_credits_once(instance)
    except Exception:
        logger.exception('Failed to grant initial credits to user_id=%s', instance.pk)
