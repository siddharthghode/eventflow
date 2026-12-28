"""EventFlow Phase 15 Locust entrypoint.

Usage examples (from repo root):
  # Smoke test against a local port-forward
  load-tests/.venv/bin/locust -f load-tests/locustfile.py \
    --host http://127.0.0.1:18080 --headless -u 5 -r 1 -t 30s

  # Health-only CPU load
  load-tests/.venv/bin/locust -f load-tests/locustfile.py \
    --host http://127.0.0.1:18080 --tags health --headless -u 25 -r 5 -t 60s

  # Interactive Web UI
  load-tests/.venv/bin/locust -f load-tests/locustfile.py \
    --host http://127.0.0.1:18080
"""

import logging
import os

from locust import events

from scenarios.api_load import AuthenticatedApiUser, get_tenant_pool
from scenarios.health_load import HealthUser
from scenarios.notification_load import NotificationFlowUser

__all__ = ["HealthUser", "AuthenticatedApiUser", "NotificationFlowUser"]

logger = logging.getLogger("eventflow.loadtest")


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    auth_mode = os.getenv("LOADTEST_AUTH_MODE", "jwt")
    allow_429 = os.getenv("LOADTEST_ALLOW_429", "true")
    pool = get_tenant_pool()
    logger.info(
        "Starting EventFlow load test | host=%s | auth_mode=%s | allow_429=%s | "
        "tenants_configured=%s | synthetic_emails_only=example.test",
        environment.host,
        auth_mode,
        allow_429,
        not pool.empty,
    )
