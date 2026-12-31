from datetime import timedelta

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "eventflow-test-only-secret-key-not-for-use-outside-tests"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SIMPLE_JWT = {
    **SIMPLE_JWT,  # noqa: F405
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(minutes=30),
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "eventflow-tests",
    }
}
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "auth_register": "1000/min",
        "auth_token": "1000/min",
        "auth_token_refresh": "1000/min",
    },
}
EMAIL_PROVIDER = "console"
SES_FROM_EMAIL = "no-reply@example.test"
OUTBOX_RELAY_METRICS_PORT = 0
NOTIFICATION_WORKER_METRICS_PORT = 0
OTEL_TRACES_EXPORTER = "none"
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "root": {"handlers": ["null"], "level": "WARNING"},
}
