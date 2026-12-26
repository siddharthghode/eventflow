import logging

import redis
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Q

from notifications.models import Notification

logger = logging.getLogger(__name__)


def notification_summary_cache_key(tenant_id):
    """Keep summary keys explicit and scoped to one tenant."""
    return f"eventflow:notification-summary:v1:tenant:{tenant_id}"


def build_notification_summary(tenant_id):
    counts = Notification.objects.filter(tenant_id=tenant_id).aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status=Notification.Status.PENDING)),
        processing=Count("id", filter=Q(status=Notification.Status.PROCESSING)),
        delivered=Count("id", filter=Q(status=Notification.Status.DELIVERED)),
        failed=Count("id", filter=Q(status=Notification.Status.FAILED)),
    )
    return counts


def get_notification_summary(tenant_id):
    key = notification_summary_cache_key(tenant_id)
    try:
        cached = cache.get(key)
    except (redis.RedisError, OSError):
        logger.warning("Redis summary cache read failed; querying PostgreSQL", exc_info=True)
        cached = None
    if cached is not None:
        return cached

    summary = build_notification_summary(tenant_id)
    try:
        cache.set(key, summary, timeout=settings.NOTIFICATION_SUMMARY_CACHE_TTL)
    except (redis.RedisError, OSError):
        logger.warning("Redis summary cache write failed; serving PostgreSQL result", exc_info=True)
    return summary


def invalidate_notification_summary(tenant_id):
    try:
        cache.delete(notification_summary_cache_key(tenant_id))
    except (redis.RedisError, OSError):
        # The database write remains authoritative; TTL bounds any stale count.
        logger.error("Redis notification summary invalidation failed", exc_info=True)
