"""Health endpoint load-testing scenario."""

import os

from locust import HttpUser, between, tag, task


class HealthUser(HttpUser):
    """Simulates readiness/health probes against the EventFlow API."""

    weight = int(os.getenv("LOADTEST_WEIGHT_HEALTH", "2"))
    wait_time = between(
        float(os.getenv("LOADTEST_WAIT_MIN", "0.2")),
        float(os.getenv("LOADTEST_WAIT_MAX", "1.0")),
    )
    include_frontend_healthz = (
        os.getenv("LOADTEST_INCLUDE_FRONTEND_HEALTHZ", "false").strip().lower()
        in {"1", "true", "yes"}
    )

    @tag("health")
    @task(4)
    def api_health(self):
        with self.client.get(
            "/api/health/",
            name="GET /api/health/",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"unexpected status {resp.status_code}")
                return
            try:
                body = resp.json()
            except ValueError:
                resp.failure("invalid JSON body")
                return
            if body.get("database") != "ok" or body.get("redis") != "ok":
                resp.failure(f"unhealthy dependency: {body}")
            else:
                resp.success()

    @tag("health")
    @task(1)
    def frontend_healthz(self):
        if not self.include_frontend_healthz:
            return
        with self.client.get(
            "/healthz",
            name="GET /healthz",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")
