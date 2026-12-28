"""Notification creation, status polling, and controlled idempotency scenarios."""

from collections import deque
import os
import uuid

from locust import HttpUser, between, tag, task

from scenarios.api_load import authenticate_tenant, get_tenant_pool


class NotificationFlowUser(HttpUser):
    """Creates synthetic notifications (example.test only), verifies idempotency, and polls status."""

    weight = int(os.getenv("LOADTEST_WEIGHT_NOTIFICATIONS", "3"))
    wait_time = between(
        float(os.getenv("LOADTEST_WAIT_MIN", "0.5")),
        float(os.getenv("LOADTEST_WAIT_MAX", "2.0")),
    )

    def on_start(self):
        self.auth_mode = os.getenv("LOADTEST_AUTH_MODE", "jwt").strip().lower()
        self.allow_429 = (
            os.getenv("LOADTEST_ALLOW_429", "true").strip().lower() in {"1", "true", "yes"}
        )
        self.tenant = get_tenant_pool().next_tenant()
        self.headers = authenticate_tenant(self.client, self.tenant, self.auth_mode)
        self.created = deque(maxlen=50)

    def _build_payload(self, tag_label="load"):
        token = uuid.uuid4().hex[:12]
        return {
            "recipient": f"loadtest-{token}@example.test",
            "subject": f"EventFlow {tag_label} test {token}",
            "message": "Synthetic load test notification (console email provider; no real email).",
        }

    @tag("notifications")
    @task(4)
    def create_notification(self):
        idem_key = f"locust-{uuid.uuid4().hex}"
        payload = self._build_payload("notification")
        req_headers = {**self.headers, "Idempotency-Key": idem_key}

        with self.client.post(
            "/api/notifications/",
            json=payload,
            headers=req_headers,
            name=f"POST /api/notifications/ [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 201:
                try:
                    notif_id = resp.json()["id"]
                except (ValueError, KeyError):
                    resp.failure("missing id in 201 response")
                    return
                self.created.append((idem_key, payload, notif_id))
                resp.success()
            elif resp.status_code == 429 and self.allow_429:
                # Expected when exceeding NOTIFICATION_RATE_LIMIT (default 60/min/tenant).
                resp.success()
            elif resp.status_code == 401 and self.auth_mode == "jwt":
                self.headers = authenticate_tenant(self.client, self.tenant, self.auth_mode)
                resp.failure("JWT expired; refreshed")
            else:
                resp.failure(f"unexpected status {resp.status_code}")

    @tag("notifications", "status")
    @task(3)
    def check_notification_status(self):
        if not self.created:
            self.create_notification()
            return
        _, _, notif_id = self.created[0]
        self.created.rotate(-1)
        with self.client.get(
            f"/api/notifications/{notif_id}/",
            headers=self.headers,
            name=f"GET /api/notifications/{{id}}/ status [{self.auth_mode}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}")

    @tag("notifications", "idempotency")
    @task(1)
    def replay_idempotency_key_exact(self):
        if not self.created:
            self.create_notification()
            return
        idem_key, payload, expected_id = self.created[-1]
        req_headers = {**self.headers, "Idempotency-Key": idem_key}

        with self.client.post(
            "/api/notifications/",
            json=payload,
            headers=req_headers,
            name=f"POST /api/notifications/ [idempotency replay]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                try:
                    actual_id = resp.json().get("id")
                except ValueError:
                    resp.failure("invalid JSON on replay")
                    return
                if actual_id != expected_id:
                    resp.failure(f"replay returned different id: {actual_id} != {expected_id}")
                else:
                    resp.success()
            elif resp.status_code == 429 and self.allow_429:
                resp.success()
            else:
                resp.failure(f"expected 200 replay, got {resp.status_code}")

    @tag("notifications", "idempotency")
    @task(1)
    def replay_idempotency_key_conflict(self):
        if not self.created:
            self.create_notification()
            return
        idem_key, payload, _ = self.created[-1]
        mutated = {**payload, "subject": f"{payload['subject']} (conflict check)"}
        req_headers = {**self.headers, "Idempotency-Key": idem_key}

        with self.client.post(
            "/api/notifications/",
            json=mutated,
            headers=req_headers,
            name=f"POST /api/notifications/ [idempotency conflict]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 409:
                resp.success()
            elif resp.status_code == 429 and self.allow_429:
                resp.success()
            else:
                resp.failure(f"expected 409 conflict, got {resp.status_code}")
