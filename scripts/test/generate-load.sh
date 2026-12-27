#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

# Controlled development workload generator for testing Kafka lag / KEDA scaling.
# Publishes notifications directly into PostgreSQL + Outbox (console provider; no real email sent)
# inside the backend Pod so it does not trip the per-tenant 60/min HTTP rate limit.
COUNT="${1:-40}"
if ! [[ "$COUNT" =~ ^[0-9]+$ ]] || (( COUNT < 1 || COUNT > 500 )); then
  die "Usage: $0 [count: 1..500] (default: 40)"
fi

log "Creating ${COUNT} test notifications (EMAIL_PROVIDER=console) via deploy/backend..."
kctl exec deploy/backend -- python -c "
import hashlib, json, os, secrets, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()
from django.contrib.auth import get_user_model
from tenants.models import Tenant, Membership
from notifications.services import create_notification_with_outbox

User = get_user_model()
user, _ = User.objects.get_or_create(username='loadtest_user', defaults={'email': 'loadtest@example.test'})
tenant, _ = Tenant.objects.get_or_create(name='EventFlow Load Test')
Membership.objects.get_or_create(user=user, tenant=tenant, defaults={'role': Membership.Role.OWNER})

batch = secrets.token_hex(4)
for i in range(${COUNT}):
    recipient = f'load-{i}@example.test'
    subject = f'Load test {batch} #{i}'
    message = 'Controlled KEDA scaling test (console provider).'
    request_hash = hashlib.sha256(
        json.dumps({'recipient': recipient, 'subject': subject, 'message': message}, sort_keys=True).encode()
    ).hexdigest()
    create_notification_with_outbox(
        tenant=tenant,
        idempotency_key=f'load-{batch}-{i}',
        recipient=recipient,
        subject=subject,
        message=message,
        request_hash=request_hash,
    )
print(f'Enqueued ${COUNT} notifications + outbox events for tenant {tenant.id} (batch={batch}).')
"
