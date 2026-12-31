"""Production Django settings for AWS EKS deployment (Phase 14).

Local development and Kind continue using config.settings.development.
All secrets MUST be supplied via environment variables (synced from AWS Secrets
Manager by External Secrets Operator). No secrets or static AWS keys belong here.
"""

from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

DEBUG = False

if not SECRET_KEY:  # noqa: F405
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set in production.")

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:  # noqa: F405
    raise ImproperlyConfigured("Set explicit DJANGO_ALLOWED_HOSTS in production (never '*').")

if not REDIS_URL:  # noqa: F405
    raise ImproperlyConfigured("REDIS_URL must be set in production.")

redis_url = urlsplit(REDIS_URL)  # noqa: F405
if redis_url.scheme not in {"redis", "rediss"} or not redis_url.hostname:
    raise ImproperlyConfigured("REDIS_URL must be a valid redis:// or rediss:// URL.")

# Optional PostgreSQL TLS enforcement (set DATABASE_SSLMODE=require for RDS).
_db_sslmode = os.getenv("DATABASE_SSLMODE", "require").strip()  # noqa: F405
if _db_sslmode:
    DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = _db_sslmode  # noqa: F405

# Trust X-Forwarded-Proto from ALB / reverse proxy only when HTTPS is configured.
_enable_https = os.getenv("EVENTFLOW_ENABLE_HTTPS", "true").strip().lower() in {"1", "true", "yes"}  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if _enable_https else None
SECURE_SSL_REDIRECT = _enable_https and os.getenv("DJANGO_SECURE_SSL_REDIRECT", "false").strip().lower() in {"1", "true", "yes"}  # noqa: F405
# Note: keep redirect exempt for Kubernetes probes and internal /metrics scrapes.
SECURE_REDIRECT_EXEMPT = [r"^api/health/$", r"^api/livez/$", r"^metrics$"]

SESSION_COOKIE_SECURE = _enable_https
CSRF_COOKIE_SECURE = _enable_https
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# HSTS only when HTTPS/ACM is active (override seconds via env after verifying TLS).
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000" if _enable_https else "0"))  # noqa: F405
SECURE_HSTS_INCLUDE_SUBDOMAINS = _enable_https and SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = False

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")  # noqa: F405
    if origin.strip()
]
