from django.conf import settings
from django.core.mail import send_mail
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.template.loader import render_to_string

from .models import CustomUser


@receiver(post_save, sender=CustomUser)
def notify_admin_on_new_user(sender, instance, created, **kwargs):
    if not created:
        return
    admin_email = getattr(settings, 'ADMIN_NOTIFICATION_EMAIL', None)
    if not admin_email:
        return
    send_mail(
        subject=f'[TechDrill] New user registered: {instance.email}',
        message=render_to_string('accounts/admin_new_user.txt', {'user': instance}),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[admin_email],
        fail_silently=True,
        html_message=render_to_string('accounts/admin_new_user.html', {'user': instance}),
    )
