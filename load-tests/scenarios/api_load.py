"""Shared tenant pool helpers and authenticated API read scenarios."""

from collections import deque
import itertools
import json
import os
import threading

from locust import HttpUser, between, tag, task


class TenantPool:
    """Thread/greenlet-safe round-robin pool of isolated load-test tenants."""

    def __init__(self, tenants):
        self._tenants = list(tenants)
        self._lock = threading.Lock()
        self._cycle = itertools.cycle(self._tenants) if self._tenants else None

    @property
    def empty(self):
        return not self._tenants

    def next_tenant(self):
        if self._cycle is None:
            raise RuntimeError(
                "No load-test tenant credentials configured. "
                "Run load-tests/scripts/provision_test_data.py or set "
                "EVENTFLOW_API_KEY / EVENTFLOW_JWT_USERNAME + EVENTFLOW_JWT_PASSWORD + EVENTFLOW_TENANT_ID."
            )
        with self._lock:
            return next(self._cycle)


def load_tenant_configs():
    """Load isolated test tenant configs from JSON file or environment variables."""
    tenants_file = os.getenv("EVENTFLOW_LOADTEST_TENANTS_FILE", "").strip()
    if tenants_file:
        with open(tenants_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and "tenants" in data:
            return data["tenants"]
        if isinstance(data, list):
            return data
        raise ValueError(f"Unsupported tenants file format: {tenants_file}")

    api_key = os.getenv("EVENTFLOW_API_KEY", "").strip()
    username = os.getenv("EVENTFLOW_JWT_USERNAME", "").strip()
    password = os.getenv("EVENTFLOW_JWT_PASSWORD", "").strip()
    tenant_id = os.getenv("EVENTFLOW_TENANT_ID", "").strip()

    if api_key or (username and password and tenant_id):
        return [
            {
                "name": os.getenv("EVENTFLOW_TENANT_NAME", "env-tenant"),
                "tenant_id": tenant_id,
                "api_key": api_key,
                "username": username,
                "password": password,
            }
        ]
    return []


_TENANT_POOL = None
_TENANT_POOL_LOCK = threading.Lock()


def get_tenant_pool():
    global _TENANT_POOL
    with _TENANT_POOL_LOCK:
        if _TENANT_POOL is None:
            _TENANT_POOL = TenantPool(load_tenant_configs())
    return _TENANT_POOL


def reset_tenant_pool():
    global _TENANT_POOL
    with _TENANT_POOL_LOCK:
        _TENANT_POOL = None


def authenticate_tenant(client, tenant, auth_mode="jwt"):
    """Return request headers using the requested auth mode (jwt or apikey).

    Note: In EventFlow, X-API-Key checks Django PBKDF2 hashes on every request,
    which is intentionally CPU-heavy. JWT mode isolates API/DB/Redis latency,
    while apikey mode lets you measure the PBKDF2 authentication overhead.
    """
    mode = auth_mode.strip().lower()
    if mode == "apikey":
        if not tenant.get("api_key"):
            raise RuntimeError(f"Tenant {tenant.get('name')} has no api_key for apikey mode.")
        return {"X-API-Key": tenant["api_key"]}

    if mode != "jwt":
        raise ValueError(f"Unsupported LOADTEST_AUTH_MODE={auth_mode!r}; use 'jwt' or 'apikey'.")

    if not (tenant.get("username") and tenant.get("password") and tenant.get("tenant_id")):
        if tenant.get("api_key"):
            return {"X-API-Key": tenant["api_key"]}
        raise RuntimeError(f"Tenant {tenant.get('name')} lacks JWT credentials and tenant_id.")

    resp = client.post(
        "/api/auth/token/",
        json={"username": tenant["username"], "password": tenant["password"]},
        name="POST /api/auth/token/ (setup)",
    )
    resp.raise_for_status()
    access_token = resp.json()["access"]
    return {
        "Authorization": f"Bearer {access_token}",
        "X-Tenant-ID": tenant["tenant_id"],
    }


class AuthenticatedApiUser(HttpUser):
    """Exercises authenticated read endpoints (summary cache, list, filter, detail)."""

    weight = int(os.getenv("LOADTEST_WEIGHT_API", "4"))
    wait_time = between(
        float(os.getenv("LOADTEST_WAIT_MIN", "0.3")),
        float(os.getenv("LOADTEST_WAIT_MAX", "1.2")),
    )

    def on_start(self):
        self.auth_mode = os.getenv("LOADTEST_AUTH_MODE", "jwt").strip().lower()
        self.tenant = get_tenant_pool().next_tenant()
        self.headers = authenticate_tenant(self.client, self.tenant, self.auth_mode)
        self.known_ids = deque(maxlen=50)

    @tag("api", "status")
    @task(4)
    def get_summary(self):
        with self.client.get(
            "/api/notifications/summary/",
            headers=self.headers,
            name=f"GET /api/notifications/summary/ [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 401 and self.auth_mode == "jwt":
                self.headers = authenticate_tenant(self.client, self.tenant, self.auth_mode)
                resp.failure("JWT expired; refreshed")
            elif resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")

    @tag("api", "status")
    @task(3)
    def list_notifications(self):
        with self.client.get(
            "/api/notifications/?page=1",
            headers=self.headers,
            name=f"GET /api/notifications/ [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                try:
                    results = resp.json().get("results", [])
                    for item in results[:5]:
                        if item.get("id"):
                            self.known_ids.append(item["id"])
                except ValueError:
                    resp.failure("invalid JSON body")
                    return
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")

    @tag("api", "status")
    @task(2)
    def list_delivered_notifications(self):
        with self.client.get(
            "/api/notifications/?page=1&status=delivered",
            headers=self.headers,
            name=f"GET /api/notifications/?status=delivered [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")

    @tag("api", "status")
    @task(2)
    def get_notification_detail(self):
        if not self.known_ids:
            self.list_notifications()
            return
        notif_id = self.known_ids[0]
        self.known_ids.rotate(-1)
        with self.client.get(
            f"/api/notifications/{notif_id}/",
            headers=self.headers,
            name=f"GET /api/notifications/{{id}}/ [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")
