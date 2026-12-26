from functools import lru_cache

import redis
from django.conf import settings


RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
end
return {current, redis.call('PTTL', KEYS[1])}
"""


@lru_cache(maxsize=1)
def get_redis_client():
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=settings.REDIS_SOCKET_CONNECT_TIMEOUT,
        socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
        max_connections=settings.REDIS_MAX_CONNECTIONS,
    )


def notification_create_rate_key(tenant_id):
    return f"eventflow:rate-limit:v1:tenant:{tenant_id}:notification-create"


def consume_notification_create_token(tenant_id):
    """Atomically consume one tenant token from a bounded fixed window."""
    window_ms = settings.NOTIFICATION_RATE_WINDOW_SECONDS * 1000
    count, ttl_ms = get_redis_client().eval(
        RATE_LIMIT_SCRIPT,
        1,
        notification_create_rate_key(tenant_id),
        window_ms,
    )
    count = int(count)
    ttl_ms = max(int(ttl_ms), 0)
    return {
        "allowed": count <= settings.NOTIFICATION_RATE_LIMIT,
        "limit": settings.NOTIFICATION_RATE_LIMIT,
        "remaining": max(settings.NOTIFICATION_RATE_LIMIT - count, 0),
        "retry_after": max((ttl_ms + 999) // 1000, 1),
    }
