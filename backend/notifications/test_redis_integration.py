import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest import SkipTest

import redis
from django.conf import settings
from django.core.cache.backends.redis import RedisCache
from django.test import SimpleTestCase, override_settings

from notifications.rate_limit import consume_notification_create_token, get_redis_client


@override_settings(
    NOTIFICATION_RATE_LIMIT=8,
    NOTIFICATION_RATE_WINDOW_SECONDS=10,
)
class RedisRateLimitIntegrationTests(SimpleTestCase):
    """Real Redis/Valkey integration coverage; opt in with EVENTFLOW_REDIS_INTEGRATION=1."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.getenv("EVENTFLOW_REDIS_INTEGRATION") != "1" or not os.getenv("REDIS_URL"):
            raise SkipTest("Set EVENTFLOW_REDIS_INTEGRATION=1 and REDIS_URL for real Redis tests.")
        probe = redis.Redis.from_url(os.environ["REDIS_URL"], socket_connect_timeout=0.5, socket_timeout=0.5)
        try:
            probe.ping()
        except redis.RedisError as error:
            raise SkipTest(f"Redis integration service is unavailable: {error}") from error

    def setUp(self):
        get_redis_client.cache_clear()
        self.tenant_id = uuid.uuid4()
        self.key = f"eventflow:rate-limit:v1:tenant:{self.tenant_id}:notification-create"
        self.cache_key = f"eventflow:test:summary:tenant:{self.tenant_id}"

    def tearDown(self):
        try:
            get_redis_client().delete(self.key)
        finally:
            get_redis_client.cache_clear()

    def test_concurrent_requests_enforce_one_atomic_tenant_limit(self):
        with ThreadPoolExecutor(max_workers=24) as pool:
            results = list(pool.map(lambda _: consume_notification_create_token(self.tenant_id), range(40)))
        self.assertEqual(sum(result["allowed"] for result in results), 8)
        self.assertTrue(all(result["remaining"] >= 0 for result in results))

    def test_another_tenant_has_an_independent_bucket(self):
        other_tenant_id = uuid.uuid4()
        try:
            for _ in range(8):
                self.assertTrue(consume_notification_create_token(other_tenant_id)["allowed"])
            self.assertFalse(consume_notification_create_token(other_tenant_id)["allowed"])
            self.assertTrue(consume_notification_create_token(self.tenant_id)["allowed"])
        finally:
            get_redis_client().delete(
                f"eventflow:rate-limit:v1:tenant:{other_tenant_id}:notification-create"
            )

    def test_django_redis_cache_backend_stores_and_expires_values(self):
        backend = RedisCache(
            settings.REDIS_URL,
            {
                "socket_connect_timeout": settings.REDIS_SOCKET_CONNECT_TIMEOUT,
                "socket_timeout": settings.REDIS_SOCKET_TIMEOUT,
                "max_connections": settings.REDIS_MAX_CONNECTIONS,
            },
        )
        backend.set(self.cache_key, {"total": 3}, timeout=1)
        self.assertEqual(backend.get(self.cache_key), {"total": 3})
        time.sleep(1.05)
        self.assertIsNone(backend.get(self.cache_key))
        backend.delete(self.cache_key)
