import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
DEBUG = False
ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()]
_pod_ip = os.getenv("POD_IP", "").strip()
if _pod_ip and _pod_ip not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_pod_ip)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "accounts.apps.AccountsConfig",
    "tenants.apps.TenantsConfig",
    "notifications.apps.NotificationsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "observability.middleware.ObservabilityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DATABASE_NAME", "eventflow"),
        "USER": os.getenv("DATABASE_USER", "eventflow"),
        "PASSWORD": os.getenv("DATABASE_PASSWORD", ""),
        "HOST": os.getenv("DATABASE_HOST", "127.0.0.1"),
        "PORT": os.getenv("DATABASE_PORT", "5432"),
        "CONN_MAX_AGE": int(os.getenv("DATABASE_CONN_MAX_AGE", "0")),
    }
}

REDIS_URL = os.getenv("REDIS_URL", "")
REDIS_SOCKET_CONNECT_TIMEOUT = float(os.getenv("REDIS_SOCKET_CONNECT_TIMEOUT", "0.5"))
REDIS_SOCKET_TIMEOUT = float(os.getenv("REDIS_SOCKET_TIMEOUT", "0.5"))
REDIS_MAX_CONNECTIONS = int(os.getenv("REDIS_MAX_CONNECTIONS", "50"))
NOTIFICATION_SUMMARY_CACHE_TTL = int(os.getenv("NOTIFICATION_SUMMARY_CACHE_TTL", "30"))
NOTIFICATION_RATE_LIMIT = int(os.getenv("NOTIFICATION_RATE_LIMIT", "60"))
NOTIFICATION_RATE_WINDOW_SECONDS = int(os.getenv("NOTIFICATION_RATE_WINDOW_SECONDS", "60"))
KAFKA_BOOTSTRAP_SERVERS = [
    server.strip()
    for server in os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092").split(",")
    if server.strip()
]
KAFKA_NOTIFICATION_TOPIC = os.getenv("KAFKA_NOTIFICATION_TOPIC", "notification.events")
KAFKA_CONSUMER_GROUP = os.getenv("KAFKA_CONSUMER_GROUP", "eventflow-notification-workers")
KAFKA_CLIENT_ID = os.getenv("KAFKA_CLIENT_ID", "eventflow-backend")
KAFKA_REQUEST_TIMEOUT_MS = int(os.getenv("KAFKA_REQUEST_TIMEOUT_MS", "10000"))
KAFKA_DELIVERY_TIMEOUT_SECONDS = float(os.getenv("KAFKA_DELIVERY_TIMEOUT_SECONDS", "15"))
KAFKA_CONSUMER_POLL_TIMEOUT_MS = int(os.getenv("KAFKA_CONSUMER_POLL_TIMEOUT_MS", "1000"))
KAFKA_BOOTSTRAP_TIMEOUT_MS = int(os.getenv("KAFKA_BOOTSTRAP_TIMEOUT_MS", "5000"))
KAFKA_SECURITY_PROTOCOL = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").strip().upper()
KAFKA_SASL_MECHANISM = os.getenv("KAFKA_SASL_MECHANISM", "").strip().upper()

OUTBOX_BATCH_SIZE = int(os.getenv("OUTBOX_BATCH_SIZE", "25"))
OUTBOX_POLL_INTERVAL_SECONDS = float(os.getenv("OUTBOX_POLL_INTERVAL_SECONDS", "1.0"))
OUTBOX_MAX_ATTEMPTS = int(os.getenv("OUTBOX_MAX_ATTEMPTS", "5"))
OUTBOX_BACKOFF_BASE_SECONDS = float(os.getenv("OUTBOX_BACKOFF_BASE_SECONDS", "2.0"))
OUTBOX_BACKOFF_MAX_SECONDS = float(os.getenv("OUTBOX_BACKOFF_MAX_SECONDS", "60.0"))
OUTBOX_BACKOFF_JITTER_SECONDS = float(os.getenv("OUTBOX_BACKOFF_JITTER_SECONDS", "0.5"))
OUTBOX_LOCK_TIMEOUT_SECONDS = float(os.getenv("OUTBOX_LOCK_TIMEOUT_SECONDS", "60.0"))

EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "console").strip().lower()
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1").strip()
SES_FROM_EMAIL = os.getenv("SES_FROM_EMAIL", "").strip()
NOTIFICATION_MAX_ATTEMPTS = int(os.getenv("NOTIFICATION_MAX_ATTEMPTS", "5"))
NOTIFICATION_RETRY_BASE_SECONDS = float(os.getenv("NOTIFICATION_RETRY_BASE_SECONDS", "2.0"))
NOTIFICATION_RETRY_MAX_SECONDS = float(os.getenv("NOTIFICATION_RETRY_MAX_SECONDS", "60.0"))
NOTIFICATION_RETRY_JITTER_SECONDS = float(os.getenv("NOTIFICATION_RETRY_JITTER_SECONDS", "0.5"))
NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS = float(
    os.getenv("NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS", "60.0")
)
NOTIFICATION_RETRY_BATCH_SIZE = int(os.getenv("NOTIFICATION_RETRY_BATCH_SIZE", "25"))
NOTIFICATION_RETRY_POLL_INTERVAL_SECONDS = float(
    os.getenv("NOTIFICATION_RETRY_POLL_INTERVAL_SECONDS", "1.0")
)

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {
            "socket_connect_timeout": REDIS_SOCKET_CONNECT_TIMEOUT,
            "socket_timeout": REDIS_SOCKET_TIMEOUT,
            "max_connections": REDIS_MAX_CONNECTIONS,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.ApiKeyAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "NUM_PROXIES": int(os.getenv("DRF_NUM_PROXIES", "0")),
    "DEFAULT_THROTTLE_RATES": {
        "auth_register": os.getenv("AUTH_REGISTER_RATE_LIMIT", "5/min").strip(),
        "auth_token": os.getenv("AUTH_TOKEN_RATE_LIMIT", "10/min").strip(),
        "auth_token_refresh": os.getenv("AUTH_REFRESH_RATE_LIMIT", "30/min").strip(),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "EventFlow API",
    "DESCRIPTION": "Tenant-aware notification request and status API.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# Observability (Phase 12)
METRICS_ENABLED = os.getenv("METRICS_ENABLED", "true").strip().lower() in {"1", "true", "yes"}
METRICS_AUTH_TOKEN = os.getenv("METRICS_AUTH_TOKEN", "").strip()
OUTBOX_RELAY_METRICS_PORT = int(os.getenv("OUTBOX_RELAY_METRICS_PORT", "9101"))
NOTIFICATION_WORKER_METRICS_PORT = int(os.getenv("NOTIFICATION_WORKER_METRICS_PORT", "9102"))
METRICS_BACKLOG_REFRESH_SECONDS = float(os.getenv("METRICS_BACKLOG_REFRESH_SECONDS", "15.0"))

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
LOG_FORMAT = os.getenv("LOG_FORMAT", "json").strip().lower()
OTEL_SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "eventflow-backend").strip()
OTEL_TRACES_EXPORTER = os.getenv("OTEL_TRACES_EXPORTER", "none").strip().lower()
OTEL_EXPORTER_OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "observability.logging.StructuredJsonFormatter",
            "service_name": OTEL_SERVICE_NAME,
        },
        "text": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if LOG_FORMAT == "json" else "text",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": os.getenv("DJANGO_LOG_LEVEL", "WARNING").strip().upper(),
            "propagate": False,
        },
        "eventflow.http": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
