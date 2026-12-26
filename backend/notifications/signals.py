from functools import partial

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from notifications.cache import invalidate_notification_summary
from notifications.models import Notification


@receiver(post_save, sender=Notification)
@receiver(post_delete, sender=Notification)
def schedule_notification_summary_invalidation(sender, instance, **kwargs):
    transaction.on_commit(partial(invalidate_notification_summary, instance.tenant_id))
